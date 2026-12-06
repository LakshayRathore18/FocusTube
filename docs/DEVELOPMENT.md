# Development

## Install and configure

From the repository root, run `npm.cmd ci` and `uv sync --project backend`. Node packages use the root npm workspace/lockfile; Python packages use `backend/pyproject.toml` and `backend/uv.lock`. Do not install another frontend lockfile.

On a fresh checkout, copy `frontend/.env.example` to `frontend/.env.local` and `backend/.env.example` to `backend/.env`. Preserve existing files and auth secrets. Fill backend credentials locally; never paste them into source, logs, or chat.

| File | Loaded by | Contents |
| --- | --- | --- |
| `frontend/.env.local` | Vite | Node-side `BACKEND_URL` proxy target and browser-visible `VITE_APP_VERSION` |
| `backend/.env` | FastAPI, Alembic, backend scripts | Active database, Google OAuth, provider keys, session settings |
| `backend/.env.legacy.local` | Database safety preflight only | Preserved old settings used to reject the archived database target |

All three are ignored. The legacy file is local history, not a required configuration file on a new checkout. Never copy its old `DATABASE_URL` into active settings. Current database schema is managed by Alembic; use only non-destructive migrations against the new target.

## Run locally

In terminal one, from `backend/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --no-access-log --loop app.runtime:database_event_loop
```

In terminal two, from the repository root:

```powershell
npm.cmd run dev
```

Open `http://localhost:3000`. Use that hostname consistently for Google callbacks and cookies. The OAuth redirect URI remains `http://localhost:3000/api/auth/callback/google`. Vite forwards `/api/*` to FastAPI using the Node-side `BACKEND_URL`. The browser never receives that variable. Only `VITE_` variables are public; never give secrets that prefix.

The custom event loop is required for async psycopg on Windows. `--no-access-log` keeps OAuth query parameters out of Uvicorn logs. Application logs provide sanitized request IDs, route templates, durations, and statuses.

## Build and check

