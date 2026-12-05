import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from app.config import QWEN_DIMENSIONS, get_settings
from app.models import AIContent, RagDocument
from app.routers import ai
from app.services import rag_embeddings, transcripts
from app.services.transcripts import TranscriptError

VIDEO_ID = "abcdefghijk"
VIDEO_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"
PREPARE = "/api/rag/videos/video-a/prepare"
TEXT = "पायथन में वेरिएबल मान रखते हैं। " * 10
RESULT = {
    "status": "ok",
    "text": TEXT,
    "language": "hi",
    "speech": True,
    "truncated": False,
    "durationSeconds": 497.8,
    "chargedMinutes": 9,
}


@pytest.fixture
def providers(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "supadata_api_key", "mock-supadata-key")
    monkeypatch.setattr(settings, "apify_api_token", "mock-apify-token")
    monkeypatch.setattr(settings, "apify_run_timeout_seconds", 95)
    monkeypatch.setattr(settings, "apify_max_total_charge_usd", 0.15)
    monkeypatch.setattr(settings, "rag_enabled", True)
    original_client = httpx.AsyncClient

    def mock_requests(handler):
        monkeypatch.setattr(
            transcripts.httpx,
            "AsyncClient",
            lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
        )

    return mock_requests


async def test_native_transcript_is_preferred(setup, providers, caplog):
    def respond(request):
        assert request.method == "GET"
        assert request.url.host == "api.supadata.ai"
        assert dict(request.url.params) == {"mode": "native", "url": VIDEO_URL}
        assert request.headers["x-api-key"] == "mock-supadata-key"
        return httpx.Response(200, json={"content": [{"text": TEXT}], "lang": "hi"})

    providers(respond)
    with caplog.at_level("INFO", logger="focustube.transcripts"):
        assert await transcripts.get_transcript(VIDEO_ID) == TEXT.strip()
    assert "provider=supadata" in caplog.text
    assert "language=hi" in caplog.text
    assert "mock-supadata-key" not in caplog.text
    assert TEXT.strip() not in caplog.text


async def test_fallback_is_cached_for_rag_and_study_material(setup, providers, monkeypatch, caplog):
    client, factory, _ = setup
    requests = []

    def respond(request):
        requests.append(request.method)
        if request.method == "GET":
            return httpx.Response(206, json={"error": "transcript-unavailable"})
        assert str(request.url.copy_with(query=None)) == transcripts.APIFY_ENDPOINT
        assert dict(request.url.params) == {
            "timeout": "95",
            "maxTotalChargeUsd": "0.15",
            "restartOnError": "false",
        }
        assert request.headers["Authorization"] == "Bearer mock-apify-token"
        assert json.loads(request.content) == {
            "urls": [VIDEO_URL],
            "usePublisherTranscripts": False,
            "summarize": False,
            "speakerLabels": False,
            "subtitles": False,
            "includeSegments": False,
            "wordTimestamps": False,
        }
        return httpx.Response(201, json=[RESULT])

    providers(respond)
    monkeypatch.setattr(
        rag_embeddings, "configuration", lambda: ("https://example.invalid", "test")
    )
    monkeypatch.setattr(
        rag_embeddings, "embed_documents", AsyncMock(return_value=[[1.0] * QWEN_DIMENSIONS])
    )
    notes = {"summary": {"hook": "Python"}, "quiz": {"questions": []}}
    monkeypatch.setattr(ai, "generate_notes", AsyncMock(return_value=notes))
    with caplog.at_level("INFO", logger="focustube.transcripts"):
        assert (await client.post(PREPARE)).json() == {"status": "ready"}
    assert "provider=apify" in caplog.text
    assert "language=hi" in caplog.text
    assert "mock-apify-token" not in caplog.text
    assert TEXT.strip() not in caplog.text
    assert (await client.get("/api/videos/video-a/ai-progress")).json() == {"status": "not_started"}
    assert (await client.post(PREPARE)).json() == {"status": "ready"}
    assert (await client.post("/api/ai/content", json={"youtubeVideoId": VIDEO_ID})).json() == {
        "status": "ready",
        **notes,
    }
    ai.generate_notes.assert_awaited_once_with(TEXT.strip())
    assert requests == ["GET", "POST"]
    async with factory() as db:
        assert await db.scalar(select(AIContent.transcript)) == TEXT.strip()
        assert await db.scalar(select(RagDocument.transcript)) == TEXT.strip()


