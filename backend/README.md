# FocusTube backend

FastAPI owns Google OAuth, database sessions, course/video/progress APIs, personal notes, statistics, playlist imports, transcripts, and AI generation. SQLAlchemy/psycopg access PostgreSQL; Alembic manages schema changes.

Video chat uses the independent RAG router and Cloudflare Workers AI for Qwen3 1,024-dimensional embeddings. PostgreSQL stores vectors through pgvector. Revisions `0002` and `0003` add storage and allow mixed dimensions. Revision `0004` adds the shared Apify cooldown, `0005` validates Qwen's dimensions, and `0006` builds a native BM25 index from saved text using `lakebase_text` on PostgreSQL 16+. Hybrid retrieval fuses exact cosine and BM25 rankings. Set `RAG_HYBRID_SEARCH_ENABLED=false` for dense-only retrieval. [RAG setup and verification](../docs/RAG_GUIDE.md#configuration-and-rollout)

Run `uv sync --locked` and `python -m scripts.setup_tokenizer` from this directory using the backend virtual environment. Set the backend-only credentials and chunk settings in `.env` using `.env.example`. RAG reuses cached transcripts and indexes that match the current model and split settings. For fresh transcripts it uses Supadata native captions and optional Apify Whisper. See the [RAG guide](../docs/RAG_GUIDE.md) for safe rollout, reindexing and rollback, and [architecture](../docs/ARCHITECTURE.md#transcript-extraction) for fallback policy.

Optional Cloudflare BGE reranking is disabled by default. Run `python -m scripts.setup_tokenizer --reranker` to install its pinned tokenizer, then set `RAG_RERANK_ENABLED=true` to test. The backend falls back to RRF if the reranker fails and keeps dense-only retrieval when BM25 is unavailable. [Reranking configuration and rollback](../docs/RAG_GUIDE.md#enable-or-roll-back-reranking)

From the repository root, install with `uv sync --project backend`. Configuration lives in ignored `backend/.env`, resolved independently of the working directory. Preserve existing settings; copy `.env.example` only on a fresh checkout. The archived database is never an active target.

From `backend/`, start the server:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --no-access-log --loop app.runtime:database_event_loop
```

The event loop supports async psycopg on Windows. Google callbacks use the frontend origin and `/api/auth/callback/google`. Local mutations require `Origin: http://localhost:3000`; viewing OpenAPI at port 8000 does not bypass that protection.

| Folder/file | Responsibility |
| --- | --- |
| `app/routers/` | HTTP handlers and domain operations |
| `app/services/` | External YouTube, Supadata, and Gemini adapters |
| `app/models.py` | Database tables/constraints |
| `app/schemas.py` | Validated inputs and serialization |
| `app/dependencies.py` | Session and ownership enforcement |
| `migrations/` | Versioned, non-destructive schema evolution |
| `tests/` | Isolated SQLite/mocked-provider regressions |
| `scripts/` | Explicit live checks; see the shared development guide |

Run checks from `backend/`:

```powershell
.\.venv\Scripts\ruff.exe check app tests migrations scripts
.\.venv\Scripts\ruff.exe format --check app tests migrations scripts
.\.venv\Scripts\python.exe -m pytest -q
```

Before applying any migration, confirm that `DATABASE_URL` targets the separate FastAPI database. Never reset, wipe, drop, truncate, or migrate the archived target. The optional `.env.legacy.local` is preserved solely for the preflight safety comparison and is never loaded by application settings.

See [setup](../README.md), [development and operational checks](../docs/DEVELOPMENT.md), [architecture](../docs/ARCHITECTURE.md), and [API contracts](../docs/API.md).
