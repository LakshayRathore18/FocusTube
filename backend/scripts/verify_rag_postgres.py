"""Explicit isolated PostgreSQL checks. Never imported by ordinary pytest.

Uses a dedicated test database on the confirmed active server.
Creates it if absent, applies additive migrations, and removes only rows created
by this run. The database/schema remain for repeat checks; no DROP/reset is used.
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from datetime import timedelta
from unittest.mock import AsyncMock, patch

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import QWEN_DIMENSIONS, QWEN_MODEL, get_settings
from app.models import Course, RagChunk, RagDocument, RagRateLimit, User, Video, new_id, now
from app.runtime import database_event_loop
from app.services import rag, rag_embeddings
from app.services.rag_errors import RagError
from scripts.check_database import check


def test_database_url(fresh=False):
    active = make_url(get_settings().database_url)
    name = "focustube_rag_test_fresh" if fresh else "focustube_rag_test"
    if active.database in {"focustube_rag_test", "focustube_rag_test_fresh"}:
        raise RuntimeError("ActiveDatabaseMustNotBeTestDatabase")
    return active, active.set(database=name)


async def alembic(test_url, *args):
    environment = dict(os.environ, DATABASE_URL=test_url.render_as_string(hide_password=False))
    # Capture migration output so failures never print a connection URL or SQL parameters.
    result = await asyncio.to_thread(
        subprocess.run,
        [sys.executable, "-m", "alembic", *args],
        env=environment,
        capture_output=True,
    )
    if result.returncode:
        raise RuntimeError(f"TestDatabaseAlembicFailed_{args[0]}")


async def verify(fresh=False):
    await check()
    active, test_url = test_database_url(fresh)
    admin = create_async_engine(active, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    try:
        async with admin.connect() as connection:
            exists = await connection.scalar(
                text("SELECT EXISTS (SELECT 1 FROM pg_database WHERE datname=:name)"),
                {"name": test_url.database},
            )
            if not exists:
                await connection.execute(text(f'CREATE DATABASE "{test_url.database}"'))
    finally:
        await admin.dispose()
    engine = create_async_engine(test_url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    user_id, course_id, video_id = new_id(), new_id(), new_id()
    youtube_id = "rag-test-" + new_id()[:16]
    vector = [1.0] + [0.0] * (QWEN_DIMENSIONS - 1)
    checks = []
    fixture_youtube = youtube_id + "lex"
    distraction_youtube = youtube_id + "other"
    seeded_before_migration = False
    schema_ready = False
    try:
        async with engine.connect() as db:
            current = await db.scalar(text("SELECT to_regclass('alembic_version') IS NOT NULL"))
            revision = (
                await db.scalar(text("SELECT version_num FROM alembic_version"))
                if current
                else None
            )
        if revision in (None, "0001", "0002", "0003", "0004", "0005") and not fresh:
            await alembic(test_url, "upgrade", "0005")
            seeded_before_migration = True
        else:
            await alembic(test_url, "upgrade", "head")
        schema_ready = True
        if fresh and revision is None:
            async with factory() as db:
                assert not await rag.retrieve_bm25(db, new_id(), "OIDC", 20)

        async with factory.begin() as db:
            fixture, distraction = [
                RagDocument(
                    youtube_video_id=identifier,
                    indexing_version=rag.indexing_version(),
                    embedding_model=QWEN_MODEL,
                    embedding_dimensions=QWEN_DIMENSIONS,
                    state="ready",
                )
                for identifier in (fixture_youtube, distraction_youtube)
            ]
            db.add_all([fixture, distraction])
            await db.flush()
            passage = "OAuth OIDC HTTP/2 tls-handshake foo_bar v1.2 प्रकाश संश्लेषण."
            db.add(
                RagChunk(
                    document_id=fixture.id,
                    position=0,
                    text=passage,
                    start_offset=0,
                    end_offset=len(passage),
                    embedding=vector,
                )
            )
            for position in range(25):
                db.add(
                    RagChunk(
                        document_id=distraction.id,
                        position=position,
                        text="OIDC OIDC",
                        start_offset=0,
                        end_offset=9,
                        embedding=vector,
                    )
                )
        if seeded_before_migration:
            await alembic(test_url, "upgrade", "head")
            checks.append("populated 0005 to 0006 upgrade")
        elif revision is None:
            checks.append("fresh empty migration through 0006")
        await alembic(test_url, "check")

        async with factory.begin() as db:
            existing = await db.scalar(select(RagChunk).where(RagChunk.document_id == fixture.id))
            assert (existing.text, existing.end_offset, list(existing.embedding)) == (
                passage,
                len(passage),
                vector,
            )
            lexemes = await db.scalar(
                text(
                    "SELECT tsvector_to_array(search_terms) FROM rag_chunks WHERE document_id = :id"
                ),
                {"id": fixture.id},
            )
            assert {
                "oauth",
                "oidc",
                "http/2",
                "tls-handshake",
                "foo",
                "bar",
                "v1.2",
                "प्रकाश",
                "संश्लेषण",
            } <= set(lexemes)
            tokenization = (
                await db.execute(
                    text(
                        "SELECT alias, token, lexemes FROM ts_debug('pg_catalog.simple', :passage) WHERE lexemes IS NOT NULL"
                    ),
                    {"passage": passage},
                )
            ).all()
            new_passage = "ASGI mein अनुरोध kaise handle hota hai?"
            newest = RagChunk(
                document_id=fixture.id,
                position=1,
                text=new_passage,
                start_offset=len(passage),
                end_offset=len(passage) + len(new_passage),
                embedding=vector,
            )
            db.add(newest)
        settings = get_settings()
        with patch.object(settings, "rag_hybrid_search_enabled", True):
            async with factory() as db:
                early_match = bool(await rag.retrieve_bm25(db, fixture.id, "ASGI", 20))

                async def failing_bm25(session, *_args):
                    await session.execute(text("SELECT 1 / 0"))

                with patch.object(rag, "retrieve_bm25", failing_bm25):
                    assert (
                        len(await rag.retrieve_passages(db, fixture.id, vector, "OIDC", "OIDC"))
                        == 2
                    )
                    assert await db.scalar(text("SELECT 1")) == 1

        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM (ANALYZE) rag_chunks"))
        async with factory() as db:
            # For this tiny corpus the planner may otherwise prefer to score the document rows directly.
            await db.execute(text("SET LOCAL enable_sort = off"))
            await db.execute(text("SET LOCAL enable_seqscan = off"))
            statement = rag.bm25_statement(fixture.id, "OIDC", 1).compile(
                dialect=engine.dialect, compile_kwargs={"literal_binds": True}
            )
            plan = list(await db.scalars(text(f"EXPLAIN {statement}")))
            assert any("Index Scan using rag_chunks_bm25" in step for step in plan), plan
            for question, position in (
                ("OIDC", 0),
                ("TLS-handshake v1.2", 0),
                ("प्रकाश संश्लेषण", 0),
                ("ASGI mein अनुरोध", 1),
            ):
                matching = await rag.retrieve_bm25(db, fixture.id, question, 1)
                assert [(row.document_id, row.position) for row in matching] == [
                    (fixture.id, position)
                ]
            assert not await rag.retrieve_bm25(db, fixture.id, "nonexistentlexeme", 20)
            assert not await rag.retrieve_bm25(db, new_id(), "OIDC", 20)
            with patch.object(settings, "rag_hybrid_search_enabled", True):
                fused = await rag.retrieve_passages(db, fixture.id, vector, "ASGI", "ASGI")
                assert [row.id for row in fused] == [newest.id, existing.id]
            await db.delete(await db.get(RagChunk, newest.id))
            await db.commit()
            assert not await rag.retrieve_bm25(db, fixture.id, "ASGI", 20)
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("REINDEX INDEX CONCURRENTLY rag_chunks_bm25"))
        async with factory() as db:
            assert await rag.retrieve_bm25(db, fixture.id, "OIDC", 20)
            assert not await rag.retrieve_bm25(db, fixture.id, "ASGI", 20)
        checks.append(
            "BM25 tokenization, filtered candidates, no-match, insert/delete, reindex and savepoint fallback"
        )

        async with factory() as db:
            db.add(User(id=user_id, email=f"{user_id}@rag-test.invalid"))
            await db.flush()
            db.add(
                Course(
                    id=course_id, user_id=user_id, title="RAG test", youtube_playlist_id=course_id
                )
            )
            await db.flush()
            db.add(
                Video(
                    id=video_id,
                    course_id=course_id,
                    title="RAG test",
                    youtube_video_id=youtube_id,
                    position=0,
                )
            )
            await db.commit()
        started, release = asyncio.Event(), asyncio.Event()

        async def embedding(texts, **kwargs):
            started.set()
            await release.wait()
            return [vector for _ in texts]

        async def prepare():
            async with factory() as db:
                return await rag.prepare(db, await db.get(Video, video_id))

        with (
            patch.object(
                rag_embeddings, "configuration", return_value=("https://example.invalid", "test")
            ),
            patch.object(
                rag,
                "get_transcript",
                AsyncMock(return_value="A full transcript with examples. " * 1200),
            ),
            patch.object(rag_embeddings, "embed_documents", embedding),
        ):
            first = asyncio.create_task(prepare())
            try:
                await asyncio.wait_for(started.wait(), 15)
                assert (await prepare())["status"] == "pending"
                async with factory() as db:
                    assert (
                        await db.scalar(
                            select(func.count())
                            .select_from(RagChunk)
                            .join(RagDocument)
                            .where(RagDocument.youtube_video_id == youtube_id)
                        )
                        == 0
                    )
                    await db.execute(
                        update(RagDocument)
                        .where(RagDocument.youtube_video_id == youtube_id)
                        .values(claim_expires_at=now() - timedelta(seconds=1))
                    )
                    await db.commit()
                with patch.object(
                    rag_embeddings,
                    "embed_documents",
                    AsyncMock(side_effect=lambda texts, **kwargs: [vector for _ in texts]),
                ):
                    assert (await prepare())["status"] == "ready"
            finally:
                release.set()
                await first
        checks.append(
            "migration, concurrent claim exclusion, expired-claim replacement and stale publisher rejection"
        )
        async with factory() as db:
            document = await rag.document_for(db, youtube_id)
            assert document.state == "ready"
            # Keep a legacy 768-dimensional document beside Qwen's 1024 values.
            # Retrieval must filter by document before comparing vector sizes.
            legacy = RagDocument(
                youtube_video_id=youtube_id + "old",
                indexing_version="legacy",
                embedding_model="legacy-768",
                embedding_dimensions=768,
                state="ready",
            )
            db.add(legacy)
            await db.flush()
            db.add(
                RagChunk(
                    document_id=legacy.id,
                    position=0,
                    text="Legacy passage",
                    start_offset=0,
                    end_offset=14,
                    embedding=[1.0] + [0.0] * 767,
                )
            )
            await db.commit()
            rows = await rag.retrieve(db, document.id, vector)
            assert len(rows) == 6
            assert not await rag.retrieve(db, legacy.id, vector)
            assert not await rag.retrieve_bm25(db, legacy.id, "Legacy", 20)
            distance = await db.scalar(
                select(RagChunk.embedding.cosine_distance(vector)).where(RagChunk.id == rows[0].id)
            )
            assert abs(distance) < 0.00001
            # A known opposite vector must sort behind matching vectors.
            rows[0].embedding = [-value for value in vector]
            await db.commit()
            nearest = await rag.retrieve(db, document.id, vector)
            assert nearest[0].id != rows[0].id
        checks.append(
            "mixed 1024/768-dimensional storage, exact cosine ranking and document filter"
        )

        async def throttle():
            async with factory() as db:
                try:
                    await rag.throttle(db, user_id)
                    return True
                except RagError as exc:
                    assert exc.code == "rate_limited"
                    return False

        results = await asyncio.gather(*(throttle() for _ in range(14)))
        assert sum(results) == 10
        checks.append("atomic throttle across fourteen independent PostgreSQL sessions")
    finally:
        try:
            if schema_ready:
                async with factory() as db:
                    await db.execute(delete(User).where(User.id == user_id))
                    await db.execute(
                        delete(RagDocument).where(
                            RagDocument.youtube_video_id.in_(
                                [
                                    youtube_id,
                                    youtube_id + "old",
                                    fixture_youtube,
                                    distraction_youtube,
                                ]
                            )
                        )
                    )
                    await db.commit()
                    assert await db.get(RagRateLimit, user_id) is None
        finally:
            await engine.dispose()
    print(
        json.dumps(
            {
                "passed": checks,
                "isolated_database": test_url.database,
                "new_chunk_matched_before_vacuum": early_match,
                "simple_tokenization": [list(row) for row in tokenization],
                "temporary_rows_removed": True,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fresh", action="store_true", help="Use the separate fresh-install test database."
    )
    try:
        asyncio.run(verify(parser.parse_args().fresh), loop_factory=database_event_loop)
    except Exception as exc:
        error = (
            str(exc)
            if type(exc) is RuntimeError and str(exc).startswith("TestDatabaseAlembicFailed_")
            else type(exc).__name__
        )
        print(json.dumps({"passed": False, "error_type": error}))
        raise SystemExit(1) from None
