"""Embed transcript passages and search questions through Cloudflare Workers AI."""

import asyncio
import math
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx

from ..config import (
    QWEN_CONTEXT_TOKENS,
    QWEN_DIMENSIONS,
    QWEN_FORMAT_RESERVE,
    QWEN_MODEL,
    get_settings,
)
from .rag_chunking import token_count
from .rag_errors import RagError

QUERY_INSTRUCTION = "Given a question about an educational video, retrieve transcript passages that answer the question."
BATCH_SIZE = 16  # Cloudflare's native Qwen schema allows up to 32 items.
REQUEST_TIMEOUT = 6
MAX_RETRY_WAIT = 2


def configuration() -> tuple[str, str]:
    settings = get_settings()
    account = settings.cloudflare_account_id.strip()
    token = settings.cloudflare_api_token.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}", account) or not re.fullmatch(r"[!-~]+", token):
        raise RagError("embedding_not_configured")
    url = f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{QWEN_MODEL}"
    return url, token


def retry_delay(value: str | None) -> float:
    if value is None:
        return 0.5
    if value.isascii() and value.isdecimal() and len(value) <= 8:
        return float(value)
    try:
        deadline = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        # Let a subsequent user request handle limits we cannot interpret.
        return math.inf
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=UTC)
    return max(0.0, (deadline - datetime.now(UTC)).total_seconds())


def decode_vectors(response: httpx.Response, count: int) -> list[list[float]]:
    try:
        body = response.json()
        if body["success"] is not True or body.get("errors"):
            raise ValueError
        result = body["result"]
        if "shape" in result and result["shape"] != [count, QWEN_DIMENSIONS]:
            raise ValueError
        rows = result["data"]
        if not isinstance(rows, list) or len(rows) != count:
            raise ValueError
        vectors = []
        # The native Workers AI result is a matrix in input order, without row IDs.
        for row in rows:
            if not isinstance(row, list) or len(row) != QWEN_DIMENSIONS:
                raise ValueError
            if not all(type(value) in (float, int) and math.isfinite(value) for value in row):
                raise ValueError
            norm = math.hypot(*row)
            if not norm or not math.isfinite(norm):
                raise ValueError
            vectors.append([value / norm for value in row])
        return vectors
    except (ValueError, TypeError, KeyError, OverflowError):
        raise RagError("invalid_embedding", 502) from None


async def request_vectors(
    client: httpx.AsyncClient, url: str, payload: dict, count: int
) -> list[list[float]]:
    for attempt in range(2):
        delay = 0.5
        try:
            async with asyncio.timeout(REQUEST_TIMEOUT):
                response = await client.post(url, json=payload)
        except (TimeoutError, httpx.TimeoutException):
            error = RagError("embedding_timeout", 504)
        except httpx.RequestError:
            error = RagError("embedding_unavailable")
        else:
            status = response.status_code
            if response.is_success:
                return decode_vectors(response, count)
            if status in {401, 403, 404}:
                raise RagError("embedding_not_configured")
            if status in {402, 429}:
                delay = retry_delay(response.headers.get("Retry-After"))
                error = RagError(
                    "provider_quota",
                    429,
                    retry_after=math.ceil(delay) if math.isfinite(delay) else None,
                )
                if status == 402:
                    raise error
            elif status in {408, 504} or status >= 500:
                error = (
                    RagError("embedding_timeout", 504)
                    if status in {408, 504}
                    else RagError("embedding_unavailable")
                )
                delay = retry_delay(response.headers.get("Retry-After"))
            else:
                raise RagError("embedding_request_rejected", 502)
        if attempt or delay > MAX_RETRY_WAIT:
            raise error from None
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


def validate_input(text: str) -> None:
    if not text or token_count(text) + QWEN_FORMAT_RESERVE > QWEN_CONTEXT_TOKENS:
        raise RagError("embedding_input_limit", 422)


def validate_passages(passages: list[str]) -> None:
    for passage in passages:
        validate_input(passage)


def embedding_client(token: str) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT, headers={"Authorization": f"Bearer {token}"})


async def embed_documents(passages: list[str]) -> list[list[float]]:
    if not passages:
        return []
    url, token = configuration()
    await asyncio.to_thread(validate_passages, passages)
    vectors = []
    async with embedding_client(token) as client:
        for start in range(0, len(passages), BATCH_SIZE):
            batch = passages[start : start + BATCH_SIZE]
            vectors.extend(await request_vectors(client, url, {"documents": batch}, len(batch)))
    return vectors


async def embed_query(query: str) -> list[float]:
    url, token = configuration()
    if not query.strip():
        raise RagError("embedding_input_limit", 422)
    validate_input(f"Instruct: {QUERY_INSTRUCTION}\nQuery:{query}")
    async with embedding_client(token) as client:
        vectors = await request_vectors(
            client, url, {"queries": [query], "instruction": QUERY_INSTRUCTION}, 1
        )
    return vectors[0]
