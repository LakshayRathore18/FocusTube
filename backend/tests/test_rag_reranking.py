import asyncio
import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import ValidationError
from tokenizers import Tokenizer
from tokenizers.models import BPE, WordLevel
from tokenizers.pre_tokenizers import ByteLevel, WhitespaceSplit
from tokenizers.processors import TemplateProcessing

from app.config import BGE_RERANK_MODEL, Settings, get_settings
from app.models import RagChunk
from app.services import rag_cloudflare
from app.services import rag_reranking as ranking
from scripts import benchmark_rag

QUERY = "प्रकाश संश्लेषण क्या है?"
PASSAGES = ["First passage", "Second passage", "Third passage"]


def envelope(rows):
    return {"success": True, "result": {"response": rows}}


@pytest.fixture
def transport(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "cloudflare_account_id", "a" * 32)
    monkeypatch.setattr(settings, "cloudflare_api_token", "test-token")
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0, "<s>": 1, "</s>": 2}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = WhitespaceSplit()
    tokenizer.post_processor = TemplateProcessing(
        single="<s> $A </s>",
        pair="<s> $A </s> </s> $B </s>",
        special_tokens=[("<s>", 1), ("</s>", 2)],
    )
    monkeypatch.setattr(ranking, "bge_tokenizer", lambda: tokenizer)

    def install(handler, *, tokenizer_override=None):
        if tokenizer_override is not None:
            tokenizer_override.post_processor = tokenizer.post_processor
            monkeypatch.setattr(ranking, "bge_tokenizer", lambda: tokenizer_override)
        requests = []

        async def respond(request):
            assert request.url.host == "api.cloudflare.com"
            assert request.url.path.endswith(f"/ai/run/{BGE_RERANK_MODEL}")
            assert request.headers["Authorization"] == "Bearer test-token"
            requests.append(json.loads(request.content))
            return await handler(request)

        monkeypatch.setattr(
            rag_cloudflare,
            "client",
            lambda token, timeout: httpx.AsyncClient(
                transport=httpx.MockTransport(respond),
                headers={"Authorization": f"Bearer {token}"},
                timeout=timeout,
            ),
        )
        return requests

    return install


async def test_cloudflare_payload_and_ties(transport, caplog):
    caplog.set_level("INFO", logger="focustube")

    async def respond(request):
        return httpx.Response(
            200,
            json=envelope(
                [
                    {"id": 2, "score": 1, "text": "provider text"},
                    {"id": 1, "score": 1},
                    {"id": 0, "score": -1},
                ]
            ),
        )

    requests = transport(respond)
    run = await ranking.rerank(ranking.CloudflareReranker(BGE_RERANK_MODEL, 5), QUERY, PASSAGES)
    assert requests == [{"query": QUERY, "contexts": [{"text": p} for p in PASSAGES], "top_k": 3}]
    assert run.order == [1, 2, 0]
    assert (run.submitted, run.returned, run.input_tokens, run.failure) == (3, 3, 30, None)
    event = json.loads(caplog.records[-1].message)
    assert (event["provider"], event["model"], event["status"]) == (
        "cloudflare",
        BGE_RERANK_MODEL,
        "success",
    )
    assert event["candidates_submitted"] == event["candidates_returned"] == 3
    assert event["candidates_truncated"] == 0
    assert (
        QUERY not in caplog.text
        and PASSAGES[0] not in caplog.text
        and "test-token" not in caplog.text
    )


@pytest.mark.parametrize(
    ("invalid", "reason", "returned"),
    [
        ({"success": False, "errors": [{"code": 5007}]}, "provider_error", 0),
        (envelope(None), "invalid_response", 0),
        (envelope([]), "invalid_response", 0),
        (envelope([{"id": 0, "score": 1}]), "invalid_response", 1),
        (envelope([{"id": 0, "score": 1}] * 3), "invalid_response", 3),
        *[
            (
                envelope(
                    [{"id": 0, "score": 1}, {"id": 1, "score": 1}, {"id": index, "score": score}]
                ),
                "invalid_response",
                3,
            )
            for index, score in (
                (-1, 1),
                (3, 1),
                (2.0, 1),
                (True, 1),
                (2, "0.7"),
                (2, True),
                (2, float("nan")),
                (2, float("inf")),
                (2, 10**400),
            )
        ],
    ],
)
async def test_invalid_provider_response_falls_back(transport, invalid, reason, returned):
    async def respond(request):
        # A wire response can contain nonstandard non-finite JSON numbers.
        return httpx.Response(200, content=json.dumps(invalid))

    requests = transport(respond)
    run = await ranking.rerank(ranking.CloudflareReranker(BGE_RERANK_MODEL, 5), QUERY, PASSAGES)
    assert (run.order, run.failure, run.submitted, run.returned) == ([0, 1, 2], reason, 3, returned)
    assert len(requests) == 1


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (429, "busy", "rate_limit"),
        (429, '{"errors":[{"code":3036}]}', "quota"),
        (402, "", "quota"),
        (503, "", "provider_error"),
        (200, "not JSON", "invalid_response"),
    ],
)
async def test_http_failure_has_no_retry(transport, status, body, expected):
    async def respond(request):
        return httpx.Response(status, content=body)

    requests = transport(respond)
    passages = [" word" * 600, *PASSAGES[1:]]
    run = await ranking.rerank(ranking.CloudflareReranker(BGE_RERANK_MODEL, 5), QUERY, passages)
    assert run.failure == expected and run.order == [0, 1, 2]
    assert run.truncated == 1
    assert len(requests) == 1


