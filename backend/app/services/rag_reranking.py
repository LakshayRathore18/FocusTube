"""Score shortlisted transcript passages and preserve their order on failure."""

import asyncio
import json
import logging
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
from time import monotonic
from typing import Protocol

import httpx
from tokenizers import Encoding, Tokenizer

from ..config import RAG_RERANK_MAX_CANDIDATES
from . import rag_cloudflare
from .rag_errors import RagError

BGE_TOKENIZER_REVISION = "2cfc18c9415c912f9d8155881c133215df768a70"
BGE_TOKENIZER_PATH = (
    Path(__file__).resolve().parents[2]
    / ".cache"
    / "tokenizers"
    / f"bge-reranker-{BGE_TOKENIZER_REVISION}.json"
)
BGE_PAIR_TOKENS = 512
_tokenizer_load_lock = Lock()


@dataclass(frozen=True)
class Scores:
    values: list[float]  # Indexed by input position.
    input_tokens: int  # Local estimate across query/passage pairs.
    truncated: int = 0


class Reranker(Protocol):
    provider: str
    model: str

    async def score(self, query: str, passages: list[str]) -> Scores: ...


class RerankFailure(RagError):
    def __init__(
        self,
        reason: str,
        *,
        submitted: int = 0,
        returned: int = 0,
        tokens: int = 0,
        truncated: int = 0,
    ):
        super().__init__(reason)
        self.submitted = submitted
        self.returned = returned
        self.tokens = tokens
        self.truncated = truncated


@dataclass(frozen=True)
class RerankRun:
    order: list[int]
    duration_ms: float
    submitted: int
    returned: int
    input_tokens: int
    failure: str | None = None
    truncated: int = 0


async def rerank(reranker: Reranker, query: str, passages: list[str]) -> RerankRun:
    started = monotonic()
    order = list(range(len(passages)))
    if len(passages) < 2:
        return RerankRun(order, 0, 0, 0, 0)
    try:
        result = await reranker.score(query, passages)
        # Sort the original positions so equal scores keep the original fusion order.
        order.sort(key=result.values.__getitem__, reverse=True)
        run = RerankRun(
            order,
            (monotonic() - started) * 1000,
            len(passages),
            len(result.values),
            result.input_tokens,
            truncated=result.truncated,
        )
    except RerankFailure as exc:
        run = RerankRun(
            order,
            (monotonic() - started) * 1000,
            exc.submitted,
            exc.returned,
            exc.tokens,
            exc.code,
            exc.truncated,
        )
    logging.getLogger("focustube").info(
        json.dumps(
            {
                "event": "rag_operation",
                "phase": "rerank",
                "provider": reranker.provider,
                "model": reranker.model,
                "status": "fallback" if run.failure else "success",
                "candidates_submitted": run.submitted,
                "candidates_returned": run.returned,
                "candidates_truncated": run.truncated,
                "duration_ms": round(run.duration_ms),
                "failure_category": run.failure,
            }
        )
    )
    return run


@lru_cache(maxsize=1)
def bge_tokenizer() -> Tokenizer:
    try:
        tokenizer = Tokenizer.from_file(str(BGE_TOKENIZER_PATH))
        tokenizer.no_padding()
        tokenizer.no_truncation()
        return tokenizer
    except Exception:
        raise RerankFailure("tokenizer_unavailable") from None


def truncate_passage(
    tokenizer: Tokenizer, query: str, passage: str, pair: Encoding, budget: int
) -> tuple[str, int]:
    offsets = [end for sequence, (_, end) in zip(pair.sequence_ids, pair.offsets) if sequence == 1]
    # Normalization and shared offsets can change the token count at the new boundary.
    for end in sorted(set(offsets[:budget]), reverse=True):
        prefix = passage[:end].rstrip()
        if prefix:
            length = len(tokenizer.encode(query, prefix).ids)
            if length <= BGE_PAIR_TOKENS:
                return prefix, length
    raise RerankFailure("input_limit")


