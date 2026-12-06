# FocusTube interview Q&A: 49 questions

Updated **5 December 2026**. This is the shorter companion to [the project interview guide](INTERVIEW_QNA.md).

Start with **Q1, Q5-Q8, Q28-Q30, and Q33-Q36**. Those explain the project, architecture, AI generation, and million-user scaling. Read the rest as follow-up practice. Answers are speaking guides: use your own words and describe your contribution honestly.

**RAG has its own guide:** [RAG interview Q&A](RAG_INTERVIEW_QNA.md) explains the topics first, followed by interview questions and answers. RAG fundamentals, evaluation, guardrails, and vector-scaling Q&A have moved there.

**Current stack:** React 19, Vite 8, React Router 7, FastAPI, PostgreSQL/Neon, SQLAlchemy, psycopg, Alembic, Google OAuth/OIDC, Supadata, optional Apify Whisper, Gemini, and Cloudflare Qwen3. Video chat uses pgvector and `lakebase_text` BM25, fused with RRF.

**Proposed scaling work:** Redis, durable queues, read replicas and sharding require separate evaluation. Optional BGE reranking is implemented and defaults to off pending retrieval evaluation.

## Product and architecture — Q1-Q10

### Q1. Tell me about FocusTube.

“FocusTube turns YouTube playlists into a focused learning workspace. Users import a playlist as a course, track completion, save personal notes, generate summaries and quizzes, and ask transcript-grounded questions about individual videos. React handles the interface, FastAPI handles authentication and business logic, and PostgreSQL stores learning data and reusable AI resources.”

### Q2. What problem does it solve, and who uses it?

Self-directed learners often split their work between YouTube, notes, progress trackers, and AI chats. FocusTube brings these activities together around a course and its lessons. Study Library also lets users find saved resources across courses.

### Q3. Walk me through the main user journey.

Sign in with Google, import a YouTube playlist, open a lesson, watch its embedded video, mark completion, and save notes. Generate a summary/quiz for revision or prepare video chat and ask a question. Later, use the dashboard and Study Library to resume studying or find saved material.

### Q4. What makes this more than a CRUD application?

It combines CRUD with external-provider failures, session security, authorization, concurrent AI-generation claims, rich text autosave races, and semantic retrieval. The interesting engineering problem is sharing expensive public-video processing while keeping each user's notes, progress, and permissions private.

### Q5. Explain the architecture in detail.

The frontend is a browser SPA. React renders feature components; React Router controls routes, loaders, and protected navigation; Vite develops and builds the frontend. Browser requests use same-origin `/api/*` URLs.

FastAPI is a modular backend organized into routers, services, validation schemas, and database models. It authenticates requests, checks resource ownership, accesses PostgreSQL, and calls external providers. SQLAlchemy handles database interaction, psycopg is the PostgreSQL driver, and Alembic versions schema changes.

YouTube supplies metadata and video playback. The backend reuses cached transcripts or fetches Supadata native captions, with optional Apify Whisper after a caption miss. Cloudflare Qwen3 creates embeddings, PostgreSQL stores passages and their search indexes, and Gemini generates study content and grounded answers.

```mermaid
flowchart LR
    B[Browser: React SPA] -->|same-origin /api| P[Local Vite proxy / production proxy]
    P --> A[FastAPI: auth, ownership, business logic]
    A --> D[(PostgreSQL)]

    A --> G[Google OAuth/OIDC]
    A --> Y[YouTube metadata]
    A --> S[Supadata native captions]
    A --> W[Apify Whisper fallback]
    A --> M[Gemini generation]
    A --> E[Cloudflare Qwen3 embeddings]
    B --> V[YouTube embedded playback]
```

This is one modular backend, not a set of business microservices. Keeping these boundaries clear makes it possible to move expensive work into workers later.

### Q6. What happens when a user opens a protected course page?

React Router loads the session and course through abortable, no-store API calls. Missing sessions lead to sign-in; API failures produce an error state. FastAPI independently verifies the session and course ownership before returning data. Frontend protection improves navigation, but the backend is the security boundary. A user cannot bypass ownership by calling the API directly.

