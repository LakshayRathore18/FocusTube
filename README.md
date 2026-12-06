# FocusTube

**Turn YouTube playlists into a focused learning workspace.**

### [Open FocusTube — Live App](https://focustube-v2.vercel.app/)

Watch lessons, track your progress, take rich text notes, and study with AI summaries, quizzes, and transcript-grounded video chat.

![FocusTube workspace preview](docs/images/focustube-preview.png)

## Table of contents

- [Features](#features)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Local setup](#local-setup)
- [Start the backend](#start-the-backend)
- [Start the frontend](#start-the-frontend)
- [Enable video chat](#enable-video-chat)
- [Development commands](#development-commands)
- [Troubleshooting](#troubleshooting)
- [Deployment](#deployment)
- [Documentation](#documentation)

## Features

- **Playlist courses:** Import YouTube playlists as courses and sync their lessons.
- **Progress tracking:** Resume videos, mark lessons complete, and review learning statistics on your dashboard.
- **Personal notes:** Write and revisit rich text notes alongside each video.
- **AI study material:** Generate summaries and quizzes from video transcripts.
- **Ask AI:** Ask questions about a video's transcript and inspect the retrieved source passages. Requires the optional video-chat setup below.
- **Study Library:** Search and filter saved notes, summaries, and quizzes across courses.
- **Google sign-in:** Keep your courses and study resources connected to your account.

## Tech stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 19, Vite 8, React Router 7, TypeScript, Tailwind CSS 4 |
| Notes editor | Tiptap |
| Backend | FastAPI, Python 3.12+, Uvicorn |
| Database | PostgreSQL / Neon, SQLAlchemy, psycopg, Alembic |
| Authentication | Google OAuth/OIDC through Authlib, database-backed sessions |
| Content and AI | YouTube Data API, Supadata native captions, optional Apify Whisper, Google Gemini |
| Video retrieval | pgvector exact cosine, Cloudflare Workers AI Qwen3 embeddings, `lakebase_text` BM25, reciprocal rank fusion |
| Checks | ESLint, TypeScript, Vitest, Ruff, pytest |

React handles the interface and browser navigation. Vite forwards `/api/*` to FastAPI in development and local preview; production hosting must configure that proxy separately. FastAPI owns authentication, authorization, database access, and provider calls. Database and provider credentials stay on the backend.

## Project structure

```text
focustube/
├── frontend/              React / Vite application
│   ├── src/pages/         Route page components (routes.tsx defines routing)
│   ├── src/components/    UI grouped by feature
│   ├── src/lib/           Frontend helpers and backend integration
│   ├── public/            Static assets
│   └── .env.example       Frontend configuration template
├── backend/               FastAPI application
│   ├── app/               Routers, services, models, and configuration
│   ├── migrations/        Alembic database migrations
│   ├── scripts/           Operational and provider checks
│   ├── tests/             Backend tests
│   └── .env.example       Backend configuration template
├── docs/                  Project guides and historical notes
├── package.json           Root npm workspace commands
└── package-lock.json      Shared npm lockfile
```

Run frontend npm commands from the repository root. Python commands run from `backend/` unless stated otherwise. See the [full project structure](docs/PROJECT_STRUCTURE.md) for a detailed code map.

## Local setup

The commands below use **Windows PowerShell** and native processes; Docker is not required.

### 1. Prerequisites

- Node.js 20.19+ or 22.12+ (a supported Node 22 release is recommended), with npm.
- Python **3.12 or newer** and `uv`.
- A separate PostgreSQL database. For the latest schema use PostgreSQL 16+ with pgvector and Neon `lakebase_text` support.
- Google OAuth credentials, a YouTube Data API key, and Supadata/Gemini API keys for transcript and AI features.

### 2. Install dependencies

From the repository root:

```powershell
npm ci
uv sync --project backend
```

Python dependencies are installed into `backend/.venv/`.

### 3. Configure environment files

Create local files from the templates without overwriting existing configuration:

```powershell
if (!(Test-Path frontend/.env.local)) {
    Copy-Item frontend/.env.example frontend/.env.local
}
if (!(Test-Path backend/.env)) {
    Copy-Item backend/.env.example backend/.env
}
```

In `frontend/.env.local`:

```dotenv
BACKEND_URL=http://127.0.0.1:8000
VITE_APP_VERSION=2.0.0
```

In `backend/.env`, configure the following:

| Variable | Purpose / local value |
| --- | --- |
| `DATABASE_URL` | Your separate PostgreSQL connection URL using `postgresql+psycopg://`; retain required TLS parameters |
| `FRONTEND_ORIGIN` | `http://localhost:3000` |
| `AUTH_SECRET` | A random secret of at least 32 characters; preserve an existing secret |
| `COOKIE_SECURE` | `false` for local HTTP; `true` for HTTPS |
| `SESSION_DAYS` | Session lifetime; defaults to `7` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Google OAuth client credentials |
| `YOUTUBE_API_KEY` | YouTube Data API v3 key |
| `SUPADATA_API_KEY` | Transcript provider key |
| `GEMINI_API_KEY` | Gemini generation key |
| `GEMINI_MODEL` | Primary generation model; see the backend template for the current default |
| `GEMINI_FALLBACK_MODEL` | Alternate generation model; set empty to disable fallback |
| `RAG_ENABLED` | `false` by default. Enable after completing video-chat setup |
| `RAG_HYBRID_SEARCH_ENABLED` | `true` by default. Set `false` for exact dense-only retrieval |
| `RAG_DENSE_CANDIDATES`, `RAG_BM25_CANDIDATES`, `RAG_RRF_K` | Hybrid starting values of 20, 20 and 60, with six final passages |
| `RAG_RERANK_ENABLED` | `false` by default. Enables Cloudflare cross-encoder reranking after RRF |
| `RAG_RERANK_MODEL` | `@cf/baai/bge-reranker-base` |
| `RAG_RERANK_CANDIDATES` | `15` by default, with an allowed range of 6–15 |
| `RAG_RERANK_TIMEOUT_SECONDS` | `5` by default, with an allowed range above 0 through 10 seconds |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN` | Required for chat embeddings with Workers AI |
| `RAG_CHUNK_SIZE_TOKENS`, `RAG_CHUNK_OVERLAP_TOKENS` | Initial Qwen tokenizer settings of 512 and 64 |
| `APIFY_API_TOKEN` | Optional Whisper fallback when native captions are unavailable |
| `APIFY_RUN_TIMEOUT_SECONDS`, `APIFY_MAX_TOTAL_CHARGE_USD` | Optional actor deadline and spending cap per run, default 90 seconds and $0.25 |

Both environment files are ignored by Git. Never commit credentials or put backend secrets in frontend configuration. The optional ignored `backend/.env.legacy.local` is used only by the database safety preflight; application runtime does not load it.

### 4. Prepare the database

Use a **separate database for FastAPI** and confirm the configured host/database before applying migrations. The localhost port `5433` URL in the template is a placeholder, not a provisioned database. The archived Prisma/Neon database must remain untouched; no data migration from it is required.

From `backend/`, after confirming the target:

```powershell
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
```

Migrations create the application schema and video-retrieval tables. Never reset, wipe, drop, truncate, or apply a migration that requires data loss. See [migration status](docs/MIGRATION_STATUS.md) and [RAG status](docs/RAG_STATUS.md) for existing setup and verification details.

### 5. Configure Google sign-in

Register this exact authorized redirect URI on your Google OAuth client:

```text
http://localhost:3000/api/auth/callback/google
```

Use `http://localhost:3000` consistently in your browser so the origin, cookies, and callback agree.

## Start the backend

Open a terminal at the repository root and run:

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload --no-access-log --loop app.runtime:database_event_loop
```

Keep this terminal running. The custom event loop supports async psycopg on Windows. `--no-access-log` keeps OAuth callback query strings out of Uvicorn access logs; the application provides sanitized request logs.

| Local endpoint | Purpose |
| --- | --- |
| [Backend health](http://127.0.0.1:8000/api/health) | Check that FastAPI is running |
| [Database readiness](http://127.0.0.1:8000/api/health/ready) | Check database connectivity |
| [API documentation](http://127.0.0.1:8000/docs) | Explore the generated OpenAPI reference |

Mutating API requests require an `Origin` matching `FRONTEND_ORIGIN`. Swagger requests from port `8000` will fail this check with the default local configuration; use the app for authenticated workflows and keep Origin protection enabled.

## Start the frontend

Open a **second terminal** at the repository root:

```powershell
npm run dev
```

Visit **[http://localhost:3000](http://localhost:3000)**. Both servers must stay running for the local app to work.

Sign in with Google, import a YouTube playlist in **Courses**, and open a lesson to begin. Your saved notes and AI study material are available in **Study Library**.

## Enable video chat

Video chat finds evidence with Qwen3 exact cosine search and native PostgreSQL BM25, fuses their rankings, and asks Gemini to answer from up to six passages.

1. Confirm the intended FastAPI database and apply the latest approved migrations. Revision `0006` requires PostgreSQL 16+ and Neon `lakebase_text`. It indexes existing text without re-embedding. Follow the RAG guide for [preflight and rollback](docs/RAG_GUIDE.md#configuration-and-rollout).
2. Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` in `backend/.env`. From `backend/`, install the pinned tokenizer:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.setup_tokenizer
   ```
3. Set `RAG_ENABLED=true` and restart the backend. Open **Ask AI** and select **Prepare video chat** when prompted.

Existing incompatible indexes rebuild from saved transcript text when available. Fresh transcripts use Supadata native captions first, with optional Apify Whisper when captions are unavailable. The backend loads tokenizer data only. See the [architecture guide](docs/ARCHITECTURE.md#transcript-extraction) for provider fallback and caching.

Optional BGE reranking scores up to 15 passages from hybrid search before Gemini sees the final six. Set it up with the pinned tokenizer and compare quality and latency before rollout. [RAG guide and rollout](docs/RAG_GUIDE.md#enable-or-roll-back-reranking)

## Development commands

From the repository root:

```powershell
npm run typecheck
npm run lint
npm run test
npm run build
```

To preview the production build locally, run `npm run start` after a successful build and keep the backend running separately. Vite writes static output to `frontend/dist/`; preview is not a production server. Geist fonts are installed with npm and bundled locally, so builds do not fetch Google Fonts.

From `backend/`:

```powershell
.\.venv\Scripts\ruff.exe check app tests migrations scripts
.\.venv\Scripts\ruff.exe format --check app tests migrations scripts
.\.venv\Scripts\python.exe -m pytest -q
```

Backend tests use isolated temporary SQLite databases and mocked providers. They do not prove real PostgreSQL migration, locking/concurrency, Google OAuth, or provider behavior. See [verification status](docs/MIGRATION_STATUS.md) for recorded results, current check results and outstanding manual checks.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Frontend cannot reach the API | Start the backend on port `8000`, check `BACKEND_URL`, and open `/api/health/ready` through the frontend. |
| Google login fails | Match the redirect URI exactly and use `localhost:3000` consistently. Check backend OAuth credentials. |
| Database connection fails | Replace the template URL, retain required TLS parameters, and confirm migrations against the intended target. |
| Video chat needs preparation | Install the pinned Qwen tokenizer, configure Cloudflare, enable RAG, restart, and prepare the video. |
| AI request fails or hits quota | Check provider configuration, quota, and the displayed error. Cloudflare, Gemini and transcript providers have independent allowances. |
| Deep links fail after hosting | Configure a fallback to `index.html` after the `/api/*` proxy rule. |

For more operational checks, see the [development guide](docs/DEVELOPMENT.md).

## Deployment

The deployed app is available at **[focustube-v2.vercel.app](https://focustube-v2.vercel.app/)**.

For hosting changes or your own deployment, follow the [deployment guide](docs/DEPLOYMENT_GUIDE.md). The React source lives in `frontend/` and its static build is `frontend/dist/`; FastAPI runs separately. Production hosting needs same-origin `/api/*` forwarding and a fallback to `index.html` for frontend routes. Keep provider/database credentials on that service and configure HTTPS origins, secure cookies, and the production Google OAuth callback for your deployment.

## Documentation

| Guide | Contents |
| --- | --- |
| [Documentation index](docs/README.md) | All current guides in one place |
| [Development guide](docs/DEVELOPMENT.md) | Local workflow and operational checks |
| [Project structure](docs/PROJECT_STRUCTURE.md) | Detailed folder and code map |
| [Architecture](docs/ARCHITECTURE.md) | Frontend/backend responsibilities and data flows |
| [API reference](docs/API.md) | Routes, authentication, and response contracts |
| [RAG guide](docs/RAG_GUIDE.md) | How transcript-grounded video chat works |
| [RAG status](docs/RAG_STATUS.md) | Retrieval verification and remaining limitations |
| [Migration status](docs/MIGRATION_STATUS.md) | Database migration and verification history |
| [Deployment guide](docs/DEPLOYMENT_GUIDE.md) | Hosting setup and safe deployment changes |
| [Session handoff](docs/development/SESSION_HANDOFF.md) | Development continuation notes |

Historical Prisma/Auth.js material is preserved under `docs/archive/legacy/`. Use the current guides and source files for the active React + FastAPI implementation.