@pytest.mark.parametrize("error", ["network_error", "timeout"])
async def test_connection_failure_and_whole_request_deadline(transport, error):
    async def respond(request):
        if error == "network_error":
            raise httpx.ConnectError("private provider URL", request=request)
        await asyncio.Event().wait()

    requests = transport(respond)
    run = await ranking.rerank(ranking.CloudflareReranker(BGE_RERANK_MODEL, 0.1), QUERY, PASSAGES)
    assert run.failure == error and run.order == [0, 1, 2]
    assert len(requests) == 1


async def test_full_pair_limit_and_small_shortlists(transport):
    async def respond(request):
        return httpx.Response(200, json=envelope([{"id": 0, "score": 1}, {"id": 1, "score": 2}]))

    requests = transport(respond)
    scorer = ranking.CloudflareReranker(BGE_RERANK_MODEL, 5)
    for passages, expected in [([], []), (["one"], [0])]:
        run = await ranking.rerank(scorer, "question", passages)
        assert run.order == expected and run.submitted == 0
    at_limit = " word" * 507
    run = await ranking.rerank(scorer, "question", [at_limit, "short"])
    assert run.order == [1, 0] and requests[0]["contexts"][0]["text"] == at_limit
    run = await ranking.rerank(scorer, "question", [at_limit + " word", "short"])
    assert run.failure is None and run.order == [1, 0] and run.truncated == 1
    assert requests[1]["contexts"] == requests[0]["contexts"]

    long_query = "question " * 507
    run = await ranking.rerank(scorer, long_query, ["keep this", "short"])
    assert run.failure is None and run.truncated == 1
    assert requests[2]["contexts"] == [{"text": "keep"}, {"text": "short"}]
    assert requests[2]["query"] == long_query
    run = await ranking.rerank(scorer, long_query + "question", ["keep", "short"])
    assert run.failure == "input_limit" and run.order == [0, 1]
    assert len(requests) == 3


@pytest.mark.parametrize(
    ("query", "sentence"),
    [
        ("Which gas is released?", "Photosynthesis releases oxygen in the presence of light. "),
        ("कौन सी गैस निकलती है?", "प्रकाश संश्लेषण के दौरान पौधों से ऑक्सीजन निकलती है। "),
        (
            "Photosynthesis mein kaunsi gas?",
            "Photosynthesis mein पौधों se oxygen release hoti hai. ",
        ),
    ],
    ids=["english", "hindi", "hinglish"],
)
async def test_multilingual_truncation_keeps_source_text_and_pair_budget(
    transport, caplog, query, sentence
):
    caplog.set_level("INFO", logger="focustube")
    # Byte-level tokens give multibyte Unicode characters shared offsets.
    tokenizer = Tokenizer(
        BPE({char: i + 3 for i, char in enumerate(sorted(ByteLevel.alphabet()))}, [])
    )
    tokenizer.pre_tokenizer = ByteLevel(add_prefix_space=False)

    async def respond(request):
        return httpx.Response(200, json=envelope([{"id": 1, "score": 2}, {"id": 0, "score": 1}]))

    requests = transport(respond, tokenizer_override=tokenizer)
    original = sentence * 25 + "tail evidence"
    passages = ["Short reference", original]
    run = await ranking.rerank(ranking.CloudflareReranker(BGE_RERANK_MODEL, 5), query, passages)
    [payload] = requests
    texts = [context["text"] for context in payload["contexts"]]
    assert payload["query"] == query and payload["top_k"] == 2
    assert texts[0] == passages[0]
    assert texts[1] and original.startswith(texts[1]) and "tail evidence" not in texts[1]
    assert passages[run.order[0]] == original
    lengths = [len(tokenizer.encode(query, text).ids) for text in texts]
    assert 507 <= lengths[1] <= 512
    assert run.input_tokens == sum(lengths)
    assert (run.submitted, run.returned, run.truncated, run.failure) == (2, 2, 1, None)
    assert json.loads(caplog.records[-1].message)["candidates_truncated"] == 1
    assert query not in caplog.text and sentence not in caplog.text


