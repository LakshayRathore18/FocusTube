# Current React and FastAPI architecture

React 19 renders the browser application, React Router owns navigation/data loaders, and Vite builds static assets. Vite proxies browser API requests in development/preview; production hosting supplies that proxy. FastAPI is the sole active owner of authentication, business APIs, PostgreSQL, YouTube, Supadata, optional Apify Whisper, Cloudflare Workers AI, and Gemini. This document describes implemented code, not proof of a completed production cutover.

```mermaid
flowchart LR
    Browser -->|localhost:3000| Frontend[React SPA / Vite]
    Frontend -->|same-origin /api proxy| API[FastAPI :8000]
    API --> DB[(New PostgreSQL database)]
    API --> Google[Google OAuth / OIDC]
    API --> YouTube[YouTube Data API]
    API --> Supadata[Supadata native captions]
    API --> Apify[Apify Whisper fallback]
    API --> Cloudflare[Cloudflare Workers AI Qwen3 embeddings]
    API --> Gemini[Gemini summaries and quizzes]
```

## Code map

| Path | Responsibility |
| --- | --- |
| `backend/app/config.py` | Validated settings from `backend/.env` |
| `backend/app/database.py` | Async SQLAlchemy sessions using psycopg |
| `backend/app/models.py` | Current database models and constraints |
| `backend/migrations/versions/0001_initial.py` | Explicit initial schema for a new empty target |
| `backend/app/main.py` | Routers, Origin validation, errors, sanitized JSON logs, health |
| `backend/app/dependencies.py` | Hashed-session lookup and ownership checks |
| `backend/app/routers/` | Auth, courses, videos, notes, statistics, AI |
| `backend/app/services/` | External provider adapters |
| `backend/tests/` | SQLite API/identity tests and mocked provider tests |
| `frontend/src/lib/backend.ts` | Abortable no-store browser API fetches and session/course lookup |
| `frontend/src/components/auth/` | Loader-backed auth context and protected React outlet |
| `frontend/vite.config.ts` | Local API proxy, sanitized proxy errors and 120-second timeout |
| `package.json` | npm workspace shortcuts; frontend dependencies are declared in `frontend/package.json` |
| `docs/archive/nextjs-ai-content.ts.txt` | Preserved pre-existing AI route comments/code |

## Identity and ownership

Authlib handles Google OAuth/OIDC state and identity validation. Only verified email identities are accepted. Accounts are matched by Google provider subject; matching email alone never links identities. A successful login rotates the presented application session.

The browser receives an opaque session token in `focustube_session`; only its SHA-256 hash and expiry are stored in PostgreSQL. Cookies are HttpOnly, SameSite=Lax, path `/`, and Secure when configured for HTTPS. Temporary OAuth state uses the signed `focustube_oauth` cookie with a ten-minute lifetime. Logout revokes the presented token and clears cookies.

Every data API verifies the session and ownership. Access to shared AI cache entries also requires an owned video. Browser route loaders send same-origin cookies, use `no-store`, bound requests to ten seconds and abort on navigation. The root loader rechecks the session on navigation/revalidation. Auth-service failures show a retryable error rather than being treated as logout; missing/expired sessions redirect protected routes to sign-in. Backend authorization remains authoritative. Course 403/404 responses use a safe not-found view. Playlist sync revalidates the course loader without a full document reload.

## Data and imports

The schema contains users, accounts, sessions, courses, videos, notes, and shared AI content. IDs are UUID strings. Models use snake_case columns; JSON responses preserve camelCase fields and `_count` aggregates.

Course import fetches paginated playlist entries, deduplicates YouTube video IDs, skips private/deleted entries, and writes course/videos transactionally. A user cannot import the same playlist twice. Sync locks the course row, updates metadata, inserts new videos, and archives missing videos with `is_available=false`, preserving their notes and progress. Course deletion cascades to its videos and notes while leaving globally shared AI content intact.

Notes retain the existing rich text HTML format. Blank rich text is rejected. Playback position must be an integer within range or null to clear it; status cannot be null.

