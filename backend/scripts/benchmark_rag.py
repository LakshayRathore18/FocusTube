"""Compare four retrieval modes on labeled video passages in a dedicated PostgreSQL database."""

import argparse
import asyncio
from collections import Counter
from dataclasses import dataclass
from math import ceil, log2
from pathlib import Path
from statistics import mean
from time import perf_counter

from pydantic import BaseModel, Field, TypeAdapter, model_validator
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import BGE_RERANK_MODEL, QWEN_DIMENSIONS, QWEN_MODEL, get_settings
from app.models import RagChunk, RagDocument, new_id
from app.runtime import database_event_loop
from app.services import rag
from app.services.rag_chunking import token_count
from app.services.rag_embeddings import QUERY_INSTRUCTION, embed_documents, embed_query
from app.services.rag_errors import RagError
from app.services.rag_reranking import CloudflareReranker, rerank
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
    "प्रकाश संश्लेषण में पौधे सूर्य के प्रकाश से अपना भोजन बनाते हैं।",
    "क्लोरोफिल सूर्य के प्रकाश को अवशोषित करता है।",
    "श्वसन में ग्लूकोज टूटता है और ऊर्जा निकलती है।",
    "प्रकाश संश्लेषण के दौरान ऑक्सीजन निकलती है।",
    "Photosynthesis converts light energy into chemical energy.",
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
    ("Hindi same script", "प्रकाश संश्लेषण क्या है?", {5, 10}),
    ("English to Hindi", "What keeps planets in orbit?", {6}),
    ("Hinglish same script", "Denominator ka kya matlab hai?", {7}),
    ("Hinglish to Hindi", "Plants sunlight se food kaise banate hain?", {5, 10}),
    ("Hindi gas", "प्रकाश संश्लेषण के दौरान कौन सी गैस निकलती है?", {13}),
    ("Hindi chlorophyll", "क्लोरोफिल का क्या कार्य है?", {11}),
    ("English gas", "Which gas is released during photosynthesis?", {13}),
    ("Hinglish gas", "Photosynthesis mein kaunsi gas release hoti hai?", {13}),
    ("English energy", "How is energy stored during photosynthesis?", {14}),
)


class Question(BaseModel):
    label: str = Field(min_length=1)
    query: str = Field(min_length=1, max_length=2000)
    rewritten: str | None = Field(default=None, min_length=1, max_length=2000)
    relevance: dict[int, int] = Field(min_length=1)


class LabeledVideo(BaseModel):
    passages: list[str] = Field(min_length=1)
    questions: list[Question] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_labels(self):
        if any(not passage.strip() for passage in self.passages):
            raise ValueError("Passages must contain text")
        for question in self.questions:
            if not question.query.strip() or (
                question.rewritten and not question.rewritten.strip()
            ):
                raise ValueError("Questions must contain text")
            if any(
                not 0 <= index < len(self.passages) or not 1 <= grade <= 3
                for index, grade in question.relevance.items()
            ):
                raise ValueError("Use zero-based passage positions and relevance grades 1–3")
        return self


def dataset(path: Path | None) -> list[LabeledVideo]:
    if path is None:
        return [
            LabeledVideo(
                passages=list(PASSAGES),
                questions=[
                    Question(label=label, query=query, relevance=dict.fromkeys(relevant, 1))
                    for label, query, relevant in CASES
                ],
            )
        ]
    return TypeAdapter(list[LabeledVideo]).validate_json(path.read_bytes(), strict=True)


@dataclass(frozen=True)
class Measurement:
    first: int | None
    recall: float
    reciprocal_rank: float
    ndcg: float
    duration_ms: float


def measure(rows: list[RagChunk], relevance: dict[int, int], duration_ms: float) -> Measurement:
    grades = [relevance.get(row.position, 0) for row in rows[: rag.TOP_K]]
    ranks = [rank for rank, grade in enumerate(grades, 1) if grade]
    first = ranks[0] if ranks else None

    def gain(values):
        return sum((2**grade - 1) / log2(rank + 1) for rank, grade in enumerate(values, 1))

    ideal = sorted(relevance.values(), reverse=True)[: rag.TOP_K]
    return Measurement(
        first,
        len(ranks) / len(relevance),
        1 / first if first else 0,
        gain(grades) / gain(ideal),
        duration_ms,
    )


def latency_summary(samples: list[float]) -> str:
    p95 = (
        f", p95={sorted(samples)[ceil(0.95 * len(samples)) - 1]:.1f} ms"
        if len(samples) >= 20
        else ""
    )
    return f"mean={mean(samples):.1f} ms{p95}"