From the repository root:

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
npm.cmd run start
```

The root scripts run in `frontend/`. Direct workspace commands also work, for example `npm.cmd run dev --workspace @focustube/frontend`. Extra startup flags can be forwarded with `npm.cmd run start -- --host 127.0.0.1 --port 3000`. Build output is `frontend/dist/`. `start` runs Vite preview for local verification, not production hosting. Port 3000 is strict so a port conflict cannot silently change OAuth/cookie origins. Fonts are local npm assets.

From `backend/`:

```powershell
.\.venv\Scripts\ruff.exe check app tests migrations scripts
.\.venv\Scripts\ruff.exe format --check app tests migrations scripts
.\.venv\Scripts\python.exe -m pytest -q
```

Tests create isolated temporary SQLite databases and mock providers. They do not connect to the live database. The existing frontend lint backlog is recorded in [verification status](MIGRATION_STATUS.md); don't suppress it to make a folder reorganization appear clean.

## Explicit live checks

Run these from `backend/` only when the respective services are configured:

| Command | Effect |
| --- | --- |
| `python -m scripts.check_database` | Read-only target/schema/session preflight; refuses the archived database when its preserved URL is available |
| `python -m scripts.check_gemini` | Sends a short normal-text prompt to configured models; no database access |
| `python -m scripts.smoke_test` | Creates a temporary account/course/video, checks core APIs through the frontend API proxy, and removes its own account/records |
| `python -m scripts.diagnose_features` | Reads feature state and tests the image/transcript/AI provider path; consumes provider quota |
| `python -m scripts.diagnose_features --verify-api` | Generates/reuses AI through the frontend API proxy using a temporary account, checks storage/cache, then removes its account; successful shared AI cache remains |

Use `.\.venv\Scripts\python.exe` in place of `python` unless the environment is already activated. The last command also accepts `--fresh` to choose an owned course video without an AI cache row. Live checks must never be imported into ordinary tests or run automatically during installation/startup.

## Troubleshooting

- Frontend cannot reach API: confirm port 8000 is listening, `frontend/.env.local` has the expected `BACKEND_URL`, and `/api/health/ready` succeeds through port 3000.
- Missing Google image: images now load directly in the browser; check the source URL, browser network access and host CSP. There is no Next.js image optimizer.
- AI failure: check the safe reason code. Provider availability can vary between requests; keep the request/transcript/model constant when comparing implementations. Never infer a permanent model incompatibility from a single 503.
- Missing build dependency: run `npm.cmd ci` at root. Geist font files are installed with npm and bundled locally; the build does not fetch Google Fonts.
- Low disk space: stop the relevant frontend before cleaning its ignored `frontend/dist/` output. Do not delete source, database files, or user notes as build caches.

Deployment is separate from the migration. Publish `frontend/dist/` as static assets, configure same-origin `/api/*` forwarding before the `index.html` SPA fallback, and keep backend credentials on FastAPI. `BACKEND_URL` configures only the local Vite proxy; setting it on a static host does not create production rewrites. See the [hosting guide](DEPLOYMENT_GUIDE.md).

After a build, `node frontend/scripts/check-proxy.mjs` from root starts an isolated mock HTTP backend and ephemeral Vite dev/preview servers, checks deep links, assets, cookie/Origin/body forwarding, redirects, error statuses and sanitized failure logs, then closes all servers. It uses no real accounts, database or providers.

## Video chat development

Install dependencies and run `python -m scripts.setup_tokenizer` from `backend/` in the backend virtual environment. This fetches the revision-pinned, checksummed Qwen tokenizer into the ignored build cache. Runtime startup and tests use the installed asset without any inference network calls for tokenization. Complete this setup before running the chunking and RAG tests.

For optional reranking, use `python -m scripts.setup_tokenizer --reranker` to add the pinned BGE tokenizer and enable the flag in the backend environment. Automated reranker tests use a small in-memory tokenizer and a mocked HTTP transport. [Reranking setup](RAG_GUIDE.md#enable-or-roll-back-reranking)

Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` for Qwen3. Set `GEMINI_API_KEY` for chat answers and study materials and `SUPADATA_API_KEY` for fresh captions. `APIFY_API_TOKEN` optionally enables Whisper fallback. Its actor deadline and cost ceiling are set with `APIFY_RUN_TIMEOUT_SECONDS` and `APIFY_MAX_TOTAL_CHARGE_USD`. Keep these variables in `backend/.env`. RAG defaults to disabled. Hybrid retrieval requires revision `0006` on a confirmed PostgreSQL 16+ target with `lakebase_text`. A development database without the extension can use `0005` with `RAG_HYBRID_SEARCH_ENABLED=false`. [Transcript policy](ARCHITECTURE.md#transcript-extraction), [RAG rollout](RAG_GUIDE.md#configuration-and-rollout)

Backend pytest uses temporary SQLite databases and mocked inference and transcript providers. Run `npm.cmd run test` from the repository root for frontend tests. The following are explicit operator checks from `backend/`:

| Command | Operation |
| --- | --- |
| `python -m scripts.check_rag` | Read-only guarded database check and sample Cloudflare requests. |
| `python -m scripts.benchmark_rag --live` | Compare dense, BM25 and RRF on labeled examples in the isolated PostgreSQL test database. Uses Cloudflare quota. |
| `python -m scripts.verify_rag_postgres` | Uses dedicated `focustube_rag_test` for additive migration, vector, BM25 and concurrency checks with mocked providers. Pass `--fresh` for the separate fresh-install database. |
| `python -m scripts.smoke_rag` | Tests authenticated RAG APIs through ASGI using temporary accounts, the active database and real providers. Retains the shared index. |

Explicit checks that use providers consume quota. The PostgreSQL verifier cleans up its temporary rows and retains its isolated schema. Confirm the database target and authorization before any database-writing check. Review [verification status](RAG_STATUS.md) for the latest recorded results.