## AI pipeline

AI content is globally keyed by YouTube video ID; unlock timestamps belong to each user's video row. The request first checks ownership, then reuses ready content or atomically claims a generation attempt. Claims expire after two minutes, have unique claim IDs, and allow at most three attempts. Conditional updates are evaluated by the database, avoiding Python-side comparison of SQLite naive timestamps with aware UTC timestamps.

No database transaction is held during the provider pipeline. Study-material generation reads saved transcripts first and commits the full validated source under its claim before sending the first 20,000 characters to Gemini. See [transcript extraction](#transcript-extraction). Pydantic validates the summary and four-option quiz shape. Generation is bounded to 90 seconds; configured model failover uses a shorter primary deadline and bounds output size. Outage/configuration/timeout failures refund the claim attempt, while genuine content failures retain the three-attempt cap. A worker can publish only while its claim ID is still current; a replaced worker cannot overwrite results or unlock content.

Course polling runs at most 45 checks every two seconds; workspace polling runs at most 30 checks every three seconds. Each allows only one polling request at a time and stops on success, failure, or exhausted checks. Requests have a 100-second client timeout. This is synchronous request-based generation, not a durable job system.

## Scope and limits

The archived database is never a migration target. No data backfill is planned. New Neon schema alignment, real Google login, core API persistence, and real AI generation have been verified separately from unit tests. PostgreSQL claim concurrency, live playlist import/sync, and a complete browser walkthrough remain pending; see [verification status](MIGRATION_STATUS.md). Tests against SQLite do not prove those properties.

Video transcript RAG is implemented separately from summary generation. See the beginner-friendly [RAG guide](RAG_GUIDE.md) and [verification status](RAG_STATUS.md). Course-wide and personal-note retrieval, timestamped ingestion, worker queues and deployment remain deferred.

## Transcript extraction

Study materials check `ai_content.transcript` then `rag_documents.transcript`. RAG checks those caches in the opposite order. The complete usable transcript is cached before embedding or Gemini generation, so retries and other features can reuse it independently of AI content status. Separating transcript providers from Gemini keeps caption availability independent of Gemini's quota and lets the same text feed multiple features.

Supadata sends native captions in `mode=native` with a 30-second deadline. Publisher captions avoid a separate paid speech-recognition run when usable text already exists. The service accepts nonempty text or joins caption segments. Only recognized caption absence triggers Apify. Supadata 206, a `transcript-unavailable` response, or an empty parsed transcript qualify. YouTube video unavailability, invalid credentials, quota, network and unexpected provider failures return their safe error path.

If `APIFY_API_TOKEN` is configured, FocusTube calls the `firsthand/audio-video-transcription` actor with publisher transcripts and optional enrichments disabled. It omits a language hint so Whisper detects the language. Hosted Whisper supports multilingual speech and keeps audio handling, model weights and inference off the web backend. Results depend on Apify and the actor's YouTube access and transcription quality. The service accepts exactly one result with `status=ok`, nonempty text, no flagged truncation and no explicit no-speech flag. The absence of a provider truncation flag is accepted. The implementation cannot independently establish transcript completeness or language accuracy.

The default actor deadline is 90 seconds (`APIFY_RUN_TIMEOUT_SECONDS`, valid 1 to 120), with five extra seconds for the synchronous HTTP call. `APIFY_MAX_TOTAL_CHARGE_USD` defaults to $0.25 per run and is passed to Apify with restarts disabled. It is a per-run parameter, separate from the account's billing limits. Before starting a billable actor run, a conditional database upsert commits a five-minute retry deadline per YouTube video. Migration `0004` adds `ai_content.apify_retry_after`. This coordinates fallback across chat and study requests, including across processes and restarts. While the cooldown is active, an overlapping request reuses a cached result if one exists or returns `transcription_retry_later`. A timeout can leave a remote run or charge outstanding. The synchronous request may lose the run ID, so expiry can permit a later billable retry and there is no exactly-once billing guarantee.

Valid Whisper text is committed to the shared AI cache under the active reservation before downstream work starts. Without a valid transcript, no index or new study material becomes ready. The API maps absence, deadline, cost, credentials and temporary failures to safe codes. Provider logs use timing, a validated language tag and a failure category. Keep the provider credentials in the backend and apply `0004` before enabling optional fallback. See [development setup](DEVELOPMENT.md) and [API contracts](API.md).

## Video transcript RAG

The [pipeline diagrams](RAG_GUIDE.md) show ingestion and retrieval. FastAPI checks the session and video ownership before shared cache access. Preparation claims the YouTube video, preserves the complete transcript, creates overlapping Qwen-token chunks and sends batches to Cloudflare. An active five-minute claim gates publication. Provider calls run outside transactions, while the final transaction replaces chunks and marks the document ready together. The RAG request budget is 90 seconds plus the optional transcription allowance. PostgreSQL stores the exact source slices and character offsets.

The embedding space is set by the model. MiniLM originally supplied compact English vectors and removed embedding API quota for a small deployment. Qwen3 supports multilingual retrieval, including **cross-lingual retrieval**, where a question and relevant passage can use different languages, such as an English question about a Hindi video. Hosting it on Workers AI removes model-weight loading and inference from FastAPI. It adds network latency, quota and a remote provider dependency. Each 1,024-dimensional embedding has 1,024 output coordinates. The separate 8,192-token context window bounds input text. Equal output length alone cannot establish compatibility across different models. Model, dimensions, tokenizer revision, split algorithm and settings must all match before retrieval. See the [Qwen model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B).

Character counts vary in how much model input they represent across scripts. The tokenizer measures the actual input budget, and recursive boundary selection keeps nearby sentences together where possible. One vector per chunk connects search directly to its citation; averaging vectors from unrelated windows in a long passage can dilute the strongest match. The 512-token starting size balances local context and topical focus. Up to 64 tokens of overlap (~12.5%) bridges explanations across splits at the cost of duplicate context and embedding work. Smaller chunks can omit needed context. Larger chunks can span topics and cost more per retrieval. Semantic splitting would introduce additional decisions, latency and evaluation work. Use representative labeled retrieval examples to select chunk size and overlap before claiming an accuracy gain.

PostgreSQL holds passages, pgvector embeddings and `pg_catalog.simple` search terms. A single transaction publishes the compatible ready document and its passages. Gemini rewrites follow-ups when history is present and uses the original question when rewriting fails. The rewritten query drives exact cosine search in pgvector. The original wording also contributes to the lexical query so it retains exact terms.

Both searches use the same ready document filter. The dense search scores all eligible chunks by cosine distance. The BM25 query uses `lakebase_text` to prefilter its index scan to one document before taking matching candidates. Reciprocal rank fusion combines up to 20 candidates from each list with equal weight and `k=60`. If enabled, Cloudflare BGE scores a shortlist of up to 15 fused passages with the standalone query after the database transaction closes. Equal scores keep RRF order. A reranker failure keeps the original order. If BM25 returns no matches or fails inside its savepoint, the service uses dense results and skips reranking. Up to six original passages go to Gemini. FastAPI validates Gemini's source IDs and builds excerpts and links from the database. [Retrieval diagrams and index maintenance](RAG_GUIDE.md#part-two-answering-your-question)

The answer path has a 60-second deadline. The database enforces ten RAG mutations per user per minute. Conversation state stays in browser memory until workspace closure or video switching. Capability discovery hides chat when `RAG_ENABLED=false` (the source default). The workspace contains focus in its modal and flushes note edits before tab changes or closure.

AI generation progress uses the existing transcript/status/claim fields rather than a new table or stage column. The current claim commits the full transcript before Gemini generation; a replaced claim cannot advance or generate. An ownership-checked read-only `/videos/{id}/ai-progress` endpoint returns only stage/status. The shared `AiGenerationProgress` client component polls this endpoint during both the initial long POST and pending work, with bounded sequential requests and unmount cancellation. It is used by course rows and the Summary/Quiz workspace.
