"""Reusable video transcript indexing and exact, document-scoped retrieval."""

import asyncio
import hashlib
import json
import logging
from datetime import UTC, timedelta
from time import monotonic

from sqlalchemy import and_, case, delete, or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import QWEN_DIMENSIONS, QWEN_MODEL, get_settings
from ..models import AIContent, RagChunk, RagDocument, RagRateLimit, Video, new_id, now
from . import rag_embeddings as embeddings
from . import rag_provider as provider
from .rag_chunking import TOKENIZER_REVISION, chunks
from .rag_errors import RagError
from .transcripts import TranscriptError, get_transcript

TRANSCRIPT_ERRORS = {
    "no_captions": ("no_captions", 422),
    "video_unavailable": ("video_unavailable", 422),
    "rate_limited": ("provider_quota", 429),
    "transcription_limit": ("transcription_limit", 422),
    "transcription_timeout": ("transcription_timeout", 504),
    "transcription_retry_later": ("transcription_retry_later", 503),
    "transcription_not_configured": ("transcription_not_configured", 503),
    "transcription_failed": ("transcription_failed", 503),
}


def operation(phase: str, started: float, *, chunk_count: int = 0, failure: str | None = None):
    logging.getLogger("focustube").info(
        json.dumps(
            {
                "event": "rag_operation",
                "phase": phase,
                "duration_ms": round((monotonic() - started) * 1000),
                "chunk_count": chunk_count,
                "failure_category": failure,
            }
        )
    )


def indexing_version() -> str:
    settings = get_settings()
    return (
        f"recursive-v1-{TOKENIZER_REVISION}-"
        f"{settings.rag_chunk_size_tokens}-{settings.rag_chunk_overlap_tokens}"
    )


def insert_for(db: AsyncSession, model):
    return (pg_insert if db.bind.dialect.name == "postgresql" else sqlite_insert)(model)


def compatible(document: RagDocument) -> bool:
    return (
        document.indexing_version == indexing_version()
        and document.embedding_model == QWEN_MODEL
        and document.embedding_dimensions == QWEN_DIMENSIONS
    )


def status(document: RagDocument | None) -> dict:
    if document is None:
        return {"status": "not_prepared"}
    if document.state == "pending":
        expiry = document.claim_expires_at
        if expiry is not None and expiry.tzinfo is None:
            expiry = expiry.replace(tzinfo=UTC)
        if expiry is None or expiry <= now():
            return {"status": "failed", "reason": "preparation_interrupted"}
        return {"status": "pending"}
    if document.state == "ready" and not compatible(document):
        return {"status": "not_prepared", "reason": "index_incompatible"}
    return {
        "status": document.state,
        **({"reason": document.failure_reason} if document.failure_reason else {}),
    }


async def document_for(db: AsyncSession, youtube_id: str) -> RagDocument | None:
    return await db.scalar(select(RagDocument).where(RagDocument.youtube_video_id == youtube_id))


async def throttle(db: AsyncSession, user_id: str):
    timestamp = now()
    expired = RagRateLimit.window_start <= timestamp - timedelta(minutes=1)
    stmt = insert_for(db, RagRateLimit).values(user_id=user_id, window_start=timestamp, count=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RagRateLimit.user_id],
        set_={
            "count": case((expired, 1), else_=RagRateLimit.count + 1),
            "window_start": case((expired, timestamp), else_=RagRateLimit.window_start),
        },
        where=or_(expired, RagRateLimit.count < 10),
    ).returning(RagRateLimit.count)
    count = await db.scalar(stmt)
    await db.commit()
    if count is None:
        raise RagError("rate_limited", 429)