@pytest.mark.parametrize(
    "status,body,reason",
    [
        (401, {"error": "transcript-unavailable"}, "no_api_key"),
        (403, {}, "unknown"),
        (404, {"error": "video-unavailable"}, "video_unavailable"),
        (429, {}, "rate_limited"),
        (500, {"error": "transcript-unavailable"}, "unknown"),
        (202, {"jobId": "unexpected-job"}, "unknown"),
        (200, {}, "unknown"),
    ],
)
async def test_unrelated_native_failure_never_starts_apify(setup, providers, status, body, reason):
    def respond(request):
        assert request.method == "GET"
        return httpx.Response(status, json=body)

    providers(respond)
    with pytest.raises(TranscriptError, match=f"^{reason}$"):
        await transcripts.get_transcript(VIDEO_ID)


async def test_missing_apify_token_preserves_no_captions(setup, providers, monkeypatch):
    monkeypatch.setattr(get_settings(), "apify_api_token", " ")

    def respond(request):
        assert request.method == "GET"
        return httpx.Response(206, json={"error": "transcript-unavailable"})

    providers(respond)
    with pytest.raises(TranscriptError, match="^no_captions$"):
        await transcripts.get_transcript(VIDEO_ID)


@pytest.mark.parametrize(
    "status,body,reason",
    [
        (503, {"error": "private provider details"}, "transcription_failed"),
        (200, [], "transcription_failed"),
        (200, {"text": TEXT}, "transcription_failed"),
        (200, [dict(RESULT, status="error")], "transcription_failed"),
        (200, [dict(RESULT, text="  ")], "transcription_failed"),
        (200, [dict(RESULT, truncated=True)], "transcription_failed"),
        (200, [dict(RESULT, speech=False)], "transcription_failed"),
        (200, [dict(RESULT, status="skipped")], "transcription_limit"),
        (408, {}, "transcription_timeout"),
    ],
)
async def test_invalid_or_failed_apify_run_is_not_cached_or_restarted(
    setup, providers, status, body, reason
):
    _, factory, _ = setup
    posted = 0

    def respond(request):
        nonlocal posted
        if request.method == "GET":
            return httpx.Response(404, json={"error": "transcript-unavailable"})
        posted += 1
        return httpx.Response(status, json=body)

    providers(respond)
    async with factory() as db:
        with pytest.raises(TranscriptError, match=f"^{reason}$"):
            await transcripts.get_transcript(VIDEO_ID, db=db)
    async with factory() as db:
        with pytest.raises(TranscriptError, match="^transcription_retry_later$"):
            await transcripts.get_transcript(VIDEO_ID, db=db)
        assert await db.scalar(select(AIContent.transcript)) is None
    assert posted == 1


async def test_concurrent_rag_and_summary_share_one_billable_run(setup, providers, monkeypatch):
    client, _, _ = setup
    started, release = asyncio.Event(), asyncio.Event()
    posted = 0

    async def respond(request):
        nonlocal posted
        if request.method == "GET":
            return httpx.Response(200, json={"content": []})
        posted += 1
        started.set()
        await release.wait()
        return httpx.Response(200, json=[RESULT])

    providers(respond)
    monkeypatch.setattr(
        rag_embeddings, "configuration", lambda: ("https://example.invalid", "test")
    )
    monkeypatch.setattr(
        rag_embeddings, "embed_documents", AsyncMock(return_value=[[1.0] * QWEN_DIMENSIONS])
    )
    monkeypatch.setattr(ai, "generate_notes", AsyncMock(return_value={"summary": {}, "quiz": {}}))
    payload = {"youtubeVideoId": VIDEO_ID}
    winner = asyncio.create_task(client.post(PREPARE))
    try:
        await asyncio.wait_for(started.wait(), timeout=5)
        assert (await client.post("/api/ai/content", json=payload)).json() == {
            "status": "failed",
            "reason": "transcription_retry_later",
        }
    finally:
        release.set()
        response = await winner
    assert response.json() == {"status": "ready"}
    assert (await client.post("/api/ai/content", json=payload)).json()["status"] == "ready"
    assert posted == 1