### Q7. Why use a separate frontend and backend?

The browser focuses on interaction, while Python owns data, identity, and AI processing. Credentials stay server-side, and the API can serve another client later. The trade-off is coordinating two applications, an API contract, and proxy/cookie configuration. For this project's authenticated workspace, that separation is useful; it is not automatically necessary for every application.

### Q8. Why this technology stack?

| Choice | Why it fits FocusTube | Trade-off |
| --- | --- | --- |
| React + TypeScript | Interactive study workspace, reusable components, typed client code | TypeScript does not validate incoming JSON at runtime |
| Vite + React Router | Static frontend build, route loaders, lazy pages, navigation cancellation | Production API forwarding and SPA fallback require explicit hosting configuration |
| FastAPI + Pydantic | Python AI integration, async HTTP endpoints, validated request/response structures | CPU work still needs bounded execution; async is not unlimited capacity |
| PostgreSQL / Neon | Relationships, transactions, ownership, cached transcripts and index state | Connections and query performance require management |
| SQLAlchemy + psycopg + Alembic | ORM/query layer, database driver, and versioned migrations | Developers still need SQL and transaction knowledge |
| Google OAuth/OIDC | Sign-in without building password storage and recovery | Reliance on external identity and correct callback/security configuration |
| PostgreSQL, Qwen3 and optional BGE | Exact cosine plus BM25 with RRF for one video. Optional cross-encoder scoring on the fused shortlist | Remote inference latency, lexical index maintenance and retrieval evaluation |
| Gemini + Supadata and optional Apify | Text generation and transcript acquisition through provider adapters | Quotas, outages, costs, and response validation |

Explain each choice in terms of the requirement and drawback, rather than saying it is “the best.”

### Q9. Why move away from Next.js, Auth.js, and Prisma?

The active design assigns server responsibilities to FastAPI and uses a React/Vite frontend. Next.js server features and a second JavaScript database/auth layer would duplicate those responsibilities. The migration simplifies ownership of backend behavior. This is a project-specific decision; server rendering could still be useful for a content-heavy, SEO-focused product.

### Q10. Why not MongoDB, Express, or microservices?

Users, courses, videos, notes, and sessions have clear relationships, so PostgreSQL fits naturally. Express could implement the API, but Python aligns with the current AI/backend code. Microservices would add network failures and operational overhead before independent deployment or scaling is demonstrated as necessary. Start with the existing modular backend and extract a service when measurements justify it.

## Frontend and user experience — Q11-Q17

### Q11. How do routing and authentication state work?

Routes live in `frontend/src/routes.tsx`. The root loader obtains the session, and `AuthProvider` exposes it to components. Protected layouts and loaders handle redirects and safe error states. Mutation flows revalidate relevant route data, such as the course after playlist sync.

### Q12. Why abort requests and use no-store fetches?

Aborting navigation-bound requests prevents obsolete work from updating the current screen. No-store avoids reusing stale authenticated responses through normal HTTP caching. Components also need late-response guards: cancellation alone does not guarantee every underlying operation stops immediately.

### Q13. How do you manage state without Redux?

Route loaders hold route-level data, context shares authentication, and component state handles local interactions such as tabs, editors, and chat messages. This is sufficient for the current scope. A client cache or broader state library would be a future choice if duplicated server-state fetching and synchronization became difficult.

### Q14. How does note autosave avoid losing the newest edit?

The Tiptap editor debounces nonempty changes for 1.5 seconds and serializes writes so older saves cannot finish after newer saves in the same editor flow. Before workspace transitions, it waits for pending work and flushes the latest content. Failed saves keep the editor open for retry. This does not resolve conflicting edits from separate devices; that would need version checking or a collaboration protocol.

### Q15. What does the video player actually track?

