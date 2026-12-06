"""Reusable video transcript indexing and exact, document-scoped retrieval."""

import asyncio
import hashlib
import json
import logging
from datetime import UTC, timedelta
from time import monotonic

from sqlalchemy import and_, case, delete, func, literal_column, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import QWEN_DIMENSIONS, QWEN_MODEL, RAG_TOP_K, get_settings
from ..models import AIContent, RagChunk, RagDocument, RagRateLimit, Video, new_id, now
from . import rag_embeddings as embeddings
from . import rag_provider as provider
from .rag_chunking import TOKENIZER_REVISION, chunks
from .rag_errors import RagError
from .rag_reranking import CloudflareReranker, rerank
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
TOP_K = RAG_TOP_K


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


def ready_chunks(document_id: str):
    ready = (
        select(RagDocument.id)
        .where(
            RagDocument.id == document_id,
            RagDocument.state == "ready",
            RagDocument.indexing_version == indexing_version(),
            RagDocument.embedding_model == QWEN_MODEL,
            RagDocument.embedding_dimensions == QWEN_DIMENSIONS,
        )
        .exists()
    )
    return select(RagChunk).where(RagChunk.document_id == document_id, ready)


async def retrieve(
    db: AsyncSession, document_id: str, vector: list[float], limit: int = TOP_K
) -> list[RagChunk]:
    statement = ready_chunks(document_id)
    if db.bind.dialect.name == "postgresql":
        return list(
            await db.scalars(
                statement.order_by(
                    RagChunk.embedding.cosine_distance(vector), RagChunk.position
                ).limit(limit)
            )
        )
    # Test-only fallback: PostgreSQL distance/operator behavior needs separate integration checks.
    rows = list(await db.scalars(statement))
    return sorted(
        rows, key=lambda row: (-sum(a * b for a, b in zip(row.embedding, vector)), row.position)
    )[:limit]


def bm25_statement(document_id: str, query: str, limit: int):
    score = literal_column("rag_chunks.search_terms").op("<@>")(
        func.to_bm25query(
            func.to_tsvector(literal_column("'pg_catalog.simple'::regconfig"), query),
            literal_column("'rag_chunks_bm25'::regclass"),
        )
    )
    return (
        ready_chunks(document_id).where(score < 0).order_by(score, RagChunk.position).limit(limit)
    )


async def retrieve_bm25(
    db: AsyncSession, document_id: str, query: str, limit: int
) -> list[RagChunk]:
    # Transaction-local settings also work with a transaction-pooled Neon connection.
    await db.execute(text("SET LOCAL lakebase_bm25.prefilter = on"))
    await db.scalar(select(func.set_config("lakebase_bm25.default_limit", str(limit), True)))
    return list(await db.scalars(bm25_statement(document_id, query, limit)))


def fuse_rankings(dense: list[RagChunk], lexical: list[RagChunk], k: int) -> list[RagChunk]:
    scores: dict[str, float] = {}
    chunks_by_id: dict[str, RagChunk] = {}
    for ranking in (dense, lexical):
        seen = set()
        for rank, chunk in enumerate(ranking, 1):
            if chunk.id in seen:
                continue
            seen.add(chunk.id)
            chunks_by_id.setdefault(chunk.id, chunk)
            scores[chunk.id] = scores.get(chunk.id, 0.0) + 1 / (k + rank)
    return sorted(
        chunks_by_id.values(), key=lambda chunk: (-scores[chunk.id], chunk.position, chunk.id)
    )


async def retrieve_ranked(
    db: AsyncSession,
    document_id: str,
    vector: list[float],
    rewritten: str,
    original: str,
    *,
    hybrid_limit: int,
) -> tuple[list[RagChunk], bool]:
    """Return ordered chunks and whether both retrieval methods contributed."""
    settings = get_settings()
    if not settings.rag_hybrid_search_enabled or db.bind.dialect.name != "postgresql":
        return await retrieve(db, document_id, vector), False

    dense = await retrieve(db, document_id, vector, settings.rag_dense_candidates)
    # Keep literal names and identifiers when the rewrite paraphrases or drops them.
    query = rewritten if rewritten == original else f"{rewritten}\n{original}"
    started = monotonic()
    try:
        async with db.begin_nested():
            lexical = await retrieve_bm25(db, document_id, query, settings.rag_bm25_candidates)
    except DBAPIError as exc:
        operation("retrieve_bm25", started, failure="database_error")
        if exc.connection_invalidated:
            await db.rollback()
            return await retrieve(db, document_id, vector), False
        return dense[:TOP_K], False
    operation("retrieve_bm25", started, chunk_count=len(lexical))
    if not lexical:
        return dense[:TOP_K], False
    return fuse_rankings(dense, lexical, settings.rag_rrf_k)[:hybrid_limit], bool(dense)


async def retrieve_passages(
    db: AsyncSession, document_id: str, vector: list[float], rewritten: str, original: str
) -> list[RagChunk]:
    records, _ = await retrieve_ranked(
        db, document_id, vector, rewritten, original, hybrid_limit=TOP_K
    )
    return records


async def ask(db: AsyncSession, video: Video, question: str, history: list[dict]) -> dict:
    settings = get_settings()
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
        records, hybrid = await retrieve_ranked(
            db,
            document_id,
            vector,
            retrieval_question,
            question,
            hybrid_limit=settings.rag_rerank_candidates if settings.rag_rerank_enabled else TOP_K,
        )
        await db.commit()
        if settings.rag_rerank_enabled and hybrid:
            run = await rerank(
                CloudflareReranker(settings.rag_rerank_model, settings.rag_rerank_timeout_seconds),
                retrieval_question,
                [row.text for row in records],
            )
            records = [records[index] for index in run.order[:TOP_K]]
        passages = [{"id": f"S{i + 1}", "text": row.text} for i, row in enumerate(records[:TOP_K])]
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