@pytest.mark.parametrize(
    ("setting", "value"),
    [
        ("rag_rerank_candidates", 5),
        ("rag_rerank_candidates", 16),
        ("rag_rerank_timeout_seconds", 0),
        ("rag_rerank_timeout_seconds", float("inf")),
        ("rag_rerank_timeout_seconds", 11),
        ("rag_rerank_model", "https://invalid.example"),
        ("rag_rerank_model", "@cf/vendor/.."),
    ],
)
def test_configuration_rejects_invalid_rerank_settings(setting, value):
    with pytest.raises(ValidationError):
        Settings(auth_secret="test" * 8, _env_file=None, **{setting: value})


def test_benchmark_accepts_graded_json_and_measures_ranked_results(tmp_path):
    path = tmp_path / "reviewed.json"
    path.write_text(
        json.dumps(
            [
                {
                    "passages": ["Direct answer", "Related point", "Background"],
                    "questions": [
                        {
                            "label": "Technical",
                            "query": "What is it?",
                            "rewritten": "What is latency?",
                            "relevance": {"0": 3, "1": 1},
                        },
                    ],
                },
            ]
        ),
        encoding="utf-8",
    )
    [video] = benchmark_rag.dataset(path)
    [question] = video.questions
    assert question.relevance == {0: 3, 1: 1}
    assert question.rewritten == "What is latency?"
    result = benchmark_rag.measure(
        [RagChunk(position=index) for index in (2, 0)], question.relevance, 12.0
    )
    assert (result.first, result.recall, result.reciprocal_rank, result.duration_ms) == (
        2,
        0.5,
        0.5,
        12.0,
    )
    assert result.ndcg == pytest.approx(0.5787641)
    assert "p95" not in benchmark_rag.latency_summary([1] * 19)
    assert "p95=19.0 ms" in benchmark_rag.latency_summary(list(range(1, 21)))


async def test_benchmark_reports_paired_baseline_and_reranking(monkeypatch, capsys):
    video = benchmark_rag.LabeledVideo(
        passages=["Hard negative", "Correct answer"],
        questions=[
            benchmark_rag.Question(label=label, query="Question", relevance={1: 3})
            for label in ("Success", "Fallback", "Skipped")
        ],
    )
    negative, correct = [
        RagChunk(id=str(i), position=i, text=passage) for i, passage in enumerate(video.passages)
    ]
    db = AsyncMock()

    @asynccontextmanager
    async def factory():
        yield db

    monkeypatch.setattr(benchmark_rag, "token_count", lambda value: 10)
    monkeypatch.setattr(benchmark_rag, "embed_query", AsyncMock(return_value=[1]))
    monkeypatch.setattr(benchmark_rag.rag, "retrieve", AsyncMock(return_value=[negative, correct]))
    monkeypatch.setattr(
        benchmark_rag.rag, "retrieve_bm25", AsyncMock(side_effect=[[negative], [negative], []])
    )
    scorer = AsyncMock(
        side_effect=[
            ranking.Scores([0.1, 0.9], 20, truncated=1),
            ranking.RerankFailure("rate_limit", submitted=2, tokens=20, truncated=1),
        ]
    )
    monkeypatch.setattr(ranking.CloudflareReranker, "score", scorer)
    settings = Settings(auth_secret="test" * 8, _env_file=None)

    await benchmark_rag.evaluate(factory, [("test-video", video)], settings, 8)

    assert scorer.await_count == 2
    scorer.assert_awaited_with("Question", video.passages)
    output = capsys.readouterr().out
    assert "hybrid         Hits@1=0/3" in output
    assert "hybrid+rerank  Hits@1=1/3" in output
    assert "Candidate recall before reranking=1.000" in output
    assert "Rerank fallback rate: 1/2 eligible queries (50.0%)" in output
    assert "Rerank skipped queries: 1; fallback reasons: {'rate_limit': 1}" in output
    assert "Rerank truncation rate: 2/4 submitted candidates (50.0%)" in output
    assert "Qwen estimated input tokens: indexing=8, queries=30" in output
    assert "Rerank requests attempted=2, estimated paired input tokens=40" in output