FocusTube embeds YouTube instead of hosting video files. The backend supports completion state and resume-position fields, but the current iframe UI uses manual completion and does not implement continuous playback-position tracking. Automatic tracking would require player event integration and throttled persistence.

### Q16. What does Study Library do, and where is its bottleneck?

It lists owned saved notes, unlocked ready summaries, and quizzes with search, filters, sorting, and pagination. Opening a saved resource does not start generation. Currently, the backend processes owned resource text in memory before paginating, so a large personal library can still be expensive. A scalable version would push filtering, indexed search, sorting, and pagination into the database.

### Q17. How do you handle usability, accessibility, and errors?

The workspace uses a modal with contained keyboard focus and focus restoration. Chat has a scrolling message area and reachable composer. Loading, empty, preparation, provider-failure, and retry states make asynchronous work understandable. Notes must finish saving before transitions. Keyboard and narrow-screen checks matter alongside successful API responses.

## Backend, database, and security — Q18-Q27

### Q18. How is the FastAPI application organized?

Routers define HTTP behavior; services handle providers and RAG; Pydantic schemas validate inputs and outputs; SQLAlchemy models define persistence. Dependencies provide the database session, authenticated user, and ownership helpers. This keeps provider details out of UI code and separates validation from storage.

### Q19. What are the main database relationships?

```text
User -> Accounts, Sessions, Courses
Course -> Videos -> Note
Video -> personal progress and AI unlock timestamp
YouTube video ID -> shared AIContent and RagDocument
RagDocument -> RagChunk with pgvector embeddings and BM25 search terms
User -> RAG rate-limit row
```

A `Video` row is a lesson inside a user's course, whereas a YouTube video ID identifies reusable public source material. A note belongs to that owned lesson. Shared summaries and indexes are stored independently of private learning state.

### Q20. Which database constraints matter?

Unique constraints prevent duplicate playlist imports for a user, duplicate YouTube lessons within a course, multiple notes for one owned video, and duplicate shared AI/index records for one YouTube ID. Foreign keys enforce relationships and deletion cascades. Check constraints restrict statuses and invalid progress. Application validation gives useful errors; database constraints protect against races and invalid writes.

### Q21. How do playlist import and sync work?

Import fetches paginated YouTube metadata, deduplicates IDs, skips unavailable entries, and writes the course and lessons transactionally. Sync locks the course row, updates existing metadata, inserts new lessons, and marks missing lessons unavailable. Archival preserves notes and progress when a playlist changes. Explicit course deletion removes its owned children while shared AI content survives.

### Q22. Explain Google login and application sessions.

Google OAuth/OIDC establishes identity through Authlib, including OAuth state and OIDC validation. Only verified identities are accepted; Google provider subject identifies the account, and matching email alone does not link accounts.

After login, FocusTube issues an opaque random application-session token. The browser receives it in an HttpOnly cookie; PostgreSQL stores its SHA-256 hash and expiry. Successful login rotates the presented session. Subsequent requests look up the hash and user; logout revokes the token. Google's identity token and FocusTube's application session have different roles.

### Q23. Why database sessions instead of JWT sessions?

Database sessions make server-side revocation and expiry checks straightforward. A stolen database session hash is not the raw bearer token. The trade-off is a database lookup and dependency on database availability. JWT sessions can reduce lookups, but revocation and changed permissions need additional design. Neither approach removes the need for authorization.

### Q24. How do you stop one user accessing another user's resources?

Every protected request validates the session and follows resource ownership, such as video -> course -> user. Shared-cache access also requires an owned video first. Notes, progress, and unlocks remain private even when public transcript processing is shared. Knowing an ID or hiding a button is never sufficient authorization.

### Q25. How do you protect cookies, mutations, and secrets?

Session cookies use HttpOnly, SameSite=Lax, and Secure for HTTPS deployments. Mutations require an exact allowed Origin. Sensitive responses use no-store, and backend/provider credentials remain in ignored backend settings. A frontend `VITE_` value is public. These controls require correct HTTPS/proxy setup and do not replace input validation or safe rendering.