def prepare_passages(query: str, passages: list[str]) -> tuple[list[str], int, int]:
    # Concurrent first requests share one tokenizer load.
    with _tokenizer_load_lock:
        tokenizer = bge_tokenizer()
    try:
        budget = BGE_PAIR_TOKENS - (
            len(tokenizer.encode(query, add_special_tokens=False).ids)
            + tokenizer.num_special_tokens_to_add(is_pair=True)
        )
        if budget < 1:
            raise RerankFailure("input_limit")
        pairs = tokenizer.encode_batch([(query, passage) for passage in passages])
        prepared = []
        tokens = truncated = 0
        for passage, pair in zip(passages, pairs, strict=True):
            length = len(pair.ids)
            if length > BGE_PAIR_TOKENS:
                passage, length = truncate_passage(tokenizer, query, passage, pair, budget)
                truncated += 1
            prepared.append(passage)
            tokens += length
        return prepared, tokens, truncated
    except RerankFailure:
        raise
    except Exception:
        raise RerankFailure("tokenization_error") from None


def decode_scores(response: httpx.Response, submitted: int, tokens: int, truncated: int) -> Scores:
    returned = 0
    try:
        body = response.json()
        if body["success"] is not True or body.get("errors"):
            raise RerankFailure(
                "provider_error", submitted=submitted, tokens=tokens, truncated=truncated
            )
        rows = body["result"]["response"]
        if not isinstance(rows, list):
            raise ValueError
        returned = len(rows)
        if returned != submitted:
            raise ValueError
        scores: dict[int, float] = {}
        for row in rows:
            index, score = row["id"], row["score"]
            if type(index) is not int or not 0 <= index < submitted or index in scores:
                raise ValueError
            if type(score) not in (float, int) or not math.isfinite(score):
                raise ValueError
            scores[index] = float(score)
        return Scores([scores[index] for index in range(submitted)], tokens, truncated)
    except (KeyError, TypeError, ValueError, OverflowError, RecursionError):
        raise RerankFailure(
            "invalid_response",
            submitted=submitted,
            returned=returned,
            tokens=tokens,
            truncated=truncated,
        ) from None


@dataclass(frozen=True)
class CloudflareReranker:
    model: str
    timeout: float
    provider = "cloudflare"

    async def score(self, query: str, passages: list[str]) -> Scores:
        if not query.strip() or not 2 <= len(passages) <= RAG_RERANK_MAX_CANDIDATES:
            raise RerankFailure("input_limit")
        try:
            url, token = rag_cloudflare.configuration(self.model, "not_configured")
        except RagError as exc:
            raise RerankFailure(exc.code) from None
        request_stats: dict[str, int] = {}
        try:
            async with asyncio.timeout(self.timeout):
                prepared, tokens, truncated = await asyncio.to_thread(
                    prepare_passages, query, passages
                )
                payload = {
                    "query": query,
                    "contexts": [{"text": passage} for passage in prepared],
                    "top_k": len(prepared),
                }
                async with rag_cloudflare.client(token, self.timeout) as client:
                    request_stats = {
                        "submitted": len(prepared),
                        "tokens": tokens,
                        "truncated": truncated,
                    }
                    response = await client.post(url, json=payload)
        except (TimeoutError, httpx.TimeoutException):
            raise RerankFailure("timeout", **request_stats) from None
        except httpx.RequestError:
            raise RerankFailure("network_error", **request_stats) from None
        if response.is_success:
            return decode_scores(response, **request_stats)
        reason = {
            401: "not_configured",
            402: "quota",
            403: "not_configured",
            408: "timeout",
            429: "rate_limit",
            504: "timeout",
        }.get(response.status_code, "provider_error")
        if response.status_code == 429:
            try:
                if any(item["code"] == 3036 for item in response.json()["errors"]):
                    reason = "quota"
            except (KeyError, TypeError, ValueError, RecursionError):
                pass
        raise RerankFailure(reason, **request_stats)
