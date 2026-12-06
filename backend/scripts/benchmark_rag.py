"""Compare dense, BM25 and hybrid retrieval on labeled synthetic passages in PostgreSQL."""

import argparse
import asyncio
from math import fsum
from time import perf_counter

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import QWEN_DIMENSIONS, QWEN_MODEL, get_settings
from app.models import RagChunk, RagDocument, new_id
from app.runtime import database_event_loop
from app.services import rag
from app.services.rag_embeddings import embed_documents, embed_query
from app.services.rag_errors import RagError
from scripts.check_database import check
from scripts.verify_rag_postgres import test_database_url

# Each item is one labeled synthetic passage, all in the same synthetic video.
PASSAGES = (
    "OAuth uses PKCE with the S256 challenge method. The verifier stays with the client.",
    "An OIDC ID token carries claims about the authenticated user.",
    "Refresh tokens renew access when a short-lived credential expires.",
    "PostgreSQL VACUUM reclaims dead tuples and updates BM25 index statistics.",
    "REINDEX rebuilds an index from the contents of the table.",
    "पौधे सूर्य के प्रकाश से भोजन बनाते हैं। इसे प्रकाश संश्लेषण कहते हैं।",
    "गुरुत्वाकर्षण ग्रहों को उनकी कक्षा में रखता है।",
    "Denominator batata hai ki poore ko kitne barabar hisson mein baanta gaya hai.",
    "HTML headings give a page a navigable structure.",
    "A lock prevents two workers from publishing the same result concurrently.",
)
CASES = (
    (
        "Semantic paraphrase",
        "How can a client renew an expired credential without signing in?",
        {2},
    ),
    ("Exact identifier", "S256 PKCE", {0}),
    ("Abbreviation", "OIDC", {1}),
    ("Two relevant passages", "VACUUM and REINDEX index maintenance", {3, 4}),
    ("Hindi same script", "प्रकाश संश्लेषण क्या है?", {5}),
    ("English to Hindi", "What keeps planets in orbit?", {6}),
    ("Hinglish same script", "Denominator ka kya matlab hai?", {7}),
    ("Hinglish to Hindi", "Plants sunlight se food kaise banate hain?", {5}),
)


async def main():
    await check()
    _, url = test_database_url()
    settings = get_settings()
    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    document_id = new_id()
    inserted = False
    metrics = {mode: [] for mode in ("dense", "bm25", "hybrid")}
    try:
        async with engine.connect() as connection:
            ready = await connection.scalar(
                text("SELECT to_regclass('rag_chunks_bm25') IS NOT NULL")
            )
            if not ready:
                raise RuntimeError("Run scripts.verify_rag_postgres before benchmarking")
        vectors = await embed_documents(list(PASSAGES))
        async with factory.begin() as db:
            db.add(
                RagDocument(
                    id=document_id,
                    youtube_video_id="benchmark-" + document_id[:16],
                    indexing_version=rag.indexing_version(),
                    embedding_model=QWEN_MODEL,
                    embedding_dimensions=QWEN_DIMENSIONS,
                    state="ready",
                )
            )
            await db.flush()
            offset = 0
            for position, (passage, vector) in enumerate(zip(PASSAGES, vectors, strict=True)):
                db.add(
                    RagChunk(
                        document_id=document_id,
                        position=position,
                        text=passage,
                        start_offset=offset,
                        end_offset=offset + len(passage),
                        embedding=vector,
                    )
                )
                offset += len(passage) + 1
        inserted = True
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM (ANALYZE) rag_chunks"))

        for label, query, relevant in CASES:
            vector = await embed_query(query)
            async with factory() as db:
                # Open the connection before measuring database retrieval.
                await db.connection()
                started = perf_counter()
                dense = await rag.retrieve(db, document_id, vector)
                dense_ms = (perf_counter() - started) * 1000

                started = perf_counter()
                lexical = await rag.retrieve_bm25(
                    db, document_id, query, settings.rag_bm25_candidates
                )
                lexical_ms = (perf_counter() - started) * 1000

                started = perf_counter()
                pool = await rag.retrieve(db, document_id, vector, settings.rag_dense_candidates)
                words = await rag.retrieve_bm25(
                    db, document_id, query, settings.rag_bm25_candidates
                )
                hybrid = rag.fuse_rankings(pool, words, settings.rag_rrf_k) if words else pool
                hybrid_ms = (perf_counter() - started) * 1000

            for mode, rows, duration in (
                ("dense", dense, dense_ms),
                ("bm25", lexical, lexical_ms),
                ("hybrid", hybrid, hybrid_ms),
            ):
                ranks = [
                    rank
                    for rank, row in enumerate(rows[: rag.TOP_K], 1)
                    if row.position in relevant
                ]
                first = ranks[0] if ranks else None
                metrics[mode].append(
                    (first == 1, len(ranks) / len(relevant), 1 / first if first else 0, duration)
                )
                print(f"{label:24} {mode:7} first relevant rank={first}  {duration:.1f} ms")
    finally:
        try:
            if inserted:
                async with factory.begin() as db:
                    await db.execute(delete(RagDocument).where(RagDocument.id == document_id))
        finally:
            await engine.dispose()

    print(f"Database retrieval at K={rag.TOP_K}. Embedding latency is excluded.")
    for mode, results in metrics.items():
        hits, recalls, reciprocal_ranks, durations = zip(*results, strict=True)
        count = len(results)
        print(
            f"{mode:7} Hits@1={sum(hits)}/{count} Recall@{rag.TOP_K}={fsum(recalls) / count:.3f} "
            f"MRR@{rag.TOP_K}={fsum(reciprocal_ranks) / count:.3f} mean={fsum(durations) / count:.1f} ms"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use your Cloudflare Workers AI quota.")
    if not parser.parse_args().live:
        parser.error("--live is required to call Cloudflare")
    try:
        asyncio.run(main(), loop_factory=database_event_loop)
    except RagError as exc:
        raise SystemExit(exc.code) from None
    except Exception as exc:
        raise SystemExit(type(exc).__name__) from None