### Q26. What about XSS, SQL injection, and malicious AI content?

Treat rich text, provider text, transcripts, and model output as untrusted. Use parameterized ORM queries, validated inputs, and safe rendering; any path rendering HTML needs a sanitization review. Do not claim a complete XSS audit from having a rich text editor. For AI, treat source text as evidence rather than instructions, and never let model output decide authorization or execute arbitrary actions.

### Q27. How do you change the schema safely?

Use reviewed, versioned Alembic migrations against the confirmed active database. Prefer additive changes: introduce nullable/defaulted fields, backfill, and tighten constraints later. Preserve the archived database. Never reset, drop, truncate, or apply a data-loss migration to make development easier. Compatibility across deployed application versions matters during rollout.

## Summaries, quizzes, and concurrency — Q28-Q32

### Q28. How are summaries and quizzes generated?

FastAPI checks ownership, reuses ready shared content or claims a generation attempt, obtains the transcript, and calls Gemini. The full transcript is saved, but summary/quiz generation sends only the first **20,000 characters**. Pydantic validates the result, including quiz structure. Ready content is shared by YouTube ID, while unlock timestamps belong to each user's video.

### Q29. How do you stop duplicate generation and stale results?

A database uniqueness constraint and conditional updates coordinate generation. Each attempt has a claim ID; only the current claim can publish. Summary claims become stale after two minutes, and content attempts are capped at three. If a replacement request takes over, a late old request cannot overwrite it. Coordination lives in the database rather than a process-local flag.

### Q30. How are provider failures and long requests handled?

Provider calls run outside database transactions. Summary generation has a 90-second pipeline deadline, bounded model fallback, and validated outputs. Outage/configuration/timeout failures refund attempts; genuine content failures retain the attempt cap. The UI uses bounded, nonoverlapping polling and safe error states. Requests remain request-bound: a claim is not a durable background job.

### Q31. Why does public-content caching still require authorization?

A global cache reduces repeated generation cost, but it does not grant access to every account or expose private resource state. Ownership is checked before cache access, and summary/quiz reads also respect the owned video's unlock. Chat preparation is independent of summary unlocks and still requires an owned video.

### Q32. What happens if the process dies halfway through?

A saved transcript can be reused, but request-bound processing may stop without completion. Expiring claims allow later requests to recover, and guarded publication prevents an obsolete request from winning later. This provides recovery on a later request, not guaranteed automatic execution. A durable queue would add persisted jobs, retries, and worker recovery.

## Scaling to millions — Q33-Q43

### Q33. What if one million users suddenly arrive?

“First I would clarify whether that means registered users, daily users, or simultaneous users, and what they are doing. Watching embedded YouTube videos is very different from requesting AI answers. I would estimate peak traffic, measure the current system, and protect expensive paths while scaling in stages.”

The proposed design serves static frontend assets through a CDN, balances API requests across backend instances, and moves long preparation/generation into durable workers. PostgreSQL remains authoritative; connection budgets, query optimization, shared-content reuse, and provider quotas must be managed. Add admission control so an AI burst does not take down notes and course access.

The current implementation has **no demonstrated million-user capacity**. Backend replication alone leaves database contention and provider quota to resolve.

### Q34. Give a simple capacity estimate.

Use explicit assumptions: one million daily users making 20 API calls each gives 20 million calls/day, about **231 requests/second on average**. A hypothetical 10x peak is about **2,315 requests/second**. If 1% of those peak requests are AI asks, that is about 23 asks/second. With a 20-second average answer duration, steady-state concurrency is roughly **460 in-flight asks**.

These are planning examples, not measured traffic or latency. Real capacity also depends on tokens/request, burstiness, cache hits, database queries, provider quotas, and retry traffic. One million simultaneous users requires a different estimate entirely.

### Q35. What would probably break first?

I would investigate provider quota/latency, Cloudflare embedding latency and quotas, long request lifetimes, database connections, and expensive library queries. A popular video can share preparation, but distinct questions still trigger answer generation. Instrument and load-test these paths to identify the actual first bottleneck rather than assuming it is React or PostgreSQL.

