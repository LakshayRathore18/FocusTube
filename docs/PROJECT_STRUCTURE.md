# Project structure

FocusTube is a repository containing two applications. React with Vite and React Router owns presentation and browser navigation; FastAPI owns identity, authorization, database access, and external providers.

```text
focustube/
|-- frontend/
|   |-- src/
|   |   |-- pages/                React route page components
|   |   |-- main.tsx              Browser entry point
|   |   |-- routes.tsx            Routes, session/course loaders, redirects
|   |   |-- globals.css           Tailwind and global styles
|   |   |-- components/
|   |   |   |-- auth/             Session provider and protected layout
|   |   |   |-- course/           Course/video UI and AI content modals
|   |   |   |-- dashboard/        Dashboard and first-time experience
|   |   |   |-- layout/           Navbar, sidebar, and application shell
|   |   |   |-- learning/         Shared study workspace and video chat
|   |   |   |-- study-library/    Cross-course saved resource browser
|   |   |   |-- notes/            Rich text editor
|   |   |   |-- search/           Search overlay
|   |   |   |-- settings/         Settings UI
|   |   |   `-- shared/           Reused UI such as the quiz player
|   |   `-- lib/                  Backend fetch helpers, auth types, UI utilities
|   |-- public/                   Static application assets
|   |-- .env.example              Frontend settings template
|   |-- index.html                HTML shell and metadata
|   |-- vite.config.ts            Build, alias, dev/preview API proxy
|   |-- scripts/check-proxy.mjs    Isolated HTTP proxy/deep-link verification
|   |-- tsconfig.json             TypeScript settings and @/* source alias
|   |-- eslint.config.mjs         Frontend lint rules
|   |-- postcss.config.mjs        Tailwind/PostCSS configuration
|   `-- package.json              Frontend dependencies and scripts
|-- backend/
|   |-- app/
|   |   |-- routers/              HTTP endpoints grouped by domain
|   |   |-- services/             YouTube, transcript, Cloudflare embeddings, chunking and Gemini services
|   |   |-- config.py             Validated backend environment settings
|   |   |-- database.py           Async engine/session factory
|   |   |-- dependencies.py       Session lookup and ownership enforcement
|   |   |-- main.py               App construction, middleware, health endpoints
|   |   |-- models.py             SQLAlchemy schema and constraints
|   |   |-- runtime.py            Windows-compatible database event loop
|   |   `-- schemas.py            Input validation and JSON serialization
|   |-- migrations/               Alembic environment and versioned schema changes
|   |-- scripts/                  Explicit live operational checks
|   |-- tests/                    Isolated API, auth, provider, and runtime tests
|   |-- .env.example              Backend environment template
|   |-- alembic.ini               Migration configuration
|   |-- pyproject.toml            Python dependencies and tooling
|   `-- uv.lock                   Reproducible Python dependency lock
|-- docs/
|   |-- development/              Session continuation record
|   |-- archive/                  Historical notes and retired diagnostics
|   `-- *.md                      Current guides and preserved master guide
|-- AGENTS.md                     Repository-wide agent instructions
|-- CLAUDE.md                     Pointer to the same agent instructions
|-- README.md                     Main setup entry point
|-- package.json                  npm workspace and root command shortcuts
`-- package-lock.json             Single npm dependency lock for the frontend
```

## Placement rules

The main navigation is Dashboard, Courses, Study Library, and Settings. `/study-library` browses saved notes, summaries, and quizzes directly, using `backend/app/routers/study_library.py`. Legacy `/learning` links redirect there; `/learning/[courseId]` checks ownership before redirecting with a course filter. The former course grid/resource selector components have been removed, while the shared workspace stays available to Courses.

Video chat uses `backend/app/routers/rag.py`, `backend/app/services/rag.py`, `rag_chunking.py`, `rag_embeddings.py` and `rag_provider.py` in the backend services. UI components include `VideoChat.tsx` and `LearningWorkspace.tsx` under `frontend/src/components/learning/`. Frontend interaction tests live in `frontend/tests/`; run them with root `npm.cmd run test`. See [RAG explained simply](RAG_GUIDE.md) for the complete RAG file map.

Revision `0006_rag_bm25.py` manages PostgreSQL's generated search terms and native BM25 index. `rag_reranking.py` scores an optional post-fusion shortlist and `rag_cloudflare.py` shares credentials and HTTP client setup with embeddings. `verify_rag_postgres.py` checks native retrieval in dedicated test databases and `benchmark_rag.py` compares four retrieval modes. [Verification and evaluation](RAG_GUIDE.md#manual-verification)

- Add page components in `frontend/src/pages/` and register routes/loaders in `frontend/src/routes.tsx`; group UI components by domain in `frontend/src/components/`.
- Keep browser code free of database and provider credentials. The browser uses same-origin `/api/*`; Vite forwards requests locally; production hosting must configure the same proxy before its SPA fallback.
- Add domain endpoints in `backend/app/routers/`, provider adapters in `backend/app/services/`, models in `models.py`, and validated request/response structures in `schemas.py`.
- Put schema changes in new Alembic versions. Do not reset either database or edit an already-applied migration to change live schema.
- Keep operational scripts explicit: unit tests must not depend on a running server, provider credentials, or the live database.
- Put shared product/development documentation under `docs/`. Preserve user-authored historical material in the archive rather than mixing it with current setup instructions.

## Local-only files

`node_modules/`, `frontend/dist/`, TypeScript build info, `backend/.venv/`, and Python caches are generated and ignored. npm can hoist dependencies to root `node_modules/`; that is expected for this workspace.

`frontend/.env.local` contains frontend settings. `backend/.env` contains active backend secrets. `backend/.env.legacy.local` preserves the previous application's settings solely for archive-target safety comparison; the application does not load it. None of these files belongs in Git. The original database remains untouched.
