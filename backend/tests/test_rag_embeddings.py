import json

import httpx
import pytest

from app.config import QWEN_DIMENSIONS, get_settings
from app.services import rag_embeddings as embeddings
from app.services.rag_errors import RagError


def envelope(rows):
    return {"success": True, "result": {"data": rows, "shape": [len(rows), QWEN_DIMENSIONS]}}


@pytest.fixture
def cloudflare(monkeypatch):
    class Cloudflare:
        requests = None
        settings = None

        def mock(self, handler):
            self.requests = []

            def receive(request):
                assert request.headers["Authorization"] == "Bearer test-token"
                assert request.url.path.endswith("/ai/run/@cf/qwen/qwen3-embedding-0.6b")
                self.requests.append(json.loads(request.content))
                return handler(request)

            monkeypatch.setattr(
                embeddings,
                "embedding_client",
                lambda token: httpx.AsyncClient(
                    transport=httpx.MockTransport(receive),
                    headers={"Authorization": f"Bearer {token}"},
                ),
            )

    mock = Cloudflare()
    mock.settings = get_settings()
    monkeypatch.setattr(mock.settings, "cloudflare_account_id", "a" * 32)
    monkeypatch.setattr(mock.settings, "cloudflare_api_token", "test-token")
    return mock


async def test_documents_batch_and_query_instruction(cloudflare):
    passages = [f"Passage {i}" for i in range(embeddings.BATCH_SIZE + 1)]

    def respond(request):
        payload = json.loads(request.content)
        if "queries" in payload:
            return httpx.Response(200, json=envelope([[2.0] + [0.0] * (QWEN_DIMENSIONS - 1)]))
        rows = []
        for passage in payload["documents"]:
            position = passages.index(passage)
            row = [0.0] * QWEN_DIMENSIONS
            row[position] = 2.0
            rows.append(row)
        return httpx.Response(200, json=envelope(rows))

    cloudflare.mock(respond)
    assert (await embeddings.embed_documents([passages[0]]))[0][0] == 1
    vectors = await embeddings.embed_documents(passages)
    assert [row.index(1.0) for row in vectors] == list(range(len(passages)))
    assert (await embeddings.embed_query("What does it teach?"))[0] == 1
    assert cloudflare.requests == [
        {"documents": passages[:1]},
        {"documents": passages[:-1]},
        {"documents": passages[-1:]},
        {"queries": ["What does it teach?"], "instruction": embeddings.QUERY_INSTRUCTION},
    ]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"success": False},
        {"success": True, "result": {"data": "bad"}},
        {"success": True, "result": {"data": [[1] * QWEN_DIMENSIONS], "shape": [1, 384]}},
        envelope([]),
        envelope([[1] * (QWEN_DIMENSIONS - 1)]),
        envelope([[True] * QWEN_DIMENSIONS]),
        envelope([[0] * QWEN_DIMENSIONS]),
    ],
)
async def test_rejects_invalid_response(cloudflare, body):
    cloudflare.mock(lambda request: httpx.Response(200, json=body))
    with pytest.raises(RagError, match="invalid_embedding"):
        await embeddings.embed_query("video question")
    assert len(cloudflare.requests) == 1


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "1e999"])
async def test_rejects_nonfinite_vectors(cloudflare, literal):
    row = ",".join([literal] + ["1"] * (QWEN_DIMENSIONS - 1))
    cloudflare.mock(
        lambda request: httpx.Response(
            200, content='{"success":true,"result":{"data":[[' + row + "]]}}"
        )
    )
    with pytest.raises(RagError, match="invalid_embedding"):
        await embeddings.embed_query("video question")


@pytest.mark.parametrize(
    "status, retry_after, code, attempts",
    [
        (429, "0", "provider_quota", 2),
        (429, "600", "provider_quota", 1),
        (402, "0", "provider_quota", 1),
        (503, "0", "embedding_unavailable", 2),
        (401, "0", "embedding_not_configured", 1),
        (403, "0", "embedding_not_configured", 1),
        (400, "0", "embedding_request_rejected", 1),
    ],
)
async def test_safe_http_failures(cloudflare, status, retry_after, code, attempts):
    cloudflare.mock(
        lambda request: httpx.Response(status, headers={"Retry-After": retry_after}, text="private")
    )
    with pytest.raises(RagError, match=f"^{code}$"):
        await embeddings.embed_query("video question")
    assert len(cloudflare.requests) == attempts


async def test_timeout_and_malformed_json(cloudflare):
    def timeout(request):
        raise httpx.ReadTimeout("private")

    cloudflare.mock(timeout)
    with pytest.raises(RagError, match="embedding_timeout"):
        await embeddings.embed_query("video question")
    assert len(cloudflare.requests) == 2
    cloudflare.mock(lambda request: httpx.Response(200, text="not JSON"))
    with pytest.raises(RagError, match="invalid_embedding"):
        await embeddings.embed_query("video question")


async def test_transient_retry_succeeds(cloudflare):
    def respond(request):
        if len(cloudflare.requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=envelope([[1.0] * QWEN_DIMENSIONS]))

    cloudflare.mock(respond)
    assert len(await embeddings.embed_query("video question")) == QWEN_DIMENSIONS
    assert len(cloudflare.requests) == 2


@pytest.mark.parametrize(
    "key,value",
    [
        ("cloudflare_account_id", "not-an-account"),
        ("cloudflare_api_token", ""),
        ("cloudflare_api_token", "bad\ntoken"),
    ],
)
async def test_invalid_configuration(cloudflare, monkeypatch, key, value):
    cloudflare.mock(lambda request: pytest.fail("invalid credentials must be rejected locally"))
    monkeypatch.setattr(cloudflare.settings, key, value)
    with pytest.raises(RagError, match="embedding_not_configured"):
        await embeddings.embed_query("video question")


async def test_formatted_input_limit(cloudflare):
    cloudflare.mock(lambda request: pytest.fail("oversized inputs must be rejected locally"))
    with pytest.raises(RagError, match="embedding_input_limit"):
        await embeddings.embed_query(" x" * 8176)
    with pytest.raises(RagError, match="embedding_input_limit"):
        await embeddings.embed_documents([" x" * 8192])