### Q36. Draw your proposed scalable architecture.

```mermaid
flowchart TD
    U[Users] --> CDN[CDN: static React assets]
    U --> EDGE[API gateway / load balancer]
    EDGE --> API[Multiple FastAPI instances]
    API --> DB[(PostgreSQL primary)]
    API --> CACHE[(Optional shared cache / quotas)]
    API --> Q[Durable job queue]
    Q --> W[Bounded indexing / generation workers]
    W --> DB
    W --> EMB[Embedding capacity]
    W --> PROVIDERS[Transcript / generation providers]
```

This is a proposal. Jobs would have persisted status and ownership-checked results; workers would handle retry and recovery. Keep urgent CRUD separate from expensive work, and scale workers according to backlog and provider allowance. A queue buffers work; it does not create unlimited processing capacity.

### Q37. How would a durable queue work safely?

An authorized request creates/reuses an idempotent job and returns a job ID with 202. Workers claim it, process outside long transactions, and publish under guarded ownership/version checks. Retries use bounded backoff and terminal failure states. Because delivery can repeat, processing and publication must be idempotent. Coordinate database job creation and enqueueing with a transactional outbox or another recoverable handoff. Do not claim exactly-once provider calls.

### Q38. How would you scale FastAPI and embeddings?

Run multiple API instances behind a load balancer with shared PostgreSQL sessions and claims. Budget database connections across processes and measure Neon retrieval, Cloudflare embeddings and Gemini generation separately. Local tokenization still uses CPU.

### Q39. How would you scale PostgreSQL?

Inspect slow queries and execution plans, add indexes matching measured filters/orderings, remove unnecessary row loading, and bound connection pools. Move Study Library search/pagination into SQL. Evaluate replicas for suitable stale-tolerant reads, while sessions, authorization changes, claims, and read-after-write flows need a deliberate consistency policy. Consider partitioning/sharding only after simpler changes and measured growth justify the complexity. PostgreSQL's [EXPLAIN guide](https://www.postgresql.org/docs/current/using-explain.html) explains how plans expose scan and join choices.

### Q40. What would you cache, and how would you invalidate it?

The project already reuses shared AI content, transcripts, and prepared indexes. A proposed shared cache could hold suitable metadata or expensive aggregates. Cache keys must include relevant user scope, filters, and source/model versions; mutations invalidate affected entries. Never serve one user's notes to another or let cache hits bypass ownership. Chat-answer caching also needs question/history/version handling and a quality/privacy review; it is not implemented.

### Q41. How would you handle AI costs, quotas, and abuse?

Track requests, tokens, cache hits, and cost per successful study session. Add global/provider/model concurrency limits, per-user budgets, bounded input/output, and backpressure. Reuse preparation and summaries, cap retries, and prioritize fair access. Cloudflare embedding and Gemini generation have independent quotas. During overload, keep ordinary learning features available and show an honest busy/retry state for AI.

### Q42. What consistency and reliability trade-offs matter at scale?

Saved notes should not falsely report success before persistence; conflicting devices need version-aware updates. Claims and permissions need authoritative checks. Dashboard aggregates can tolerate some delay if communicated. Provider outages should have bounded retries and circuit breaking, while durable workers recover interrupted jobs. Replicas and caches introduce stale reads, so define which operations can tolerate them.

### Q43. How would you prove the system can scale?

Define workload mixes and latency/error targets, then test concurrent sessions, reads, writes, imports, cached/uncached AI, and hot-video bursts. Use controlled providers for repeatable application limits and separate real-provider quota tests. Track p50/p95/p99 latency, errors, pool waits, CPU/RAM, queue age, and cost. Increase load until a target fails, fix the measured bottleneck, and retest. A user count without workload and test evidence proves little.

## Testing, deployment, and project defense — Q44-Q49

### Q44. How is this project tested, and what do those tests not prove?