async def evaluate(
    factory, documents: list[tuple[str, LabeledVideo]], settings, indexing_tokens: int
):
    metrics = {mode: [] for mode in ("dense", "bm25", "hybrid", "hybrid+rerank")}
    candidate_recall = []
    rerank_latencies = []
    fallbacks = Counter()
    rerank_tokens = query_tokens = requests = 0
    submitted = truncated = skipped = 0
    scorer = CloudflareReranker(settings.rag_rerank_model, settings.rag_rerank_timeout_seconds)
    for document_id, video in documents:
        for question in video.questions:
            rewritten = question.rewritten or question.query
            lexical_query = (
                rewritten if rewritten == question.query else f"{rewritten}\n{question.query}"
            )
            query_tokens += token_count(f"Instruct: {QUERY_INSTRUCTION}\nQuery:{rewritten}")
            started = perf_counter()
            vector = await embed_query(rewritten)
            embedding_ms = (perf_counter() - started) * 1000
            async with factory() as db:
                await db.connection()
                started = perf_counter()
                dense = await rag.retrieve(db, document_id, vector, settings.rag_dense_candidates)
                dense_ms = (perf_counter() - started) * 1000
                started = perf_counter()
                lexical = await rag.retrieve_bm25(
                    db, document_id, lexical_query, settings.rag_bm25_candidates
                )
                lexical_ms = (perf_counter() - started) * 1000

            started = perf_counter()
            hybrid = rag.fuse_rankings(dense, lexical, settings.rag_rrf_k) if lexical else dense
            hybrid_ms = embedding_ms + dense_ms + lexical_ms + (perf_counter() - started) * 1000
            shortlist = hybrid[: settings.rag_rerank_candidates if dense and lexical else rag.TOP_K]
            candidate_recall.append(
                len({row.position for row in shortlist} & question.relevance.keys())
                / len(question.relevance)
            )
            ranked = hybrid
            rerank_ms = 0.0
            if dense and lexical and len(shortlist) >= 2:
                run = await rerank(scorer, rewritten, [row.text for row in shortlist])
                ranked = [shortlist[index] for index in run.order]
                rerank_ms = run.duration_ms
                rerank_latencies.append(rerank_ms)
                rerank_tokens += run.input_tokens
                requests += bool(run.submitted)
                submitted += run.submitted
                truncated += run.truncated
                if run.failure:
                    fallbacks[run.failure] += 1
            else:
                skipped += 1

            for mode, rows, duration in (
                ("dense", dense, embedding_ms + dense_ms),
                ("bm25", lexical, lexical_ms),
                ("hybrid", hybrid, hybrid_ms),
                ("hybrid+rerank", ranked, hybrid_ms + rerank_ms),
            ):
                result = measure(rows, question.relevance, duration)
                metrics[mode].append(result)
                print(
                    f"{question.label:24} {mode:14} first relevant rank={result.first}  {duration:.1f} ms"
                )

    print(f"Retrieval at K={rag.TOP_K} includes query embedding for dense and hybrid modes.")
    for mode, results in metrics.items():
        count = len(results)
        print(
            f"{mode:14} Hits@1={sum(row.first == 1 for row in results)}/{count} "
            f"Recall@{rag.TOP_K}={mean(row.recall for row in results):.3f} "
            f"MRR@{rag.TOP_K}={mean(row.reciprocal_rank for row in results):.3f} "
            f"nDCG@{rag.TOP_K}={mean(row.ndcg for row in results):.3f} "
            f"{latency_summary([row.duration_ms for row in results])}"
        )
    print(f"Candidate recall before reranking={mean(candidate_recall):.3f} (macro average)")
    if rerank_latencies:
        print(f"Rerank stage latency: {latency_summary(rerank_latencies)}")
    attempts = len(rerank_latencies)
    failed = sum(fallbacks.values())
    fallback_rate = f"{failed / attempts:.1%}" if attempts else "n/a"
    truncation_rate = f"{truncated / submitted:.1%}" if submitted else "n/a"
    print(f"Rerank fallback rate: {failed}/{attempts} eligible queries ({fallback_rate})")
    print(f"Rerank skipped queries: {skipped}; fallback reasons: {dict(fallbacks)}")
    print(
        f"Rerank truncation rate: {truncated}/{submitted} submitted candidates ({truncation_rate})"
    )
    embedding_neurons = (indexing_tokens + query_tokens) * 1075 / 1e6
    print(
        f"Qwen estimated input tokens: indexing={indexing_tokens}, queries={query_tokens} "
        f"({embedding_neurons:.3f} estimated neurons)"
    )
    print(f"Rerank requests attempted={requests}, estimated paired input tokens={rerank_tokens}")
    if scorer.model == BGE_RERANK_MODEL:
        rerank_neurons = rerank_tokens * 283 / 1e6
        print(
            f"Estimated rerank quota: {rerank_neurons:.3f} neurons "
            f"({embedding_neurons + rerank_neurons:.3f} estimated total for this run)"
        )


async def main(videos: list[LabeledVideo]):
    await check()
    _, url = test_database_url()
    settings = get_settings()
    engine = create_async_engine(url, poolclass=NullPool)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    documents = [(new_id(), video) for video in videos]
    inserted = []
    try:
        async with engine.connect() as connection:
            ready = await connection.scalar(
                text("SELECT to_regclass('rag_chunks_bm25') IS NOT NULL")
            )
            if not ready:
                raise RuntimeError("Run scripts.verify_rag_postgres before benchmarking")
        for document_id, video in documents:
            vectors = await embed_documents(video.passages)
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
                for position, (passage, vector) in enumerate(
                    zip(video.passages, vectors, strict=True)
                ):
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
            inserted.append(document_id)
        async with engine.connect() as connection:
            await connection.execution_options(isolation_level="AUTOCOMMIT")
            await connection.execute(text("VACUUM (ANALYZE) rag_chunks"))

        indexing_tokens = sum(
            token_count(passage) for video in videos for passage in video.passages
        )
        await evaluate(factory, documents, settings, indexing_tokens)
    finally:
        try:
            if inserted:
                async with factory.begin() as db:
                    await db.execute(delete(RagDocument).where(RagDocument.id.in_(inserted)))
        finally:
            await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use your Cloudflare Workers AI quota.")
    parser.add_argument(
        "--dataset", type=Path, help="Use a reviewed JSON dataset instead of the synthetic cases."
    )
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required to call Cloudflare")
    try:
        videos = dataset(args.dataset)
        if not videos:
            parser.error("The dataset must include at least one video")
        asyncio.run(main(videos), loop_factory=database_event_loop)
    except RagError as exc:
        raise SystemExit(exc.code) from None
    except Exception as exc:
        raise SystemExit(type(exc).__name__) from None