async def prepare(db: AsyncSession, video: Video) -> dict:
    started = monotonic()
    youtube_id = video.youtube_video_id
    document = await document_for(db, youtube_id)
    if document and status(document)["status"] == "ready":
        return {"status": "ready"}
    embeddings.configuration()
    claim = new_id()
    timestamp = now()
    values = dict(
        id=new_id(),
        youtube_video_id=video.youtube_video_id,
        indexing_version=indexing_version(),
        embedding_model=QWEN_MODEL,
        embedding_dimensions=QWEN_DIMENSIONS,
        state="pending",
        failure_reason=None,
        claim_id=claim,
        claim_expires_at=timestamp + timedelta(minutes=5),
        created_at=timestamp,
        updated_at=timestamp,
    )
    stmt = insert_for(db, RagDocument).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[RagDocument.youtube_video_id],
        set_={k: v for k, v in values.items() if k not in {"id", "youtube_video_id", "created_at"}},
        where=and_(
            or_(
                RagDocument.state != "pending",
                RagDocument.claim_expires_at <= timestamp,
                RagDocument.claim_expires_at.is_(None),
            ),
            # A racing request must not replace a newly compatible ready index.
            or_(
                RagDocument.state != "ready",
                RagDocument.indexing_version != values["indexing_version"],
                RagDocument.embedding_model != QWEN_MODEL,
                RagDocument.embedding_dimensions != QWEN_DIMENSIONS,
            ),
        ),
    ).returning(RagDocument.id)
    document_id = await db.scalar(stmt)
    await db.commit()
    if document_id is None:
        db.expire_all()
        return status(await document_for(db, youtube_id))

    guard = and_(
        RagDocument.id == document_id,
        RagDocument.claim_id == claim,
        RagDocument.state == "pending",
    )
    try:
        async with asyncio.timeout(90 + get_settings().transcription_time_allowance):
            db.expire_all()
            document = await db.get(RagDocument, document_id)
            transcript = document.transcript
            if not transcript or not transcript.strip():
                transcript = await db.scalar(
                    select(AIContent.transcript).where(
                        AIContent.youtube_video_id == values["youtube_video_id"]
                    )
                )
            await db.commit()
            if not transcript or not transcript.strip():
                transcript = await get_transcript(youtube_id, db=db)
            if not transcript.strip():
                raise RagError("no_captions", 422)
            # Save source independently, before embedding, for retries after provider failure.
            saved = await db.execute(
                update(RagDocument)
                .where(guard, RagDocument.claim_expires_at > now())
                .values(
                    transcript=transcript,
                    content_hash=hashlib.sha256(transcript.encode()).hexdigest(),
                )
                .execution_options(synchronize_session=False)
            )
            await db.commit()
            if not saved.rowcount:
                return {"status": "pending"}
            settings = get_settings()
            passages = await asyncio.to_thread(
                chunks,
                transcript,
                settings.rag_chunk_size_tokens,
                settings.rag_chunk_overlap_tokens,
            )
            vectors = await embeddings.embed_documents([passage[2] for passage in passages])
            # Row update locks the claim until all chunks and ready state commit together.
            published = await db.execute(
                update(RagDocument)
                .where(
                    RagDocument.id == document_id,
                    RagDocument.claim_id == claim,
                    RagDocument.state == "pending",
                    RagDocument.claim_expires_at > now(),
                )
                .values(state="ready", claim_id=None, claim_expires_at=None)
                .execution_options(synchronize_session=False)
            )
            if not published.rowcount:
                await db.rollback()
                return {"status": "pending"}
            await db.execute(delete(RagChunk).where(RagChunk.document_id == document_id))
            db.add_all(
                [
                    RagChunk(
                        document_id=document_id,
                        position=i,
                        start_offset=start,
                        end_offset=end,
                        text=text,
                        embedding=vectors[i],
                    )
                    for i, (start, end, text) in enumerate(passages)
                ]
            )
            await db.commit()
            operation("prepare", started, chunk_count=len(passages))
            return {"status": "ready"}
    except Exception as exc:
        await db.rollback()
        if isinstance(exc, RagError):
            safe = exc
        elif isinstance(exc, TranscriptError):
            safe = RagError(*TRANSCRIPT_ERRORS.get(str(exc), ("transcript_unavailable", 503)))
        else:
            safe = provider.provider_error(exc)
        await db.execute(
            update(RagDocument)
            .where(RagDocument.id == document_id, RagDocument.claim_id == claim)
            .values(
                state="failed",
                failure_reason=safe.code,
                claim_id=None,
                claim_expires_at=None,
            )
            .execution_options(synchronize_session=False)
        )
        await db.commit()
        operation("prepare", started, failure=safe.code)
        raise safe from None


async def retrieve(db: AsyncSession, document_id: str, vector: list[float]) -> list[RagChunk]:
    statement = (
        select(RagChunk)
        .join(RagDocument)
        .where(
            RagChunk.document_id == document_id,
            RagDocument.state == "ready",
            RagDocument.indexing_version == indexing_version(),
            RagDocument.embedding_model == QWEN_MODEL,
            RagDocument.embedding_dimensions == QWEN_DIMENSIONS,
        )
    )
    if db.bind.dialect.name == "postgresql":
        return list(
            await db.scalars(
                statement.order_by(
                    RagChunk.embedding.cosine_distance(vector), RagChunk.position
                ).limit(6)
            )
        )
    # Test-only fallback: PostgreSQL distance/operator behavior needs separate integration checks.
    rows = list(await db.scalars(statement))
    return sorted(
        rows, key=lambda row: (-sum(a * b for a, b in zip(row.embedding, vector)), row.position)
    )[:6]


async def ask(db: AsyncSession, video: Video, question: str, history: list[dict]) -> dict:
    async with asyncio.timeout(60):
        document = await document_for(db, video.youtube_video_id)
        if not document or status(document)["status"] != "ready":
            raise RagError("not_prepared", 409)
        embeddings.configuration()
        document_id = document.id
        video_id, title, youtube_id = video.id, video.title, video.youtube_video_id
        await db.commit()
        retrieval_question = await provider.rewrite(question, history)
        vector = await embeddings.embed_query(retrieval_question)
        records = await retrieve(db, document_id, vector)
        passages = [{"id": f"S{i + 1}", "text": row.text} for i, row in enumerate(records)]
        await db.commit()
        if not passages:
            raise RagError("not_prepared", 409)
        result = await provider.answer(question, history, passages)
        sources = {p["id"]: p["text"] for p in passages}
        if any(source not in sources for source in result.source_ids):
            raise RagError("invalid_citations", 502)
        if not result.sufficient:
            return {
                "status": "insufficient_evidence",
                "answer": "The retrieved transcript passages do not provide enough evidence to answer this question. Try a more specific question about the video.",
                "citations": [],
            }
        if not result.source_ids:
            raise RagError("invalid_citations", 502)
        return {
            "status": "answered",
            "answer": result.answer,
            "citations": [
                {
                    "sourceId": source,
                    "excerpt": sources[source],
                    "videoId": video_id,
                    "videoTitle": title,
                    "videoUrl": f"https://www.youtube.com/watch?v={youtube_id}",
                }
                for source in dict.fromkeys(result.source_ids)
            ],
        }