Frontend checks include TypeScript, ESLint, Vitest and a production build. Backend checks include Ruff and SQLite/mocked-provider tests. The isolated PostgreSQL verifier exercises claims, throttling and native BM25. Live provider behavior and hosted OAuth require separate checks. [Verification status](RAG_STATUS.md)

### Q45. How would you deploy it correctly?

Build `frontend/dist/` and host it as static assets. Configure production `/api/*` forwarding before the `index.html` fallback so both APIs and deep links work. Run FastAPI separately with backend secrets, secure cookies and Google's matching callback. Install the pinned tokenizer and review the operator-run schema change before enabling chat. [Deployment guide](DEPLOYMENT_GUIDE.md)

### Q46. How would you monitor and debug a slow or failed AI request?

Start with a request ID and safe stage timings: authorization, transcript acquisition, embedding, retrieval, and generation. Check provider status/quota, database waits, CPU/RAM, and whether a compatible index existed. Compare an ordinary API request with an AI request to isolate the affected dependency. Logs should contain operational metadata, never session tokens, OAuth query strings, transcripts, raw SQL values, or provider URLs. Streaming could improve perceived responsiveness later; it would not remove slow processing.

### Q47. What was a difficult engineering issue, and how was it fixed?

One concrete example is AI claim timestamp handling: SQLite returned naive datetimes while application timestamps were UTC-aware. SQLAlchemy's Python-side bulk-update synchronization could fail when comparing them. Conditional claim predicates were evaluated by the database and UTC comparisons normalized, with regressions for exhausted and replaced claims. Explain this as an actual recorded bug; claim personal ownership only if accurate.

### Q48. What are the biggest limitations and your next priorities?

Current limits include request-bound AI work, in-memory library search, memory-only chat history, transcript-only evidence, and incomplete multilingual retrieval and factual answer evaluation. There is no demonstrated million-user load result. I would prioritize a labeled RAG evaluation set and observability, then durable jobs, database-side library queries, and measured capacity controls. Course/note retrieval and continuous player tracking are separate extensions.

### Q49. Why is this project worth discussing, and how would you defend your choices?

“It gave me concrete trade-offs to reason about: public AI reuse with private ownership, transactions around unreliable providers, stale-worker protection, autosave races, and grounded answers with inspectable sources. I can explain the current implementation, its limits, and what I would change under a measured workload.”

Be specific about your contribution and any AI/tool assistance. If asked something unimplemented, explain a proposal and its trade-off. A clear honest boundary is stronger than claiming production scale, perfect citations, or features the code does not have.

## Last-minute revision

Remember this flow: **Google login -> owned course/video -> learning resources -> full-transcript preparation -> relevant passages -> Gemini answer -> validated citations.**

Remember these distinctions: **shared public content versus private user state; summary prefix versus full-transcript RAG; exact source ID versus factual support; database claim versus durable job; registered users versus concurrent load.**

Useful source map:

| Topic | Read |
| --- | --- |
| Architecture and routes | [Architecture](ARCHITECTURE.md), [routes.tsx](../frontend/src/routes.tsx), [backend helpers](../frontend/src/lib/backend.ts) |
| Data, auth, ownership | [Models](../backend/app/models.py), [auth router](../backend/app/routers/auth.py), [dependencies](../backend/app/dependencies.py) |
| AI generation | [AI router](../backend/app/routers/ai.py) |
| RAG pipeline and embeddings | [RAG service](../backend/app/services/rag.py), [Cloudflare embeddings](../backend/app/services/rag_embeddings.py), [provider](../backend/app/services/rag_provider.py) |
| API and library | [API guide](API.md), [Study Library router](../backend/app/routers/study_library.py) |
| Operational evidence | [Migration status](MIGRATION_STATUS.md), [RAG status](RAG_STATUS.md), [latest continuation notes](development/SESSION_HANDOFF.md) |
| Longer explanations | [RAG guide](RAG_GUIDE.md), [deployment guide](DEPLOYMENT_GUIDE.md) |
