"""Read native captions and use Whisper only when the video has no captions."""

import asyncio
import logging
import re
from datetime import timedelta
from time import monotonic

import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings, get_settings
from ..database import session_factory
from ..models import AIContent, now

logger = logging.getLogger("focustube.transcripts")
APIFY_ENDPOINT = (
    "https://api.apify.com/v2/actors/firsthand~audio-video-transcription/run-sync-get-dataset-items"
)


class TranscriptError(Exception):
    pass


def log_result(provider: str, started: float, *, language=None, reason=None):
    if not isinstance(language, str) or not re.fullmatch(
        r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,2}", language
    ):
        language = None
    logger.info(
        "transcript provider=%s duration_ms=%d language=%s failure=%s",
        provider,
        round((monotonic() - started) * 1000),
        language,
        reason,
    )


async def native_transcript(video_url: str, key: str) -> tuple[str, str | None]:
    if not key:
        raise TranscriptError("no_api_key")
    try:
        async with asyncio.timeout(30), httpx.AsyncClient(timeout=30) as client:
            response = await client.get(
                "https://api.supadata.ai/v1/transcript",
                params={"url": video_url, "mode": "native"},
                headers={"x-api-key": key},
            )
        if response.status_code in {402, 429}:
            raise TranscriptError("rate_limited")
        if response.status_code == 401:
            raise TranscriptError("no_api_key")
        if response.status_code == 206:
            raise TranscriptError("no_captions")
        body = None
        if response.status_code in {200, 404, 422}:
            try:
                body = response.json()
            except ValueError:
                body = None
            if isinstance(body, dict) and body.get("error") == "transcript-unavailable":
                raise TranscriptError("no_captions")
        if response.status_code == 404:
            raise TranscriptError("video_unavailable")
        if response.status_code != 200 or not isinstance(body, dict):
            raise TranscriptError("unknown")
        content = body.get("content")
        if isinstance(content, str):
            transcript = content.strip()
        elif isinstance(content, list):
            transcript = " ".join(" ".join(segment["text"] for segment in content).split())
        else:
            raise TranscriptError("unknown")
        if not transcript:
            raise TranscriptError("no_captions")
        return transcript, body.get("lang")
    except (httpx.HTTPError, TimeoutError, ValueError, KeyError, TypeError):
        raise TranscriptError("unknown") from None


async def apify_transcript(video_url: str, settings: Settings) -> tuple[str, str | None]:
    try:
        async with (
            asyncio.timeout(settings.transcription_time_allowance),
            httpx.AsyncClient(timeout=settings.transcription_time_allowance) as client,
        ):
            response = await client.post(
                APIFY_ENDPOINT,
                params={
                    "timeout": settings.apify_run_timeout_seconds,
                    "maxTotalChargeUsd": settings.apify_max_total_charge_usd,
                    "restartOnError": "false",
                },
                headers={"Authorization": f"Bearer {settings.apify_api_token.strip()}"},
                json={
                    "urls": [video_url],
                    "usePublisherTranscripts": False,
                    "summarize": False,
                    "speakerLabels": False,
                    "subtitles": False,
                    "includeSegments": False,
                    "wordTimestamps": False,
                },
            )
        if response.status_code in {408, 504}:
            raise TranscriptError("transcription_timeout")
        if response.status_code == 402:
            raise TranscriptError("transcription_limit")
        if response.status_code in {401, 403}:
            raise TranscriptError("transcription_not_configured")
        response.raise_for_status()
        items = response.json()
    except (TimeoutError, httpx.TimeoutException):
        raise TranscriptError("transcription_timeout") from None
    except (httpx.HTTPError, ValueError):
        raise TranscriptError("transcription_failed") from None

    if not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict):
        raise TranscriptError("transcription_failed")
    item = items[0]
    if item.get("status") == "skipped":
        raise TranscriptError("transcription_limit")
    if item.get("status") == "ok" and item.get("truncated", False) is False:
        text = item.get("text")
        if isinstance(text, str) and text.strip() and item.get("speech") is not False:
            return text.strip(), item.get("language")
    raise TranscriptError("transcription_failed")


async def fallback(
    db: AsyncSession, youtube_id: str, video_url: str, settings: Settings
) -> tuple[str, str | None]:
    # Commit the reservation before POST so it survives disconnects and process restarts.
    # The synchronous endpoint cannot give us a run ID if the response is lost.
    timestamp = now()
    retry_after = timestamp + timedelta(minutes=5)
    insert = pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert
    missing = or_(AIContent.transcript.is_(None), func.trim(AIContent.transcript) == "")
    claim = (
        insert(AIContent)
        .values(youtube_video_id=youtube_id, status="failed", apify_retry_after=retry_after)
        .on_conflict_do_update(
            index_elements=[AIContent.youtube_video_id],
            set_={"apify_retry_after": retry_after},
            where=missing
            & or_(AIContent.apify_retry_after.is_(None), AIContent.apify_retry_after <= timestamp),
        )
        .returning(AIContent.id)
    )
    row_id = await db.scalar(claim)
    if row_id is None:
        cached = await db.scalar(
            select(AIContent.transcript).where(AIContent.youtube_video_id == youtube_id)
        )
        await db.commit()
        if cached and cached.strip():
            return cached, None
        raise TranscriptError("transcription_retry_later")
    await db.commit()

    transcript, language = await apify_transcript(video_url, settings)
    saved = await db.scalar(
        update(AIContent)
        .where(AIContent.id == row_id, AIContent.apify_retry_after == retry_after, missing)
        .values(transcript=transcript)
        .returning(AIContent.transcript)
        .execution_options(synchronize_session=False)
    )
    if saved is None:
        saved = await db.scalar(select(AIContent.transcript).where(AIContent.id == row_id))
    await db.commit()
    if saved and saved.strip():
        return saved, language
    raise TranscriptError("transcription_retry_later")


async def get_transcript(youtube_video_id: str, *, db: AsyncSession | None = None) -> str:
    settings = get_settings()
    video_url = f"https://www.youtube.com/watch?v={youtube_video_id}"
    started = monotonic()
    try:
        transcript, language = await native_transcript(video_url, settings.supadata_api_key)
    except TranscriptError as exc:
        log_result("supadata", started, reason=str(exc))
        if str(exc) != "no_captions" or not settings.apify_api_token.strip():
            raise
    else:
        log_result("supadata", started, language=language)
        return transcript

    started = monotonic()
    try:
        if db is None:
            async with session_factory()() as session:
                transcript, language = await fallback(
                    session, youtube_video_id, video_url, settings
                )
        else:
            transcript, language = await fallback(db, youtube_video_id, video_url, settings)
    except TranscriptError as exc:
        log_result("apify", started, reason=str(exc))
        raise
    log_result("apify", started, language=language)
    return transcript
