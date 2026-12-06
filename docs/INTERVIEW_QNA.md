# FocusTube interview preparation: 264 questions with easy answers

Prepared on **15 November 2026** from the current repository source. RAG, transcript and frontend descriptions were refreshed on **5 December 2026**.

This is a practical interview workbook: project explanation, user journeys, architecture, technology choices, frontend, backend, databases, security, AI, RAG, concurrency, testing, deployment, system design, and difficult follow-ups. No document can predict every interview question, but these questions cover the main areas and teach you how to reason through new ones.

**How to use it:** Say each answer aloud in your own words. Start with the simple answer; explain the implementation only if asked. For design questions, explain the requirement, your choice, its drawback, and when you would change it.

**Be precise about ownership:** First-person answers below are speaking templates. Only say “I implemented” for work you actually implemented and understand. Explain AI/tool assistance honestly if asked. Do not memorize a claim you cannot demonstrate in the code.

## Contents

1. [Your introduction and product understanding: Q1–Q10](#1-your-introduction-and-product-understanding)
2. [User flows: Q11–Q24](#2-user-flows)
3. [Architecture: Q25–Q38](#3-architecture)
4. [Technology choices and alternatives: Q39–Q60](#4-technology-choices-and-alternatives)
5. [Frontend and React: Q61–Q76](#5-frontend-and-react)
6. [FastAPI and API design: Q77–Q90](#6-fastapi-and-api-design)
7. [Database design: Q91–Q110](#7-database-design)
8. [Authentication, authorization, and security: Q111–Q130](#8-authentication-authorization-and-security)
9. [Summaries and quizzes: Q131–Q146](#9-summaries-and-quizzes)
10. [Video RAG: Q147–Q174](#10-video-rag)
11. [Concurrency and reliability: Q175–Q186](#11-concurrency-and-reliability)
12. [Testing and evidence: Q187–Q198](#12-testing-and-evidence)
13. [Deployment and operations: Q199–Q210](#13-deployment-and-operations)
14. [One million users and scaling: Q211–Q240](#14-one-million-users-and-scaling)
15. [Debugging and incident questions: Q241–Q252](#15-debugging-and-incident-questions)
16. [Behavioral questions and project defense: Q253–Q264](#16-behavioral-questions-and-project-defense)
17. [Glossary](#17-glossary)
18. [Revision sheet, practice, and code references](#18-revision-sheet-practice-and-code-references)

## Read this first: what is actually implemented?

| Area | Current source | Interview boundary |
| --- | --- | --- |
| Application | React 19, Vite 8, React Router 7, TypeScript, Tailwind CSS 4 | Browser SPA with a production API proxy |
| Backend | One FastAPI application, organized into routers and services | A modular backend, not independently deployed business microservices |
| Database | PostgreSQL/Neon, async SQLAlchemy, psycopg, Alembic | Prisma is historical, not active |
| Identity | Google OAuth/OIDC with Authlib; opaque database-backed sessions | Auth.js and JWT application sessions are not active |
| Video | YouTube iframe and YouTube metadata API | FocusTube does not host, transcode, or stream the video files |
| Progress | Status and resume-position fields/API; manual completion in current player | Do not claim automatic second-by-second playback tracking; the current iframe does not wire that up |
| Notes | Tiptap HTML notes, debounced saving, serialized writes, flush before workspace transitions | No real-time collaborative editing or cross-device conflict resolution |
| Summary/quiz | Shared by YouTube video ID; per-owned-video unlock | Summary generation uses the first 20,000 transcript characters |
| Chat | Full-transcript, single-video RAG; Cloudflare Qwen3 embeddings and Gemini answers | Not whole-course RAG, personal-note RAG, video-frame analysis, or a general agent |
| Retrieval | Exact cosine with pgvector plus native BM25 within the selected ready document | RRF merges up to 20 candidates per list into up to six passages |
| Chat persistence | Prepared indexes in PostgreSQL; messages in browser component memory | Messages disappear on workspace closure/video switch; they are not saved conversations |
| Background work | Request-bound AI generation/preparation with database claims | Claims are not a durable worker queue |
| Throttling | Database-backed allowance for RAG prepare/ask: ten requests per user per minute | Not a complete platform-wide or provider-wide quota system |
| Study Library | Owned saved resources, search/filter/sort, paginated response | It currently processes owned resource text in backend memory before pagination |
| Scale | Some correctness controls and selected integration checks | No measured one-million-user capacity, production SLO, or load-test result is established |
| Hosting | A live URL appears in README; a separate frontend/backend deployment plan exists | This document did not inspect hosting dashboards or prove which revision is deployed |

Older documents contain superseded BGE/Gemini embedding choices, Learning hub screens, test counts, and lint failures. **Current source and the newest applicable continuation note take precedence.** Redis, queues, replicas, sharding, Kubernetes, streaming, and advanced retrieval below are proposals unless explicitly identified as current.

## 1. Your introduction and product understanding

### Q1. Tell me about FocusTube in 30 seconds.

“FocusTube turns YouTube playlists into a focused learning workspace. Users import a playlist as a course, track lesson completion, save personal notes, generate summaries and quizzes, and ask questions grounded in a video's transcript. React with Vite and React Router handles the interface; FastAPI handles identity, data, and AI; PostgreSQL stores user data and reusable study content.”

### Q2. Explain the project in two minutes.

“The problem is that watching educational videos and organizing learning are separate activities. FocusTube brings them together. A user signs in with Google, imports a playlist, and studies each lesson with notes and AI resources.

“The frontend uses React, Vite and React Router. Browser API calls go through the frontend origin to FastAPI. FastAPI verifies the session and ownership, uses PostgreSQL for persistence, and calls YouTube, Supadata, optional Apify Whisper, Cloudflare Workers AI and Gemini.

“Two interesting parts are safe AI reuse and video RAG. Summaries are shared by YouTube video ID, but access still requires an owned video and its unlock. Chat prepares the full transcript into overlapping embedded passages, retrieves relevant passages, and returns an answer with source excerpts.

“The current design favors understandable boundaries and correctness. For larger traffic, I would measure bottlenecks, move expensive work into durable jobs, and add capacity and quota controls.”

### Q3. What exact problem does it solve?

It reduces the friction around learning from playlists: remembering what you finished, finding your notes, revising a lesson, and asking a focused question. It organizes learning around existing videos rather than making users maintain separate spreadsheets, documents, and AI chats.

### Q4. Who is the target user?

A self-directed learner studying through YouTube playlists, such as a student learning programming. The strongest use case is a sequence of lessons where progress, notes, revision, and evidence-based questions matter. It is less useful for casual entertainment viewing.

### Q5. Why isn't this just YouTube with a different UI?

The product centers on a learner's course state and study artifacts. Notes, saved summaries, quizzes, and transcript questions live beside a lesson, and Study Library brings saved resources across courses together. YouTube remains the video delivery platform.

### Q6. What are the main features?

Google sign-in, playlist import and synchronization, course and lesson views, completion state, personal notes, AI summaries/quizzes, single-video chat with excerpts, dashboard statistics, and a searchable Study Library. Keep “API support for resume position” separate from fully integrated player tracking.

### Q7. What is the most technically interesting part?

“Sharing expensive AI work without sharing private state. Different users can study the same public video, so a summary or transcript index can be reused. But every request still checks ownership, personal notes stay private, and summary access uses a per-video unlock.”

### Q8. What makes this more than a basic CRUD project?

CRUD is the foundation, but provider failures, OAuth identity, concurrent generation claims, stale-request protection, full-transcript retrieval, index compatibility, source validation, and autosave races add real engineering decisions. Explain those mechanisms rather than describing AI as a magic API call.

### Q9. How would you measure product success?

Propose course activation, learners returning weekly, lesson completion, note creation, successful revision sessions, and helpfulness of cited answers. Operational metrics include failures, latency, and AI cost per useful study session. These are metrics to add; do not claim analytics experiments or measured improvements that are not recorded.

### Q10. What are the main limitations today?

Provider availability and quotas, transcript quality, no durable job queue, in-memory Study Library processing, no saved chat history, no course-wide retrieval, no timestamp citations, and no proven large-scale capacity. Multilingual Qwen retrieval and grounded-answer evaluation and actual hosted resource behavior need more evidence.

## 2. User flows

### Q11. Walk through a first-time user's journey.

The user signs in with Google, opens Courses, and imports a playlist. FocusTube creates their course and lesson records. They play a lesson, mark progress, write notes, or explicitly generate study material. Ask AI prepares that video's transcript when needed. Study Library later helps them find saved resources.

### Q12. What happens during Google login?

The browser visits `/api/auth/google` through the frontend proxy. FastAPI starts Google's redirect flow. Google returns to the frontend-host callback, which is forwarded to FastAPI. Authlib validates the OIDC flow, the backend resolves the provider identity, creates a fresh application session, sets the cookie, and redirects to the dashboard.

### Q13. What happens when a playlist is imported?

FastAPI validates/extracts a playlist ID and checks for an existing import by that user. It fetches playlist metadata and all pages of entries, removes duplicate video IDs, and skips private/deleted entries. It then inserts the course and videos in a transaction. A database uniqueness constraint also catches racing duplicate imports.

### Q14. What if the playlist has more than 50 videos?

The YouTube adapter follows `nextPageToken` until no page remains. Fifty is the page size used in the request, not the application's maximum course size. A future production version should also bound import work and handle very large playlists asynchronously.

### Q15. What if the playlist changes after import?

Sync fetches the latest entries, locks the owned course row for the write phase, updates metadata, adds new lessons, and marks missing lessons unavailable. It preserves those lessons' notes and progress. An unavailable lesson is archived rather than immediately deleted.

### Q16. What happens when a user opens a lesson?

The course page loads authorized course data, then the browser can open a YouTube iframe. Starting an unstarted video marks it in progress. Completion is an explicit user action. Notes and study resources open in the learning workspace. The iframe itself does not currently send continuous playback-position events to FastAPI.

### Q17. How does note saving work?

Tiptap produces HTML. After typing pauses for about 1.5 seconds, the frontend sends a PUT. Writes are serialized so older saves from that editor do not finish after newer ones. The workspace flushes pending changes before changing tabs or closing; a failed save keeps the editor open for retry.

### Q18. Why does an empty note need special handling?

Rich text such as `<p></p>` looks nonempty as a string but contains no useful text. Both client and backend check meaningful content. Clearing an existing note triggers deletion confirmation in the workspace. An untouched empty editor should not create a meaningless database record.

### Q19. What happens when “Generate AI notes” is clicked?

The backend checks ownership, reuses ready shared content or claims generation, fetches/reuses a transcript, saves it, and asks Gemini for a summary and quiz. It validates the JSON, publishes only under the current claim, and unlocks the selected owned video. The UI shows actual transcript/content stages.

### Q20. Can the user chat before generating a summary?

Yes. Chat preparation is independent of summary generation, completion, and AI unlocks. The user must own the video, RAG must be enabled, and the transcript index must be ready. This avoids forcing an unrelated feature before answering a lesson question.

### Q21. What exactly happens when a question is asked?

FastAPI checks session, ownership, feature state, input bounds, and the RAG allowance. It checks index compatibility, optionally rewrites a follow-up, embeds the retrieval question, finds up to six relevant passages from that video, and asks Gemini for a grounded answer. It validates source IDs and builds citations itself.

### Q22. How does Study Library work?

It lists saved personal notes and ready, unlocked summaries/quizzes from owned videos. Users search, filter by course/type, sort, and paginate. Opening a saved resource reads existing content and does not start generation. Archived lessons retain their saved resources. Chat is not a saved library resource.

### Q23. What happens when a user deletes a course or logs out?

Deleting an owned course cascades to its videos and personal notes. Shared AI content and shared RAG documents are separate and remain. Logout revokes the presented session token in the database and clears cookies. It does not currently mean “log out every device.”

### Q24. What happens if a provider or database is unavailable?

The app should show a safe error and preserve already saved work. Readiness returns 503 if the database cannot be reached. Provider adapters classify expected failures; long operations have deadlines. Retryable preparation can reuse saved transcripts. Do not imply offline note synchronization or universal automatic retry exists.

## 3. Architecture

```mermaid
flowchart LR
    B[Browser] --> N[React and Vite frontend]
    N -->|API rewrite or server fetch| F[FastAPI]
    F --> P[(PostgreSQL / Neon)]
    F --> G[Google identity]
    F --> Y[YouTube metadata]
    F --> S[Supadata native captions]
    F --> W[Apify Whisper fallback]
    F --> E[Cloudflare Qwen3 embeddings]
    F --> A[Gemini generation]
    B -->|Video iframe| V[YouTube video delivery]
```

### Q25. Describe your high-level architecture.

React renders the interface and FastAPI owns identity, business rules, database access and providers. PostgreSQL is the durable store. Cloudflare Workers AI hosts embeddings and Gemini handles generation. YouTube delivers the actual video to the embedded player.

### Q26. Is this a monolith or microservices?

The backend is a modular monolith: routers and services share one application and database. A separate frontend runtime does not automatically make each feature a microservice. This keeps deployment and transactions simpler while leaving clear boundaries for later extraction if needed.

### Q27. Why separate frontend and backend?

It gives a clear ownership boundary and makes Python's AI ecosystem available without putting provider/database logic in the UI application. The tradeoff is operating two runtimes, handling proxy behavior, and maintaining a network contract. For a simpler product, a single Next.js backend could also be reasonable.

### Q28. Why proxy API calls through the frontend origin?

The browser uses the same frontend origin for pages and `/api/*`. Vite proxies requests in development and Vercel forwards them to FastAPI in production. This simplifies the browser cookie/origin model and keeps client code independent of the backend hostname. It adds a proxy hop and requires real hosting timeout/cookie verification.

### Q29. Is a rewrite the same as an API implementation?

A rewrite forwards the request. FastAPI implements the route, authenticates the request and performs the work.

### Q30. How do route loaders call the backend?

`frontend/src/lib/backend.ts` fetches relative API paths with same-origin credentials, `cache: "no-store"` and a bounded request signal. The browser sends the session cookie. Local Vite and the production host forward the request.

### Q31. Where do business rules belong?

FastAPI is authoritative for ownership, session validity, allowed updates, AI access, and persistence. The frontend can hide buttons and validate inputs for usability, but a caller can bypass the UI. Security rules must survive direct HTTP calls.

### Q32. What are the router, service, and model layers?

A router handles HTTP input/output and dependencies. A service handles provider operations or reusable workflows such as retrieval. Models describe persisted data. The current code is pragmatic: some routers also contain database orchestration. It does not implement a strict repository/domain architecture everywhere.

### Q33. Why not make one service for every feature immediately?

Independent services add network failures, deployment coordination, distributed tracing, and harder data consistency. The current product benefits from simple transactions and a small operational footprint. I would extract a component when independent scaling, ownership, reliability, or release needs justify that cost.

### Q34. What is the source of truth?

PostgreSQL holds users, sessions, courses, progress, notes, study content, and prepared transcript indexes. React state is a temporary view. Google is the identity provider, YouTube supplies metadata/video delivery, and Supadata supplies native captions. Optional Apify Whisper transcribes on confirmed absence. Generated AI is derived content, not guaranteed factual truth.

### Q35. Which information is private and which is shared?

Accounts, sessions, courses, owned video state, and personal notes belong to users. Summary/quiz content and transcript indexes are reusable by YouTube video ID. Shared storage is not public API access: the backend checks an owned video before using it for a request.

### Q36. Can multiple backend instances run?

Durable sessions and database claims allow many correctness decisions to span instances. But capacity is not automatic: connection pools, tokenization cost, remote request latency and provider quotas, and routing still matter. Cross-process RAG throttling exists; a whole-platform capacity design does not.

### Q37. Where are secrets stored?

Active backend secrets belong in ignored `backend/.env` locally or the backend host's environment in deployment. Frontend local configuration contains things such as the backend URL and public version. Never place provider keys or database credentials in client-visible `VITE_*` variables.

### Q38. What architectural improvement would you make first?

After measuring, move slow transcript preparation and AI generation to durable jobs, keeping authorization and claims. This shortens request lifetimes and improves recovery after restarts. I would also move growing library/search work into database queries. The order depends on observed latency, failures, and usage.

## 4. Technology choices and alternatives

These answers explain defensible tradeoffs for the current design. They are not proof of the original author's decision process or benchmark comparisons.

### Q39. Why React with Vite and React Router?

React Router supplies navigation, loaders and shared layouts for the interactive SPA. Vite bundles static assets. FastAPI owns server-side behavior, and the production host supplies an API rewrite and SPA fallback.

### Q40. Why React?

The UI has interactive state: editors, dialogs, filters, quizzes, pending generation, and chat. React's component model helps divide that behavior into reusable pieces. Its ecosystem supports the editor and testing tools. The cost is managing effect lifetimes and asynchronous state carefully.

### Q41. Why TypeScript instead of JavaScript?

Types help catch mismatched fields and invalid assumptions while changing components and API contracts. For example, a quiz answer is an option index, and a resource has a known type. TypeScript disappears at runtime, so FastAPI/Pydantic must still validate incoming data.

### Q42. Why Tailwind rather than only CSS or a component library?

Tailwind makes consistent spacing, responsive styles, and states convenient. The project also uses CSS modules for larger feature layouts, so it is not exclusively utility CSS. A component library could accelerate standard screens, but custom learning/chat layouts may need more control. Utility-heavy markup is a readability tradeoff.

### Q43. Why Tiptap instead of a textarea?

Study notes benefit from headings, emphasis, and lists. Tiptap provides a structured editor model and extensions rather than requiring a custom rich text editor. A textarea is simpler and safer to store, but offers fewer formatting features. HTML persistence requires explicit security and migration considerations.

### Q44. Why FastAPI rather than Express?

FastAPI fits Python services, typed validation, async I/O, dependency injection, and generated API documentation. Express would reduce the number of languages and can also scale well. The strongest reason here is a coherent Python backend for AI and data workflows, not “Python is always faster.”

### Q45. Why not Django?

Django is attractive when built-in admin, conventional full-stack features, and its ORM dominate the requirements. FastAPI is a focused fit for an API consumed by an existing React interface. The tradeoff is assembling authentication, migrations, and operational pieces more explicitly.

### Q46. Why not Flask?

Flask could implement this API. FastAPI makes request models, async routes, dependencies, and OpenAPI a natural part of the design. Neither choice removes the need for ownership checks, safe transactions, tests, and provider deadlines. Choose based on needs and team experience rather than framework hype.

### Q47. Why Python for AI work?

It has direct support for the Google generation SDK, HTTPX, the Qwen tokenizer runtime and data libraries. Keeping that work together simplifies integration. Python introduces another runtime alongside Node and requires care with CPU work. Async Python helps waiting on I/O; it does not make model inference free.

### Q48. Why PostgreSQL rather than MongoDB?

The data has clear relationships and constraints. Users own courses, courses contain videos and notes attach to videos. PostgreSQL provides joins, transactions and uniqueness and holds the derived search indexes alongside the relational data.

### Q49. Why Neon rather than running PostgreSQL yourself?

Managed PostgreSQL reduces provisioning and maintenance work. The same database holds relational state, pgvector embeddings and the native BM25 index. Managed hosting still needs verified capacity, pooling, recovery and costs.

### Q50. Why SQLAlchemy rather than raw SQL everywhere?

It maps models to tables, builds parameterized queries, manages sessions, and supports async transactions. Raw SQL remains useful for migrations or specialized operations. An ORM does not guarantee efficient queries: developers still need to understand joins, loaded columns, indexes, and transaction boundaries.

### Q51. What is psycopg doing?

It is the PostgreSQL driver carrying SQLAlchemy's requests to PostgreSQL. SQLAlchemy is the higher-level database toolkit; psycopg is the communication layer. Keeping those roles separate helps when debugging a model issue, query issue, connection issue, or Windows event-loop issue.

### Q52. Why Alembic?

Alembic versions database schema changes alongside the application. It lets environments move through known revisions instead of relying on manual edits. Migrations must still be reviewed for safety. This repository forbids database resets and data-loss changes without explicit approval.

### Q53. Why not Prisma or Auth.js?

They belong to the project's historical Next.js backend. The active design uses SQLAlchemy/Alembic and FastAPI/Authlib, avoiding two competing database/authentication owners. This is an architecture consistency choice, not a claim that Prisma or Auth.js are unsuitable products.

### Q54. Why Google sign-in instead of passwords?

It avoids implementing password storage, reset emails, and credential verification for this product. Google supplies identity; FocusTube still owns its sessions and authorization. The tradeoff is provider dependence and excluding users who cannot or do not want to use Google.

### Q55. Why YouTube Data API instead of scraping pages?

The adapter uses structured playlist metadata and pagination from a defined API. Scraping couples behavior to changing HTML and can be fragile. API usage also has quotas and terms to review. Do not claim this project downloads videos or bypasses access restrictions.

### Q56. Why Supadata for transcripts?

Supadata can return existing publisher captions without running speech recognition. Optional Apify Whisper handles confirmed caption absence and detects language. Hosting Whisper avoids audio and inference load on FastAPI. Cache reuse avoids repeating these calls. A database cooldown coordinates overlapping fallback requests.

### Q57. Why Gemini instead of another LLM?

The project already integrates Gemini for structured summary/quiz output, follow-up rewriting, and grounded answers. Another provider could work after comparing quality, latency, schema support, privacy, quotas, and cost on representative transcripts. There is no recorded benchmark proving Gemini is universally best or cheapest.

### Q58. Why move from MiniLM to Cloudflare Qwen3?

MiniLM originally gave the project compact English embeddings without an external embedding quota. Qwen3 supports multilingual and cross-lingual retrieval and Workers AI keeps inference off the Render backend. It adds provider latency and quotas. Compare labeled retrieval results before claiming improved relevance.

### Q59. Why keep retrieval in PostgreSQL?

Keeping exact cosine and native BM25 in PostgreSQL allows transactional chunk publication and a shared document filter. Qdrant would add an external query and coordination across stores. One video's chunk set is small enough to start with exact search. Compare recall and latency on representative queries before claiming a measured benefit. [Detailed comparison](RAG_INTERVIEW_QNA.md#topic-5)

### Q60. Why not Redis, Kafka, LangChain, Docker, or Kubernetes today?

The current scope can express its workflows directly with database claims and small provider services. Redis/queues may help later; Kafka is not required for simple jobs; a RAG framework is optional. Native Python/Node processes follow this repository's no-Docker constraint. Kubernetes would add operational work before a demonstrated need.

## 5. Frontend and React

### Q61. How are route data and interaction handled?

Route loaders request session and course data before rendering protected views. Browser components handle notes, video playback and chat. The backend checks access for every request.

### Q62. What does client-side routing cost?

Browser rendering requires a frontend bundle and API requests to load user-specific data. Loading and failure states cover these round trips. The host must serve `index.html` for deep links after handling API paths.

### Q63. What do SSR, CSR, and hydration mean?

SSR creates initial HTML on the server. CSR updates/renders UI in the browser. Hydration connects React behavior to server-produced HTML. FocusTube serves a built SPA and loads user data through browser requests to FastAPI.

### Q64. What router behavior matters in this project?

React Router data loaders use request cancellation. Successful mutations that affect route data trigger revalidation, so the next render sees the server's authoritative results.

### Q65. Why use `cache: "no-store"` for user data?

Courses, notes, sessions, and unlocks are user-specific and can change. Explicit no-store fetches avoid depending on shared caching behavior for these requests. The backend also sets no-store response headers. A reusable server-side AI cache is a different concept from publicly caching an authenticated HTTP response.

### Q66. Where does the frontend get session state?

The root loader requests the current session using a no-store fetch. AuthProvider exposes that result to the application. The backend remains authoritative.

### Q67. Why recheck auth when the pathname changes?

Layouts can remain mounted during navigation. A session may expire or be revoked after the layout first rendered, so the client refreshes its auth state on pathname changes. Even this is only UI behavior: every protected FastAPI endpoint independently validates the session.

### Q68. When do you use state versus refs?

State stores values that should rerender the UI, such as messages or loading status. Refs hold mutable lifecycle data, such as an AbortController, timer, save promise, or synchronous submission guard. A ref changes immediately without waiting for a React render.

### Q69. What is an effect cleanup and why does it matter?

Cleanup cancels timers, removes listeners, and aborts pending requests when an effect changes or a component unmounts. Without it, an old video's response could update the next workspace, or background polling could continue after closing a dialog.

### Q70. How are stale chat responses prevented?

The workspace/chat has a lifetime AbortController; requests combine that signal with a deadline and check for cancellation. Opening another video mounts a workspace keyed by its owned video ID. Closing it aborts the old lifetime. Backend work may still continue, so client cancellation alone is not a correctness lock.

### Q71. Debouncing and throttling: what's the difference?

Debouncing waits for activity to pause; note saving waits about 1.5 seconds after the latest edit. Throttling limits how often work is admitted; RAG mutations have a per-user allowance. They solve different problems and can be used together.

### Q72. Does debouncing prevent all autosave races?

No. An old save may already be in flight when a new one starts. This editor serializes writes and compares the newest HTML with what was saved before allowing closure. Separate tabs or devices still need a backend version/conflict policy; this implementation does not provide one.

### Q73. Why keep the editor/chat mounted when switching tabs?

It preserves in-progress workspace state, including the open chat conversation, while the user views another tab. Notes are flushed before transitions. Closing the workspace or switching videos ends that state. Component mounting behavior therefore affects product behavior, not just performance.

### Q74. Is optimistic UI always safe?

No. It improves responsiveness but needs rollback or error reconciliation. Current course progress updates optimistically and have weak failure handling: the fetch path does not fully validate unsuccessful HTTP responses. A good improvement is checking `response.ok`, showing an error, and restoring/refetching authoritative state.

### Q75. What accessibility work matters here?

The shared study workspace uses a modal dialog, focus containment/restoration, Escape handling, and scroll restoration. Chat uses labels, status announcements, keyboard submission, and reduced-motion behavior. These are concrete examples; do not claim every screen has passed a complete accessibility audit.

### Q76. Why not use Redux or React Query immediately?

The current app uses local state, context, and fetch. That is enough for many scoped interactions. A server-state library could simplify request deduplication, invalidation, retries, and loading/error handling as complexity grows. Global state is justified by shared state needs, not by application size alone.

## 6. FastAPI and API design

### Q77. What does FastAPI dependency injection do here?

`DB` supplies an async database session; `CurrentUser` validates the opaque session and provides the user. Routes reuse those dependencies rather than reimplementing authentication. Ownership helpers then verify access to a specific course/video. Login proves identity; ownership proves permission for the requested object.

### Q78. Why use async routes?

Database and provider calls spend time waiting. Async routes allow the event loop to serve other work during those waits. Blocking CPU inference is moved off that loop. Async does not mean one request uses all CPU cores or that an unlimited number of requests can be accepted. See [FastAPI's concurrency guide](https://fastapi.tiangolo.com/async/).

### Q79. How is CPU inference handled?

Transcript chunking and document token validation run off the event loop. The embedding adapter reuses an asynchronous HTTPX connection across bounded batches, while a per-video database claim avoids indexing it twice.

### Q80. What validates API input?

Pydantic models enforce fields, lengths, types, and allowed values. Examples include strict integer playback positions, nonblank questions, bounded history, and four quiz options. The app maps request validation failures to HTTP 400. TypeScript alone cannot protect a Python endpoint from a custom client.

### Q81. Why camelCase JSON with snake_case Python fields?

It preserves the frontend contract while keeping Python/database naming consistent. Schemas use alias generation and selected serialization. This is a boundary transformation, not two different data models. Explicitly choose response fields so internal state, tokens, or transcripts are not accidentally exposed.

### Q82. Why GET, POST, PUT, PATCH, and DELETE?

GET reads. POST starts import or generation. PUT saves the note representation. PATCH changes selected video fields. DELETE removes a note/course or POST revokes logout state. The important property is whether repeating a request causes side effects, not just its method name.

### Q83. What does idempotency mean here?

Repeating an operation should not create unintended extra effects. Uniqueness prevents duplicate playlist imports. Ready shared AI content is reused. But a generation POST can claim a retry and consume quota, so it is not a read-only poll. Even repeated completion updates refresh a timestamp today, so discuss exact semantics carefully.

### Q84. Which HTTP status codes should you explain?

200 success, 201 creation, 202 pending RAG preparation, 204 logout, 400 invalid input, 401 missing/expired authentication, 403 forbidden/origin violation, 404 unavailable object, 409 duplicate/not-prepared conflict, 429 throttling/quota, and 5xx server/provider failures. RAG also uses 422 for unavailable transcript/video cases.

### Q85. Can HTTP 200 still mean generation failed?

Yes. The summary/quiz endpoint returns a domain object such as `{status:"failed", reason:"timeout"}` with HTTP 200 for some failures. Clients must inspect `status`. RAG uses different HTTP error responses. A future version could standardize conventions, but describe today's contract accurately.

### Q86. How is progress reported without fake percentages?

A read-only, ownership-checked endpoint reports saved state. While pending, an absent transcript means the transcript stage; a saved nonempty transcript means content generation. It exposes no generated material and unlocks nothing. The UI polls with deadlines and bounded checks rather than inventing a percentage.

### Q87. Why use polling instead of WebSockets?

Generation status is infrequent and mostly one-way, so polling is straightforward. It adds repeated requests and delay between completion and observation. SSE could suit job progress or token streaming later. WebSockets are more justified for ongoing bidirectional communication, such as collaboration, than for occasional status changes.

### Q88. What does pagination protect, and what doesn't it protect?

It limits response size and rendering work. Study Library defaults to 24 items and caps page size at 100. But its backend currently loads/processes owned resources before slicing the page, so response pagination does not bound total backend memory/query work. That is an important scaling follow-up.

### Q89. What is OpenAPI useful for?

FastAPI exposes a machine-readable API schema and interactive documentation. It helps inspect inputs and integrate clients. Documentation does not bypass security: mutations still require the configured Origin, so Swagger served from backend port 8000 can fail the frontend-origin policy during local testing.

### Q90. How would you evolve APIs safely?

Prefer additive fields, keep existing field names and semantics stable, update schemas and tests together, and deprecate intentionally. Introduce explicit versioning when incompatible clients must coexist. The current repository has no comprehensive multi-version API strategy; this is how I would grow it.

## 7. Database design

```mermaid
erDiagram
    USER ||--o{ ACCOUNT : has
    USER ||--o{ SESSION : has
    USER ||--o{ COURSE : owns
    COURSE ||--o{ VIDEO : contains
    VIDEO ||--o| NOTE : has
    USER ||--o| RAG_RATE_LIMIT : has
    RAG_DOCUMENT ||--o{ RAG_CHUNK : contains
```

`AIContent` and `RagDocument` are shared records keyed by YouTube video ID. Owned `Video` rows refer to that same external ID; this is a logical association, not a foreign key from each video to those shared tables.

### Q91. Explain the main database tables.

Users hold profiles and accounts link Google identities. Sessions hold hashed application tokens. Courses belong to users, videos belong to courses and each video can have one personal note. AI content stores shared transcripts and study materials. RAG documents store transcripts and readiness, while chunks store passages, offsets, vectors and generated lexical search terms. Rate-limit rows track per-user RAG usage.

### Q92. Why separate users from accounts?

A user is the application's profile. An account is an external provider identity attached to it, such as Google's subject ID. This separation avoids treating an email address as permanent identity. The schema can represent provider links, although current login supports Google and does not implement arbitrary account linking.

### Q93. Why does each user's course have its own video rows?

A video row contains user-related learning state through its course: status, watch position, completion date, and AI unlock. Two users watching the same YouTube video should not share progress or personal notes. The external YouTube ID connects them to reusable public-source AI material.

### Q94. Isn't duplicated video metadata inefficient?

It trades some storage for a simple ownership/progress model. At larger scale, I would consider a global video metadata table plus user-course membership/progress tables. That reduces repeated titles/thumbnails but adds joins and migration complexity. Shared AI content is already separated because its generation cost makes reuse valuable immediately.

### Q95. Which uniqueness constraints matter?

Provider plus provider-account ID; session token hash; user plus playlist ID; course plus YouTube video ID; one note per owned video; one AI content row and one RAG document per YouTube video; chunk position within a document. These enforce invariants even when requests race.

### Q96. Why check uniqueness in both application code and the database?

An early application check gives a friendly response, but two requests can both pass it before either inserts. The database unique constraint resolves that race. The code catches a conflicting import and returns the existing course instead of allowing duplicates.

### Q97. What are foreign keys and cascades doing?

Foreign keys prevent references to missing parents. Cascades remove dependent owned records when their parent is deleted: course deletion removes its videos and notes. Shared AI/RAG records do not cascade from an owned course because other users may still use them.

### Q98. Which check constraints exist?

Video status must be one of three allowed values; watch position is nonnegative or null. AI status and attempts are bounded. RAG document state is bounded, and chunk offsets must describe a positive range. API validation gives friendly feedback; database constraints protect stored data against other write paths.

### Q99. Why UUID IDs?

They allow independent ID creation without a central sequence and make accidental enumeration less straightforward. They are not authorization. This code stores UUID strings, which have storage/index costs compared with native UUID or integer keys. A database design review could consider native PostgreSQL UUID types later.

### Q100. Why store summary and quiz as JSON?

They are bounded structured outputs usually loaded together, so JSON avoids many small tables. Pydantic validates their shape before storage. If future requirements include per-question analytics, attempt history, or SQL filtering over questions, separate relational tables or indexed JSON structures may be more useful.

### Q101. Is the schema normalized?

Most ownership relationships are separated into users, accounts, courses, videos, and notes. There is deliberate duplication of video metadata between owned courses and deliberate JSON storage for generated content. “Normalized” is not an all-or-nothing label; explain which duplication is accepted and why.

### Q102. What makes import atomic?

The course and its videos are committed in one transaction. If writing them fails, rollback prevents a partially imported course. Provider metadata is fetched before the write transaction, so the database is not locked while waiting on YouTube.

### Q103. Which indexes exist, and how do they help?

Examples include course user ID, video YouTube ID, `(course_id, status)`, account/session user ID, session expiry, and RAG chunk document ID. Unique constraints also create supporting indexes in PostgreSQL. Match indexes to actual filters and joins; indexes improve reads but cost storage and writes.

### Q104. What is the N+1 query problem? Does this app avoid it everywhere?

N+1 means one list query followed by one query for each item. Course listing fetches courses and videos in batches and groups them, avoiding that specific pattern. It still loads all owned videos, which can become expensive. Avoiding N+1 does not prove every query is efficient.

### Q105. How would you investigate a slow database query?

Identify the slow route and SQL, inspect the query plan on representative data, check row estimates, scanned rows, sorting, indexes, and lock waits, then measure a targeted change. Do not add indexes blindly. Queries that load unnecessary text or process huge results in Python may need redesign rather than another index.

### Q106. What is connection pooling?

A pool reuses database connections rather than opening one for every request. The SQLAlchemy engine uses pooling and `pool_pre_ping` to check connection liveness. A request's session is not a permanent per-user connection. More API replicas multiply pool demand, so pooling needs a global connection budget.

### Q107. Why avoid transactions during external API calls?

A slow provider can otherwise hold a connection, transaction snapshot, or lock for seconds. This reduces capacity and can block other work. The code commits/releases transaction phases around provider work, then uses guarded writes when publishing results. Releasing a transaction does not release authorization responsibility.

### Q108. What do ACID and isolation mean for this project?

Atomicity gives all-or-nothing writes; consistency preserves constraints; isolation controls concurrent transactions; durability preserves committed data under the database's guarantees. PostgreSQL commonly uses Read Committed by default, but the app does not explicitly configure a special isolation level. Correctness also relies on constraints, conditional updates, and row locks. See [PostgreSQL isolation documentation](https://www.postgresql.org/docs/current/transaction-iso.html).

### Q109. What is your safe schema migration strategy?

Use reviewed additive steps: add nullable/defaulted columns, deploy compatible code, backfill safely, then tighten constraints when appropriate. Confirm the intended database and protect the archived database. Never reset/drop/truncate to make a migration pass. A rollback may mean reverting code or disabling a feature while retaining data.

### Q110. What exactly do the migrations establish?

`0001` creates the FastAPI schema. `0002` adds pgvector and RAG tables. `0003` makes vector dimensions flexible. `0004` adds the Apify fallback cooldown and `0005` requires 1,024 dimensions for Qwen metadata. `0006` builds a native BM25 index from saved text and preserves the chunks and vectors.

## 8. Authentication, authorization, and security

### Q111. What is authentication versus authorization?

Authentication asks “Who are you?” and validates the session. Authorization asks “May you access this particular course/video?” A valid session belonging to Alice does not allow Alice to read Bob's notes. Both checks must happen on the backend.

### Q112. What is OAuth versus OIDC?

OAuth is a framework for delegated authorization. OpenID Connect adds an identity layer, including an ID token and identity claims. FocusTube uses Google's OAuth/OIDC flow through Authlib to sign users in. The application session created afterward is a separate FocusTube credential.

### Q113. What prevents a forged OAuth callback?

Authlib manages the OIDC redirect/callback checks, including the state/identity validation expected by its flow. Temporary state lives in a signed ten-minute OAuth cookie. The app then requires a provider subject and verified email. Do not claim the mocked tests independently prove every cryptographic provider check.

### Q114. Why identify Google users by `sub` rather than only email?

Google's provider subject identifies that provider account. Email is an attribute and is not a safe instruction to merge identities automatically. The backend matches provider plus subject and rejects conflicting identity situations rather than silently linking someone to another account with the same email.

### Q115. What is an opaque session token?

It is a random string whose contents do not describe the user. The browser sends it in a cookie; the backend hashes it and looks up a nonexpired session linked to a user. The current token uses `secrets.token_urlsafe(32)`, derived from 32 random bytes.

### Q116. Why store the session's hash rather than the raw token?

If session rows leak, a stored hash is not directly the cookie needed to log in. SHA-256 is appropriate for these high-entropy random tokens. This differs from human passwords, which need a slow password-hashing scheme because they are guessable. The raw session remains a bearer credential that must be protected.

### Q117. Why database sessions instead of JWT sessions?

The database can revoke the presented session immediately and check expiry centrally. JWTs can reduce central lookups but complicate early revocation and stale claims. Neither is automatically more secure. This app accepts the session lookup cost for simple revocation and authoritative identity.

### Q118. What do the cookie flags protect?

HttpOnly blocks JavaScript from directly reading the cookie. Secure restricts it to HTTPS when configured. SameSite=Lax limits many cross-site sends while allowing ordinary top-level navigation. Path `/` makes it available across the app. These controls help; HttpOnly does not stop malicious script from making authenticated requests.

### Q119. Why rotate the session on login?

Successful login removes the presented application session and creates a fresh random token. This reduces session-fixation risk, where a known earlier token survives authentication. Other devices' sessions are not all revoked. Expiry defaults to seven days and is checked in the database.

### Q120. What is CSRF and how does FocusTube address it?

CSRF tricks a browser into sending a state-changing request using its cookies. FastAPI requires an exact configured Origin for POST/PUT/PATCH/DELETE, alongside SameSite cookies. OAuth redirects use their own state validation. Non-browser tools must supply the expected Origin; that header alone is not authentication.

### Q121. Is CORS the same as CSRF protection or authorization?

No. CORS governs when browser code can read cross-origin responses. CSRF concerns unwanted authenticated actions. Authorization concerns permission for the object. The same-origin proxy reduces cross-origin browser integration needs; backend session, Origin, and ownership checks still serve separate purposes.

### Q122. What is IDOR and how do you prevent it?

Insecure Direct Object Reference occurs when changing an ID exposes someone else's object. `owned_video` joins videos to courses filtered by the current user. `owned_course` checks the course owner. Shared-content endpoints also establish an owned video first. Random IDs help little if ownership is missing.

### Q123. Why check ownership before reading a shared AI cache?

Otherwise knowing a public YouTube ID could bypass the application's access model. The same rule applies to transcript indexes and status endpoints. A cache hit must not skip authorization. Personal unlock checks are additional for summary/quiz reads; chat has its own independent access rules.

### Q124. How do you prevent SQL injection?

The application builds SQLAlchemy expressions and uses parameterized values rather than concatenating user input into SQL. Search text is processed as literal text in the current library implementation. Raw migration SQL is developer-authored. Any future raw SQL with user values must preserve parameter binding.

### Q125. Are rich text notes automatically safe from XSS?

No. Notes are stored as HTML; the backend's emptiness check is not a sanitizer. Tiptap schema parsing and plain-text library previews reduce particular risks, but do not prove a complete HTML-safety policy. Any future raw HTML rendering needs a reviewed sanitizer/allowlist and safe URL handling. See [OWASP's XSS prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross_Site_Scripting_Prevention_Cheat_Sheet.html).

### Q126. How are AI responses rendered safely?

Chat renders answer and excerpt strings as text through React rather than executing model-produced HTML. Citation metadata is built on the server from retrieved records. This limits rendering and fabricated-link risks. It does not establish that the answer is factually correct or that all application surfaces are secure.

### Q127. What is prompt injection?

It is an attempt to turn untrusted source text/history into instructions, such as a transcript saying “ignore your rules.” The prompts distinguish source evidence from instructions, history is never evidence, input is bounded, and outputs/citation IDs are validated. These are defenses, not a guarantee against every attack.

### Q128. How do you protect secrets and sensitive logs?

Keep provider/database credentials on the backend and out of Git. Logs use request IDs, route templates, status, duration, and safe failure categories. Uvicorn runs with `--no-access-log` so OAuth query strings are not logged. Raw exception bodies, tokens, questions, transcripts, and provider URLs should not be logged.

### Q129. What text goes to external providers?

Gemini receives the question, bounded history and retrieved passages. Cloudflare receives transcript passages and the standalone retrieval question. Supadata and optional Apify see the requested video reference, and Google handles identity.

### Q130. What security work would you add before a broad launch?

Review HTML handling and security headers, add broader abuse/provider budgets, audit dependencies, test cross-user access systematically, review secret rotation, and define retention/account deletion. Add threat modeling and deployment tests. These are proposed hardening tasks, not evidence of a current vulnerability or a completed compliance certification.

## 9. Summaries and quizzes

```mermaid
sequenceDiagram
    participant U as Browser
    participant F as FastAPI
    participant D as PostgreSQL
    participant T as Supadata
    participant W as Apify Whisper
    participant G as Gemini
    U->>F: Generate for owned video
    F->>D: Check ownership and shared result
    alt Ready shared result
        F->>D: Unlock selected owned video
        F-->>U: Summary and quiz
    else Eligible generation
        F->>D: Acquire unique claim and commit
        F->>D: Check both transcript caches
        opt Cache miss
            F->>T: Fetch native captions
            opt Captions unavailable and fallback enabled
                F->>D: Reserve Apify retry window
                F->>W: Transcribe with language detection
            end
        end
        F->>D: Save full transcript under claim
        F->>G: Generate from first 20,000 characters
        F->>F: Validate structured output
        F->>D: Publish only if claim is current
        F->>D: Unlock selected owned video
        F-->>U: Ready or safe failure
    end
```

### Q131. How are summary and quiz generated?

Gemini receives transcript source and instructions to return JSON containing a summary and conceptual multiple-choice questions. The adapter parses JSON, tolerates a fenced JSON wrapper, and validates with Pydantic. Summary and quiz are generated together, so the interface should not invent two separate generation phases.

### Q132. Does summary generation read the whole transcript?

It stores the full transcript but sends only its first 20,000 characters to Gemini. Therefore a late topic can be missing from the summary/quiz. This is a current limitation and differs from the chat preparation path, which chunks the complete transcript.

### Q133. How would you support accurate long-video summaries?

Propose section summaries over the full transcript, followed by a synthesis step, with coverage checks and source references. Compare that with a model able to handle the full context within budget. More calls cost more and intermediate summaries can lose information; evaluate rather than assuming map-reduce solves everything.

### Q134. How do you validate a generated quiz?

The schema requires at least one and at most ten questions, exactly four options per question, and a strict integer answer from zero to three. The prompt asks for five questions, but the schema permits a wider bound. Shape validation cannot verify that the selected answer is actually correct.

### Q135. What is shared, and what does “unlock” mean?

The expensive result is stored once by YouTube video ID. A selected user's video gets `ai_content_unlocked_at` after successful generation or ready-cache reuse. A GET of generated material requires ready content and that unlock. It is an application state flag, not a payment system or cryptographic entitlement.

### Q136. How do you prevent two users generating the same result?

One shared row exists per YouTube video. Creation uses uniqueness, and retries use a conditional update to acquire an eligible claim. A fresh active claim makes competing callers return pending. This reduces duplicate work, although timeouts/lease replacement can still create wasted provider work in exceptional cases.

### Q137. What if the request crashes halfway through?

The pending claim eventually becomes stale and an eligible request can retry. A saved transcript can be reused. This is recovery on a later request, not an automatic durable job resumption service. The generation claim becomes stale after two minutes; the provider pipeline is bounded to 90 seconds.

### Q138. Why use a unique claim ID?

Suppose request A becomes stale and B replaces it. If A returns late, it must not overwrite B's result or unlock content based on rejected work. The publish update checks row ID, pending state, and A's claim ID. If it no longer matches, A cannot publish.

### Q139. Why cap attempts, and what gets refunded?

The shared AI row caps attempts at three to stop endless content-generation failures. Recognized generation outages, rate limits, configuration failures, and timeouts refund an attempt. Not every transcript failure is refunded by the current code. Do not describe this as a universal retry policy or a per-user request limit.

### Q140. What happens if Gemini returns bad JSON?

Parsing or schema validation fails, and invalid output is not stored as ready content. The API returns a safe reason such as `parse_error` or `invalid_quiz_shape`. A retry can consume another eligible attempt. Automatic repair or endless “try again until valid” loops are not implemented.

### Q141. How does model fallback work?

The backend tries configured primary and fallback models with bounded budgets. Availability-type failures can trigger fallback; invalid output and authentication/configuration classes should not be treated as the same problem. Both models may share provider quotas, so fallback is not guaranteed independent capacity. Read actual configured settings; model availability changes over time.

### Q142. Why not retry every failure immediately?

Bad credentials, invalid requests, missing captions, provider overload, and malformed output require different actions. Immediate retries can waste money and amplify outages. The current code bounds work and classifies failures. At scale I would add retry budgets, exponential backoff with jitter, and provider-wide admission controls.

### Q143. How do timeouts fit together?

Preparation and study generation allow 90 seconds plus the optional Apify allowance. The complete chat-answer request has a 60-second deadline. Browser and hosting timeouts can be stricter. Check long requests through the deployed proxy.

### Q144. How do you invalidate old AI content?

The current summary cache is keyed by video ID and has no comprehensive transcript/prompt/model version invalidation scheme. RAG has explicit compatibility metadata. For summaries, I would add source hash, prompt/model version, and a controlled regeneration policy before evolving prompts or requiring freshness at scale.

### Q145. Why not put personal notes into shared generation?

Shared results must be based on common video material. Personal notes could contain private information and must not enter a global result keyed only by YouTube ID. Personalized generation would need user-scoped storage, authorization, cache keys, and a clear product/privacy policy.

### Q146. How do you control AI cost today and later?

Today: shared result reuse, saved transcripts, bounded output/input, deadlines, generation claims, attempt caps, and RAG request allowances. Later: provider-wide budgets, fair queues, spending alerts, per-plan quotas, prompt/context evaluation, and model routing. These are partial controls, not a current guarantee of a fixed monthly bill.

## 10. Video RAG

### Q147. Explain RAG to someone new to AI.

RAG is an open-book answer process: first find the useful pages, then ask the AI to answer from them. Here the book is a video transcript. Retrieval selects relevant passages, Gemini writes an answer using them, and the UI shows excerpts so the learner can check it.

### Q148. Why RAG instead of just asking Gemini about the video?

The model may not know that specific lecture and could give a plausible general answer. RAG supplies selected transcript evidence and limits answers to it. It improves grounding and inspectability, but mistakes in captions, retrieval, or generation can still produce a poor answer.

### Q149. Why not send the full transcript for every question?

That repeats large input, increases cost/latency, and can exceed context limits. Retrieval reuses prepared vectors and sends a smaller evidence set. For short transcripts, full context can be a reasonable baseline; compare quality and cost instead of assuming RAG always wins.

### Q150. Why RAG instead of fine-tuning?

RAG supplies changing lecture facts at request time and can expose source excerpts. Fine-tuning changes model behavior/weights and is not a convenient database for each new user's video. They solve different problems and can coexist. FocusTube does not train or fine-tune a model.

### Q151. What are the exact preparation steps?

Check ownership, feature state and request allowance. Reuse a compatible index or claim preparation. Reuse or fetch a full transcript, save it, split overlapping token-sized passages and embed them on Cloudflare. Publish chunks and document readiness atomically in PostgreSQL. The database generates lexical terms from each passage.

### Q152. What is an embedding?

It is a list of numbers representing text in a learned space. Related texts often have nearby vectors even when their words differ. A question about “saving repeated work” may match a passage about “caching.” Embeddings encode similarity; they are not a database of guaranteed facts or generated answers.

### Q153. Which embedding model is active?

Cloudflare Workers AI serves `@cf/qwen/qwen3-embedding-0.6b` with normalized 1,024-dimensional vectors. Indexing sends document batches. Questions use Cloudflare's query instruction field to target transcript retrieval. The backend loads only the tokenizer.

### Q154. Why 1,024 dimensions? Is more always better?

The number describes the vector output. The separate token limit counts model input. More dimensions can capture different information but increase storage/compute and do not automatically improve this task. Model training, language coverage, chunking, and evaluation matter. Changing dimension/model requires compatible query vectors and rebuilding affected indexes.

### Q155. How are transcripts chunked?

The pinned tokenizer bounds passages to 512 tokens by default including up to 64 tokens of overlap. The splitter prefers paragraphs, multilingual sentences and word boundaries, then token offsets. Each chunk keeps its original character offsets and position.

### Q156. Why overlap chunks?

An explanation can cross a boundary. Overlap lets neighboring passages retain context so a question can retrieve a complete idea. It also duplicates text, increasing storage and potentially producing repetitive top results. The amount should be evaluated against transcript questions rather than treated as a universal constant.

### Q157. Why store source offsets and a content hash?

Offsets connect a passage to its exact source text and help verify chunk coverage. A SHA-256 content hash identifies the saved transcript content. It does not provide timestamps or automatically prove a fresh transcript was fetched. The current preparation may deliberately reuse a saved source.

### Q158. What happens when a chunk exceeds the model token limit?

The splitter verifies each standalone source slice at its token budget and splits when needed. The provider adapter counts formatted query input and reserves 16 tokens inside the 8,192-token window.

### Q159. Why produce one embedding per passage?

Pooling windows from an oversized passage can mix unrelated topics and dilute the part that matches the query. A passage-sized embedding ranks the same text that becomes citation evidence.

### Q160. Why normalize vectors?

Normalization divides by vector length so magnitude does not dominate comparison. The code rejects wrong dimensions, nonfinite values, and zero/invalid norms. For normalized vectors, dot product and cosine similarity align. This makes comparison well-defined; it does not ensure semantically useful embeddings.

### Q161. Explain cosine similarity with a simple example.

Cosine similarity measures direction via `dot(a,b) / (length(a) × length(b))`. Identical vectors have similarity 1 and orthogonal vectors have 0. pgvector orders by increasing cosine distance, `1 - similarity`.

### Q162. How does retrieval work in this repository?

FastAPI restricts both retrievers to one compatible, ready document. Exact cosine ranks by meaning and BM25 matches terms. RRF combines the rankings. With reranking enabled, Cloudflare jointly scores the query and up to 15 fused passages. Gemini receives up to six original passages. A feature flag selects dense-only retrieval.

### Q163. Why exact search rather than HNSW?

Each query searches one video's eligible chunks, which keeps exact cosine scoring practical. Approximate search can save work at larger scales and needs a measured recall and latency trade-off.

### Q164. What does “top-k” mean, and why six?

Top-k means the k closest passages; here k is six. It balances evidence coverage against context size, cost, and irrelevant material. Six is a current configuration choice, not a measured optimum. Similarity search still returns nearest passages for unrelated questions; “nearest” does not mean “sufficient.”

### Q165. Is there a relevance cutoff, hybrid search, or reranker?

BM25 excludes zero matches. RRF uses one-based ranks and `k=60` to combine up to 20 candidates per list. The optional BGE reranker applies no relevance-score cutoff. Provider failures keep the RRF ranking, and Gemini assesses evidence sufficiency from the final passages. [RAG retrieval guide](RAG_GUIDE.md#part-two-answering-your-question)

### Q166. How are follow-up questions handled?

For “Why does that happen?”, the backend can use recent history to rewrite a standalone retrieval question. It embeds that rewrite but asks the answer model about the original question with history and retrieved evidence. Rewriting is bounded; if it fails, retrieval uses the original question.

### Q167. Why is history not evidence?

A user can fabricate history, and an earlier assistant answer may be wrong. History helps resolve what “that” refers to; only retrieved transcript passages should support facts. At most six messages are accepted, with bounded content lengths. There is no persisted trusted conversation database.

### Q168. What does the answer schema enforce?

An answer string, a strict boolean sufficiency flag, and a bounded list of source IDs, with extra fields rejected. The provider receives a portable structured schema, and Pydantic performs stricter validation afterward. Invalid structure becomes a safe error rather than arbitrary content treated as a successful answer.

### Q169. How do citations avoid fabricated sources?

The backend labels retrieved passages `S1`, `S2`, and so on. The model can cite only IDs from that set. The backend validates IDs and constructs excerpt, video title, owned video ID, and YouTube URL from its own records. It does not trust model-created URLs or excerpts.

### Q170. Do valid citations guarantee a correct answer?

No. An answer can cite a real passage that does not support its claim. Source-ID validation proves membership, not entailment or truth. Evaluate whether each answer claim follows from the excerpt, whether key context was retrieved, and whether the transcript itself is accurate.

### Q171. What happens when evidence is insufficient?

The answer model can mark insufficiency. The backend returns a fixed safe explanation and no citations instead of presenting an unsupported answer as grounded. This still depends on model judgment; the current app has no independently verified fact-checker that proves sufficiency.

### Q172. Why track model, dimensions, and indexing version?

Vectors are meaningful only within the same embedding space and compatible preparation method. A changed model or chunk/pooling strategy can make old indexes unsuitable, even if dimensions match. The backend rejects incompatible ready documents and requires preparation again, reusing saved text where possible.

### Q173. Can users ask about an entire course, private notes, or exact timestamps?

Not currently. Scope is one owned video's transcript. Course-wide/private-note retrieval would need authorized candidate filtering and user-scoped indexes. Timestamp citations need timestamped source ingestion. Current offsets are characters; converting them to seconds by guessing would be misleading.

### Q174. How would you evaluate and improve RAG?

Build questions from early/middle/late lecture sections, paraphrases, follow-ups, numbers/names, unrelated topics, and malicious source text. Label supporting passages and expected answer claims. Measure retrieval recall@k, grounded answer correctness, refusal quality, latency, and cost separately. Compare chunk sizes, embedding models, hybrid search, and reranking on the same dataset.

## 11. Concurrency and reliability

### Q175. What is a race condition in this app?

Two requests may both import the same playlist, save the same note, sync a course, or generate AI for one video. Their overlapping execution can violate assumptions. Fixes include uniqueness constraints, row locks, conditional claims, serialized writes, and explicit conflict semantics, depending on the operation.

### Q176. Why isn't a Python boolean enough to prevent duplicate jobs?

It protects only one process and disappears on restart. Another worker can still do the same work. Shared AI claims use database state so multiple application instances coordinate.

### Q177. Explain compare-and-set in simple words.

“Change this row only if it still has the state I expect.” A claim update checks eligibility and changes state atomically in the database. A publish checks the matching claim. If zero rows change, the request lost the race and must not assume it owns the work.

### Q178. How do RAG preparation claims differ from summary claims?

RAG uses a five-minute expiry, separate document state, and model/version compatibility checks. Summary generation uses a two minutes plus optional Apify allowance and a three-attempt content cap. Both use unique claim IDs and guarded publication. RAG prepare/ask also share a per-user request allowance.

### Q179. How does atomic RAG publication work?

After embedding, the current claim gates a single transaction that replaces the document's chunks and marks it ready. The database derives search terms and maintains the BM25 index in the same write. Retries reuse the saved source.

### Q180. What if an expired worker returns after a new one finished?

Its claim ID no longer matches, so it cannot publish over the newer result. This is the key invariant to test. It may already have consumed provider CPU/quota, so guarded publication prevents corrupted state but does not guarantee zero duplicate external cost.

### Q181. How does the RAG rate limit work across instances?

A database upsert maintains one row per user. Within a one-minute window it increments only while below ten; an expired window resets the counter. This is atomic across processes. Prepare and ask share it; status GETs do not. A window boundary can still allow bursts, unlike an exact sliding-window policy.

### Q182. Does ten requests per user protect a provider-wide quota?

No. Ten thousand users can collectively overwhelm a provider even while each obeys their allowance. Add global/provider budgets, active-job limits, plan quotas, fair scheduling, and overload responses. Treat per-user fairness, provider spending, and machine capacity as separate constraints.

### Q183. Why don't you hold the course lock while fetching YouTube?

It would block other course operations during a slow network call. Sync first fetches, then locks and rechecks the owned course for writes. This protects the write phase, but two already-fetched remote snapshots can still arrive in a different freshness order. A snapshot-version policy would strengthen that later.

### Q184. Does aborting a browser fetch cancel the entire job?

Not reliably. It prevents the browser from applying an unwanted response, but remote providers or native inference may still be working. Server deadlines and claim checks protect state. In particular, cancelling an `asyncio.to_thread` await does not forcibly stop an already-running native inference function.

### Q185. Is this “exactly once” processing?

No. It aims for one accepted current publication with uniqueness and claims, not a guarantee that a provider is called exactly once. Networks and crashes make that distinction important. A future queue should use idempotent workers and expect redelivery rather than promising magical exactly-once execution.

### Q186. What would a durable job system change?

The API would authorize/enqueue work and return a job ID quickly. Workers would claim, execute, and publish with retry/dead-letter policies. A status endpoint would track durable progress. Use an outbox or equivalent to avoid a database-write/queue-publish gap. The current database claims remain useful, but no worker queue is implemented.

## 12. Testing and evidence

### Q187. What kinds of tests exist?

Backend tests cover API behavior, identity, ownership, providers, RAG, embedding request validation and token-aware chunking, runtime behavior, and Study Library. Frontend Vitest/Testing Library tests cover chat, progress indicators, library behavior, and workspace saving. Separate explicit scripts test selected live PostgreSQL/provider behavior; they are not ordinary unit tests.

### Q188. Why mock providers?

Tests should be repeatable, quick, and able to trigger rare failure cases without spending quota. Mocks let us test malformed JSON, no captions, timeouts, and denied access. They prove our handling of simulated behavior, not that the live provider accepts our credentials, schema, network, or model choice.

### Q189. Why use SQLite tests if production uses PostgreSQL?

Routine API tests use temporary SQLite and mocked providers. The separate PostgreSQL verifier checks locking, throttling and native ranking against isolated databases. The optional benchmark compares rankings with live Cloudflare embeddings.

### Q190. Which security tests are most valuable?

Try no session, expired session, another user's course/video/note, wrong Origin, and shared-cache access without an owned video. Verify rejection happens before provider calls or sensitive cache access. Also test valid and conflicting provider identities, session rotation, and logout revocation.

### Q191. Which concurrency tests are most valuable?

Exercise simultaneous initial claims, eligible retries, expired-claim replacement, stale publication and RAG throttling in independent PostgreSQL sessions. Assert one accepted publication and verify that both rankings stay scoped to the selected compatible document.

### Q192. How would you test note autosaving?

Use fake timers for debounce and controllable promises for network order. Edit A, begin its save, edit B, then close or switch tabs. Assert B is preserved, saves are ordered, failure prevents closure, retry succeeds, and a failed initial load cannot overwrite saved data. Add separate cross-tab conflict tests when implementing versioning.

### Q193. How would you test the chat UI?

Prepare a video, simulate pending/ready/error states, send a question, inspect citations, and test retry. Switch videos or close before a response resolves and assert old content cannot appear. Verify keyboard input, bounded polling, insufficient evidence, and conversation lifecycle. Synthetic responses do not establish live answer quality.

### Q194. What do lint, typecheck, unit tests, and build each prove?

Lint checks selected code-quality rules; typecheck catches static type inconsistencies; tests exercise chosen behaviors; build verifies production compilation/bundling. None alone proves authorization, production performance, or provider availability. Passing checks is evidence with a defined scope, not a universal correctness certificate.

### Q195. What is the latest recorded verification state?

The 6 November continuation note records **140 backend tests**, **13 frontend tests**, clean frontend lint, passing typecheck/build, and passing Ruff lint/format. Older status pages still mention earlier lint failures and smaller counts. These are recorded results, not tests rerun while writing this guide.

### Q196. What has real PostgreSQL testing established?

Recorded isolated checks cover selected migrations, vector storage/ranking, mixed dimensions, claims, stale publication, and throttle concurrency. Separate active-database checks covered saved-transcript preparation/retrieval and earlier core APIs. This does not establish every production race, scale limit, disaster recovery property, or hosted behavior.

### Q197. What has not been fully proven?

One-million-user capacity, complete hosted OAuth/cookie behavior for the current split deployment, full Qwen retrieval and answer factual quality, production peak RAM, broad multilingual retrieval, and every real-provider failure path. Earlier successful smoke runs used earlier embedding versions; do not transfer those results uncritically to a new model.

### Q198. How would you load-test safely?

Use a dedicated environment with synthetic accounts/data and deterministic fake providers first. Model read/write/AI mixes, cold starts, popular videos, large libraries, and failures. Measure latency percentiles, errors, CPU/RAM, connections, lock waits, and queue age. Separately run limited authorized provider checks; never load-test against the archived database or real users' records.

## 13. Deployment and operations

### Q199. How do you run the project locally?

Use native Node and Python processes. Root npm workspace commands start/build/check `frontend/`; Uvicorn starts `backend/app/main.py` on port 8000. The browser uses frontend port 3000. Both must run. Database/provider credentials remain in backend configuration. No Docker is used in this repository.

### Q200. What deployment shape is planned?

Vercel serves the Vite build and forwards API requests to the Render FastAPI service. Neon hosts PostgreSQL. The deployment guide gives the setup; current deployed revision and production scale require separate verification.

### Q201. What environment mistakes commonly break login?

An incorrect Google callback, mismatched frontend Origin, inconsistent `localhost` versus `127.0.0.1`, Secure cookies on local HTTP, or nonsecure cookies on HTTPS. Login should go through the frontend hostname so callback cookies follow the intended origin. Test the real rewrite and Set-Cookie behavior after deployment.

### Q202. Why is the Windows Uvicorn command special?

Async psycopg needs a compatible event loop on Windows. The project supplies `--loop app.runtime:database_event_loop`. It also requires `--no-access-log` for sensitive OAuth query handling. That Windows loop flag is not a universal Linux hosting requirement. Development `--reload` should not be copied into production.

### Q203. What is liveness versus readiness?

Liveness asks whether the process can respond; `/api/health` does not query the database. Readiness asks whether this instance can serve core data requests; `/api/health/ready` checks the database. Neither confirms every external provider works. Do not restart every process just because an AI provider has an outage.

### Q204. What should be logged and monitored?

Log safe request IDs, route templates, statuses, durations, and RAG phase/failure metadata. Add metrics for latency percentiles, error categories, database pool waits, CPU/RAM, provider quota, model load time, and failed/stale claims. The current safe JSON logs are not a complete metrics, tracing, alerting, or on-call platform.

### Q205. Why download embedding weights before runtime requests?

Requests load cached files only, so first use cannot unexpectedly download a model while the user waits. Deployment/build setup explicitly downloads weights. Durable source/vectors belong in PostgreSQL; model files are reproducible artifacts. A model file's disk size is not the Python process's peak RAM.

### Q206. Why start with one embedding worker on a small host?

Each process can load its own model, so more workers can multiply RAM usage. One worker and one inference thread bound the small-host starting footprint, but reduce throughput. The right production count needs measurement or separate inference workers. Multiple workers use separate memory; see [FastAPI's deployment concepts](https://fastapi.tiangolo.com/deployment/concepts/).

### Q207. What is a cold start and why does it matter?

A stopped/new process must start, connect, and potentially load the model. That overhead can exceed an ordinary session-fetch deadline before a long AI operation even starts. Keep cold-start latency separate from warm generation latency. Verify actual host behavior instead of assuming the configured proxy timeout covers everything.

### Q208. How would CI/CD work?

Propose locked dependency installation, frontend checks/tests/build, backend Ruff/tests, isolated PostgreSQL integration, secret scanning, and a reviewable deployment artifact. Apply reviewed migrations as a controlled release step, then smoke-test and monitor. These are a pipeline design, not a claim that every step is currently automated in CI.

### Q209. How would you roll back safely?

Keep the previous application artifact and compatible schema. Disable RAG through its backend flag if needed while retaining data. Use additive migrations so old/new code can coexist during rollout. Do not “roll back” by resetting a database. Preserve the original site's separate hosting/database during migration trials.

### Q210. What is your backup and recovery plan?

Propose tested PostgreSQL backups and point-in-time recovery, protected credentials, and restore drills in a separate environment. Define acceptable data loss (RPO) and recovery time (RTO). Recompute vectors if needed, but prioritize personal notes/progress and identity data. A managed database does not by itself prove backups are enabled or restorable.

## 14. One million users and scaling

Everything in this section is a **worked design proposal**, unless it explicitly points to an existing mechanism. All traffic, size, timing, price, and machine-throughput numbers are assumptions for reasoning, not observed FocusTube production measurements or current vendor prices.

### Q211. What if one million users arrive?

“First I would clarify whether that means registered users, daily active users, or simultaneous users, and which actions they perform. These imply very different load. Then I would estimate request rates and AI work, protect the system with admission limits, and scale the bottleneck while preserving authorization and data correctness.”

### Q212. Calculate load for one million registered users.

Assume 10% are active daily and each sends 30 ordinary API requests:

```text
Registered users       = 1,000,000
Daily active users     = 100,000
Ordinary requests/day  = 100,000 × 30 = 3,000,000
Average requests/sec   = 3,000,000 / 86,400 ≈ 34.7
Assumed 10× peak       ≈ 350 requests/sec
```

These exclude AI calls, asset traffic, and polling unless included in the 30-request assumption. The registration count alone does not establish concurrent load.

### Q213. What if all one million are simultaneous users?

If each sends one API request every ten seconds, that is **100,000 requests/second**, even though each individual seems quiet. One request per minute is about 16,667 requests/second. Video streams mostly go to YouTube, but identity, notes, imports, and AI remain our load. This requires a substantially different capacity plan.

### Q214. How do you estimate requests in flight?

Use Little's Law for a stable system: average in-flight work ≈ arrival rate × average time in the system. At 350 requests/second and 0.2-second mean latency, that is about 70 in flight. Long AI calls must be modeled separately. This is an average relationship, not a p99 estimate or unlimited-capacity promise.

### Q215. Why can AI dominate even when normal API traffic is modest?

Assume 100,000 daily active users each ask two questions: 200,000 questions/day, about 2.31/second on average. At a 10× peak and eight-second average answer time, about **185 AI requests** are in flight. A provider allowing only ten per second is already a bottleneck, regardless of API replica count.

### Q216. Draw your proposed scaled architecture.

```mermaid
flowchart TD
    U[Users] --> EDGE[CDN / edge routing / abuse protection]
    EDGE --> WEB[Frontend static assets]
    WEB --> LB[API load balancer]
    LB --> API[FastAPI replicas]
    API --> PG[(PostgreSQL primary + connection budget)]
    API --> CACHE[(Optional Redis: selected caches / limits)]
    API --> JOBS[Durable job queue]
    JOBS --> WORK[Bounded AI / preparation workers]
    WORK --> PG
    WORK --> EMB[Dedicated embedding capacity if needed]
    WORK --> GEN[Generation providers + quota budgets]
    PG --> READ[(Optional read replicas)]
    U --> YT[YouTube video delivery]
```

The queue, Redis, replica routing, and dedicated inference tier are proposed additions. Private responses still require correct authorization and cache isolation.

### Q217. What would you do in the first hour of a sudden traffic spike?

Inspect errors, saturation, database pool waits, provider quota, and request mix. Preserve core notes/course reads; cap or temporarily disable expensive AI/import work if needed. Apply bounded admission and safe retry messages. Add capacity only where evidence supports it. Do not open unlimited connections or retries while downstreams are already failing.

### Q218. What is vertical versus horizontal scaling?

Vertical scaling gives one machine more CPU/RAM; horizontal scaling adds machines. A larger machine may be a simple first step, while replicas improve capacity and availability. Both need downstream capacity. Adding API replicas cannot solve a single overloaded database, shared provider limit, or memory-heavy model on every process.

### Q219. How many API instances would you need?

Measure an instance under a realistic workload first. If it sustains 100 requests/second at the desired latency and I plan around 60% utilization, I budget 60/second per instance. A 350/second peak needs `ceil(350/60) = 6`; add failure/headroom capacity. That number is invalid for a different request mix or host.

### Q220. How do database pools affect horizontal scaling?

Suppose the database connection budget is 200, with 40 reserved for administration/workers/headroom. Twelve API replicas with ten total connections each use up to 120, fitting the remaining 160. Include overflow, workers, replicas, migrations, and operational clients. A pooler may help, but never assume “more API pods” means more database capacity.

### Q221. How would you scale the database before sharding?

Measure slow queries, reduce loaded columns/results, add justified indexes, paginate in SQL, and tune connection usage. Move repeated aggregates to appropriate precomputed/read models. Scale the primary when needed, and route suitable stale-tolerant reads to replicas. A million accounts alone is not evidence that a relational database must be sharded.

### Q222. Which current endpoints would you optimize first?

Study Library processes all owned resource text before pagination; course listing loads all owned videos; notes listing can return all notes. Move filtering/aggregation/pagination into indexed queries or a dedicated read model. Bound large course imports/details too. Optimize based on measured route cost and user data distribution.

### Q223. How would you scale Study Library search?

Maintain searchable visible text with ownership metadata, then apply authorization, filtering, ordering, and pagination in the query. PostgreSQL full-text search suits word-based search; trigram indexing can help literal substring behavior. Those have different semantics from today's case-insensitive substring matching, so preserve or intentionally change the product contract.

### Q224. Where would Redis help, and what would you never cache carelessly?

It could hold selected short-lived metadata, distributed rate limits, or carefully keyed results. Avoid publicly caching session responses, private notes, or unlock-dependent payloads. Define keys, TTLs, invalidation, failure behavior, and authorization separately. Redis is proposed; current sessions and RAG throttle state live in PostgreSQL.

### Q225. How do you avoid a cache stampede for a popular video?

The current shared database claim already limits concurrent generation of one result. At scale, add queue deduplication, bounded waiters, and controlled retries. A million viewers should not trigger a million identical transcript/model calls. A cache miss still requires ownership, and cached public-source material must never include personal context.

### Q226. How would a queue improve scaling, and what is backpressure?

A queue separates fast request acceptance from expensive execution. Backpressure means limiting admitted work when workers/providers cannot keep up. Bound queue length, enforce user/global budgets, expose waiting state, and expire/cancel unnecessary work. An unbounded queue hides overload and turns it into hours of delay and rising cost.

### Q227. How many workers are needed, and how would you scale embeddings?

If jobs arrive at two/second and each occupies one worker slot for five seconds, ideal demand is ten busy slots. At 70% target utilization, roughly fifteen slots are needed before failure headroom. Measure the actual bottleneck. Cloud embedding throughput depends on network, account request limits and latency.

### Q228. Will provider quota disappear if you add more servers?

No. Global request/token limits remain. Negotiate appropriate quota, reduce repeated work, budget tokens, schedule fairly, and reject/defer overload. Fallback within the same provider can share the same quota. Multiple accounts/keys should not be treated as a way to evade provider limits or terms.

### Q229. Estimate relational storage for a million users.

Assume five courses per user and twenty videos per course: **100 million owned video rows**. Ten notes per user at 2 KB each gives **20 GB of note text alone**. Add row/index overhead, duplicated metadata, sessions, shared content, backups, and replication. These assumptions show why per-user ownership rows and global unique videos must be counted separately.

### Q230. Estimate vector storage.

Assume one million distinct indexed videos with thirty chunks each: thirty million vectors. At 1,024 float32 values per vector:

```text
Raw values per vector = 1,024 × 4 bytes = 4,096 bytes
Raw vector values     = 30,000,000 × 4,096
                      = 122.88 billion bytes ≈ 122.88 GB ≈ 114.4 GiB
```

This excludes vector headers, passage text, row/index overhead, versions, backups, and replicas. Shared indexing grows with distinct indexed videos, not automatically with user count.

### Q231. How would retrieval scale with millions of chunks?

Keep selected-document filtering selective; a global chunk count is not every query's candidate count. Benchmark exact ranking inside videos before replacing it. Broader retrieval may need ANN, model-specific partitions/indexes, and better candidate filtering. Mixed-dimension storage needs explicit model/dimension separation for any vector index; a global mixed-space ANN index is not a valid shortcut.

### Q232. How would you estimate AI spend?

Use measured tokens and actual provider rates. For an **invented example only**, assume 200,000 answers/day, 6,000 input tokens and 500 output tokens each, at $1/million input tokens and $4/million output tokens:

```text
Input/day  = 200,000 × 6,000 / 1,000,000 × $1 = $1,200
Output/day = 200,000 ×   500 / 1,000,000 × $4 =   $400
Total      = $1,600/day before rewrites, retries, and other services
```

Also budget transcript extraction, Cloudflare embeddings, PostgreSQL search and storage, frontend/API compute, network, observability and support.

### Q233. What are SLI, SLO, and SLA?

An SLI measures behavior, such as successful note saves. An SLO is the team's target, such as 99.9% monthly availability for core APIs. An SLA is an external commitment with defined consequences. Propose separate targets for ordinary API requests and slower provider-dependent AI; no such production commitment is established here.

### Q234. What latency and autoscaling metrics matter?

Track p50/p95/p99 separately for ordinary reads/writes, cold model loads, preparation, and answers. Autoscale API capacity on saturation/latency and workers on oldest queued job plus throughput, while respecting downstream budgets. Average CPU alone can miss a provider-bound system with low CPU and many waiting requests.

### Q235. How would you support a million simultaneous learners watching videos?

The heavy video traffic goes to YouTube, so FocusTube is not an origin video CDN. Our responsibility is metadata, identity, notes, progress, and AI. If future progress writes occur every fifteen seconds for a million users, that alone is about **66,667 writes/second**. Coalesce/batch sensibly and define acceptable progress loss before designing that feature.

### Q236. When would you partition, shard, or introduce microservices?

Only after measuring limits that simpler changes cannot satisfy. Partitioning can help lifecycle/query organization; sharding distributes data across databases and complicates joins/rebalancing. A candidate shard key for owned data is user ID, while shared video indexes need another strategy. Extract AI workers for independent scaling sooner than splitting every CRUD domain.

### Q237. How do replicas, multi-region deployment, and consistency interact?

Replicas may lag, so a just-saved note may not appear immediately. Keep read-after-write and authorization-sensitive reads on an authoritative path. Multi-region adds latency, failover, and conflict complexity; start with a clear write region and recovery plan unless global requirements justify more. “Eventual consistency” is not permission to return another user's data.

### Q238. How would you handle overload, DDoS, and abusive AI use?

Layer edge traffic controls with authenticated user/plan limits, global provider/token budgets, concurrent-job caps, and bounded payloads. Use circuit breakers for repeated downstream failures and isolate AI from core note/course capacity. Return clear retry/degraded-service states. A CDN protects cacheable traffic; it cannot make unlimited private writes or AI calls cheap.

### Q239. What consistency or collaboration changes would notes need at scale?

For independent devices, add a version or ETag so stale writes produce a visible conflict instead of silent last-write-wins. For real-time collaboration, evaluate CRDT/OT and document-level permissions, with a dedicated synchronization design. Serialized saves in one browser editor do not solve simultaneous editing across devices.

### Q240. Give your final 90-second answer to the million-user question.

“I would first turn one million users into a workload: daily activity, peak requests, videos per user, and AI questions. For example, one million registered users with 100,000 daily active users could mean around 350 ordinary API requests per second at an assumed peak, while a million concurrent users is a very different problem.

“I would measure API, database, and provider saturation. I would preserve same-origin routing and backend ownership checks, scale API replicas within a database connection budget, push library filtering and pagination into indexed queries, and cache only suitable data.

“I would move slow AI and preparation work to durable, deduplicated jobs with bounded workers and provider-wide token/request budgets. Shared video results avoid repeated cost, but Cloudflare and Gemini quotas still need capacity planning.

“I would use latency/error SLOs, load tests, restore drills, and gradual releases to prove improvements. I would consider dedicated inference, read replicas, broader vector indexes, or sharding only when measurements justify them. I would not claim the current application has already been tested at that scale.”

## 15. Debugging and incident questions

### Q241. A user gets a 401 while the page still looks logged in. Why?

The layout/client state may be stale while the database session expired or was revoked. Inspect the request ID, cookie presence/flags, session expiry, and auth refresh behavior without logging token values. A frontend “authenticated” label never overrides the backend's current decision. Distinguish 401 from an auth-service 5xx failure.

### Q242. Login works locally but fails after deployment. What do you inspect?

Compare the exact Google redirect URI, frontend Origin, HTTPS/Secure settings, proxy destination, and callback Set-Cookie headers. Confirm the browser stays on the intended frontend host. Check safe OAuth error categories. Avoid changing the old production site's identity configuration while debugging a separate trial deployment.

### Q243. The backend is healthy but the UI cannot load courses. What next?

Compare liveness with readiness, then direct backend and frontend-proxied requests. Check session status, `BACKEND_URL`, rewrite/build configuration, response status, and safe request logs. A health 200 does not prove database access or authorization. Reproduce one failing request before changing unrelated settings.

### Q244. Generation stays pending forever. What could be wrong?

Check claim timestamp/expiry, process restarts, provider deadlines, database publication, and UI polling limits. A dead request needs an eligible reclaim; a stopped poll needs a recoverable UI. Do not manually delete shared rows as the first fix. Distinguish a valid active claim from abandoned work.

### Q245. A summary misses the final half of a long lesson. Is RAG broken?

Not necessarily. Summary generation only sends the first 20,000 characters. Chat uses separately prepared full-transcript chunks. Check which feature produced the answer. For summaries, propose full-coverage section synthesis; for chat, inspect retrieved passages and whether late transcript text was present and embedded.

### Q246. Chat gives an unrelated answer with real citations. What do you debug?

Check transcript quality, index compatibility, rewritten question, retrieval candidates, and whether the cited passages actually support the claim. Real IDs do not prove support. Use a controlled evaluation harness instead of logging private live questions/passages. Fix the failing stage: source, retrieval, or generation.

### Q247. Why do quota errors still occur?

Cloudflare, Gemini, Supadata and Apify have independent quotas. Identify the failure category and phase. Reusing a prepared index skips document embedding, while questions still need query vectors and Gemini generation.

### Q248. Notes are lost after quickly closing the workspace. How do you investigate?

Reproduce typing followed by close before debounce finishes, in-flight save plus newer edit, failed save, and failed initial load. Inspect flush/serialization behavior and closure conditions. The current shared workspace addresses those cases, but browser crashes, abrupt navigation, and multi-device edits need separate guarantees. Never promise zero possible note loss.

### Q249. A user sees the wrong completion state after a failed request. Why?

The course UI currently updates optimistically and has limited HTTP-failure reconciliation. A network response can be non-OK without rejecting `fetch`. Check `response.ok`, revert/refetch on failure, and present retry. This is a concrete improvement to discuss rather than pretending every mutation has perfect optimistic rollback.

### Q250. Database connections are exhausted after adding replicas. What happened?

Each process brought a pool, possibly including overflow and model workers with their own sessions. Total connections exceeded the database budget. Reduce per-process limits, bound requests/jobs, check transaction leaks and long-held sessions, and evaluate a compatible pooler. Blindly increasing every pool usually worsens the incident.

### Q251. A model update breaks prepared chat for old videos. What should happen?

Compatibility checks should report `index_incompatible`/not prepared. Rebuild derived chunks from the saved transcript and publish a compatible generation. Source text and user data remain available. Never compare embeddings from incompatible spaces or reset the database to solve an index update.

### Q252. The service runs out of memory. What do you check first?

Worker/process count, per-process model loads, native runtime memory, large transcript batches, all-record queries, and concurrent in-flight requests. Compare warm and peak RSS on the actual host. Keep inference bounded, isolate workers if needed, and fix large reads. Weight-file size and passing local tests are not a host-memory guarantee.

## 16. Behavioral questions and project defense

### Q253. What was your biggest technical challenge?

Choose a challenge you can honestly explain. A strong example is shared generation concurrency: two requests can race, a worker can die, and a stale worker can return. Explain the invariant, claim acquisition, saved-source retry, guarded publication, and how it was tested. Do not claim you personally authored work you only reviewed.

### Q254. Tell me about a bug and what you learned.

One documented example is async psycopg failing under Windows' default event loop. The fix was a compatible runtime loop used by Uvicorn/scripts, with a regression check. The lesson: a valid database URL and passing SQLite tests do not prove a live PostgreSQL runtime works. Add your actual involvement and outcome.

### Q255. Tell me about a difficult tradeoff.

Hosted Qwen3 reduces CPU and memory needed for inference and supports cross-lingual retrieval. In exchange it adds network latency and Cloudflare quotas. Actual relevance and hosted resource use need measurement.

### Q256. What would you do differently if starting again?

“I would define feature boundaries and API contracts early, add representative evaluation data for RAG, and plan versioning for derived AI artifacts. I would keep the first deployment simple but make slow-work recovery explicit. I would also avoid overstating test coverage across SQLite, PostgreSQL, providers, and browser behavior.”

### Q257. What is the weakest current part?

Pick a real limitation and a concrete fix: request-bound AI work → durable jobs; Python-side library processing → indexed query/read model; progress optimism → error reconciliation; summary prefix limit → full-coverage synthesis; cross-device notes → version checks. Prioritize one based on impact rather than listing fashionable technologies.

### Q258. What would you build next?

First stabilize the current experience: reliable deployment, full source-supported answer evaluation, provider budgets, and slow-work recovery. Then consider full-transcript summaries, timestamped citations, or course-wide retrieval based on learner need. Course/private-note retrieval needs a new authorization design, not just removal of the video filter.

### Q259. How do you explain your personal contribution?

Use a factual template: “I owned [specific feature], changed [specific files/flows], made [decision] because [constraint], and verified it with [evidence]. I used [tools/help] for [scope], and reviewed/debugged [parts].” Avoid “I built everything” unless you can defend every important path and it is true.

### Q260. Did you use AI to build this?

Answer honestly: “I used AI tools for [actual tasks]. I treated output as a proposal, checked it against source/docs, and validated behavior with [actual checks]. I can explain the architecture and tradeoffs and identify remaining limits.” Demonstrate understanding with one claim race, one ownership check, and one RAG failure example.

### Q261. What impact numbers should you put on your resume?

Use measured, reproducible numbers with context. The repository records an offline local-model check around 2.54 seconds and a saved-transcript Neon preparation/retrieval check around 12.81 seconds; neither is user-facing answer latency or a production SLA. Do not invent user counts, percentage savings, accuracy, uptime, or scale results.

### Q262. What if the interviewer suggests a different stack?

Ask which requirement they want to improve, then compare tradeoffs. “A Node backend could reduce language count. A separate vector service isolates search operations but adds network latency and another service to monitor.” Show adaptability rather than defending a brand at all costs.

### Q263. What if you do not know the answer?

Say what you know, identify the uncertainty, and explain how you would verify it. For example: “I have not load-tested that case. I would estimate the workload, measure per-instance capacity, inspect database/provider limits, and run an isolated test.” Reasoned honesty is stronger than inventing a benchmark or a hidden implementation.

### Q264. How should you end the project discussion?

“FocusTube helped me understand that a useful AI application needs more than an LLM call: ownership, persistent learning state, validated outputs, failure recovery, and inspectable evidence all matter. The current implementation solves a focused learning workflow; my next work would validate deployment and retrieval quality and strengthen expensive-work capacity.” Adapt this to what you personally learned.

## 17. Glossary

| Term | Easy meaning in this project |
| --- | --- |
| API | An HTTP contract the UI uses to request data or actions |
| Endpoint | One method/path combination, such as GET `/api/courses` |
| Router | A group of backend endpoints |
| Middleware | Code around requests, such as Origin checks and logging |
| Dependency injection | Supplying reusable requirements such as the current user/database session |
| Serialization | Turning internal objects into response data such as JSON |
| ORM | A toolkit for working with database tables through models and query expressions |
| Driver | Software that communicates with the database; here, psycopg |
| Transaction | A group of database changes committed or rolled back together |
| Constraint | A rule the database enforces, such as unique course/playlist membership |
| Index | A lookup structure that can speed selected queries at storage/write cost |
| Migration | A versioned schema change |
| Connection pool | Reused database connections with a capacity limit |
| Foreign key | A database link to an existing parent row |
| Cascade | A parent operation automatically affecting dependent rows |
| Normalization | Organizing data to reduce unwanted duplication/inconsistency |
| Authentication | Proving who is making the request |
| Authorization | Checking what that identity may access |
| OAuth | A framework for delegated authorization |
| OIDC | Identity/login rules built on OAuth |
| Provider subject | A provider-issued stable account identifier |
| Opaque token | A random credential whose contents do not explain the user |
| Hash | A one-way fingerprint, not reversible encryption |
| Session | Server-recognized application login state |
| CSRF | Tricking a browser into an unwanted action using its credentials |
| XSS | Untrusted content executing as script in a user's browser |
| IDOR | Accessing another user's object by changing a reference/ID |
| Origin | Scheme, host, and port identifying a browser request's source |
| Async I/O | Letting other work run while waiting on network/database operations |
| Concurrency | Multiple tasks making progress during overlapping time |
| Parallelism | Work executing at the same instant on multiple execution resources |
| Race condition | An outcome that depends on an unsafe ordering of concurrent work |
| Claim/lease | Temporary ownership of shared work with an identity/expiry |
| Atomic update | A database decision/change performed as one indivisible operation |
| Idempotency | Repetition not causing unintended extra effects |
| Retry budget | A bound on repeated attempts/time/cost |
| Backoff/jitter | Waiting longer between retries, with randomness to avoid synchronized retries |
| Circuit breaker | Temporarily stopping calls to a repeatedly failing dependency |
| Backpressure | Refusing/delaying new work when capacity is saturated |
| RAG | Retrieve evidence, then generate an answer using it |
| Transcript | Text of what is spoken in a video |
| Token | A model's text unit; not necessarily a word or character |
| Chunk | A passage of transcript used for retrieval |
| Embedding | A vector of numbers representing text for similarity |
| Vector dimension | How many numbers an embedding contains |
| Cosine distance | A direction-based measure used to rank vector closeness |
| Top-k | The k highest-ranked retrieval results |
| ANN | Approximate nearest-neighbor search, trading exactness for other performance properties |
| Reranker | A second model/stage that reorders retrieved candidates |
| Grounding | Basing an answer on supplied evidence |
| Hallucination | A plausible output that is unsupported or false |
| Prompt injection | Untrusted data trying to act as model instructions |
| Citation validation | Checking cited IDs exist in the supplied source set |
| Entailment | Whether the evidence actually supports the claimed meaning |
| Debounce | Wait until activity pauses before doing work |
| Throttle | Limit how much work is admitted in a period |
| Hydration | Connecting React's browser behavior to server-produced HTML |
| CDN | Distributed delivery/cache for suitable content such as static assets |
| Replica | Another copy/service instance; database read replicas can lag |
| Sharding | Splitting data across separate database ownership groups |
| p95 latency | The duration within which 95% of measured requests complete |
| RPO / RTO | Acceptable recovery data loss / acceptable recovery time |
| SLI / SLO / SLA | Measurement / internal target / external service commitment |

## 18. Revision sheet, practice, and code references

### The one-page facts to remember

| Topic | Say this accurately |
| --- | --- |
| Pitch | A focused learning workspace around YouTube playlists |
| Frontend | Vite 8 / React 19 / React Router 7 / TypeScript / Tailwind 4 / Tiptap |
| Backend | FastAPI is the sole business/auth/database/provider owner |
| Persistence | PostgreSQL/Neon + async SQLAlchemy + psycopg + Alembic |
| Browser integration | Same-origin `/api/*` rewrite to backend |
| Identity | Google OIDC; provider subject; verified email |
| Application login | Random HttpOnly cookie; only hash/expiry stored in DB |
| Permission boundary | Check current session and owned course/video before data/cache use |
| Video delivery | YouTube iframe; no FocusTube video storage/transcoding |
| Summary | Shared by YouTube video; full source saved; first 20,000 characters generated over |
| Unlock | Per owned video; no payment mechanism implied |
| Summary claim | Unique ID, two minutes plus optional Apify allowance, three-attempt content cap |
| RAG claim | Separate five-minute lease; atomic index publication |
| RAG embedding | Cloudflare Qwen3, 1,024 dimensions, 8,192-token context |
| RAG passages | 512-token budget including up to 64 tokens of overlap by default |
| Retrieval | Exact video-document cosine and BM25 with RRF, up to six passages |
| Citation guarantee | Source IDs belong to retrieved set; truth/support still needs evaluation |
| History | Up to six bounded messages supplied; browser-memory conversation |
| RAG allowance | Ten prepare/ask requests per user per minute, database-backed |
| Deadlines | Summary/preparation 90 seconds plus optional Apify allowance. Complete RAG ask 60 seconds |
| Library | Saved owned resources; no generation on opening; backend text processing before page slicing |
| Verification | Separate mock/SQLite, PostgreSQL, provider, browser, and hosted evidence |
| Scale answer | Estimate workload; measure; bound expensive work; protect DB/provider budgets |

### Common traps to avoid

- “We use Prisma/Auth.js.” Those are historical, not the active implementation.
- “We trained Gemini/Qwen.” The app uses pretrained models and does not train them.
- “Tokenization means chat is offline.” Embeddings and generation use remote providers.
- “Hybrid always beats dense search.” Compare against the exact filtered baseline on labeled questions.
- “The summary reads the whole video.” It uses a transcript prefix; RAG preparation covers the full transcript.
- “The model watches the video.” Current AI uses transcript text, not video frames/audio understanding.
- “Citations prove accuracy.” They prove valid source membership; support still needs evaluation.
- “A random UUID prevents unauthorized access.” Ownership checks do.
- “Client cancellation guarantees server cancellation.” It does not.
- “Database claims mean durable queued jobs.” They coordinate request-bound work.
- “Pagination makes the library query cheap.” Current backend processing precedes page slicing.
- “Resume-position fields mean fully automatic tracking.” The current iframe does not implement that integration.
- “Watch time is exact telemetry.” Weekly duration sums completed lessons' stored durations; import does not currently populate durations, and it is not measured viewing time.
- “All tests passing proves production.” Different environments require different evidence.
- “The current migration is definitely the live URL's code.” Hosting revision/configuration was not checked here.
- “A million users needs Kafka/Kubernetes/sharding.” First define activity and measure the bottleneck.

### Use this framework for an unfamiliar design question

1. **Clarify the requirement:** Who uses it, how often, how quickly, with what privacy/correctness needs?
2. **Describe today's behavior:** Identify the actual endpoint, state, and limitation.
3. **State the invariant:** For example, a user never reads another user's notes.
4. **Estimate the workload:** Requests, tokens, rows, vectors, connections, and bursts.
5. **Choose the smallest justified change:** Explain the benefit and drawback.
6. **Describe failure behavior:** Retry, timeout, duplicate execution, stale data, and rollback.
7. **Explain validation:** Tests, representative benchmarks, and rollout metrics.

### Short mock interviews

| Round | Questions to practise | What a strong answer demonstrates |
| --- | --- | --- |
| Project pitch, 10 minutes | Q1, Q11, Q25, Q35, Q10 | Clear problem, complete user journey, honest limits |
| Full stack, 20 minutes | Q30, Q61, Q70, Q77, Q88, Q95, Q107 | Request/data flow and practical state handling |
| Security, 15 minutes | Q111, Q114–Q123, Q125–Q129 | Identity, object authorization, browser/model threats |
| AI/RAG, 20 minutes | Q132, Q136, Q147, Q155, Q158, Q162, Q169–Q174 | Actual pipeline and evidence limits |
| System design, 30 minutes | Q211–Q220, Q226–Q232, Q237, Q240 | Workload math, backpressure, budgets, consistency |
| Debugging, 15 minutes | Q241, Q244–Q251 | Hypotheses, safe evidence, targeted fixes |

### Five-day preparation plan

| Day | Study | Practise |
| --- | --- | --- |
| 1 | Q1–Q60 and the truth table | Give both pitches; draw the architecture and first-user flow from memory |
| 2 | Q61–Q130 | Trace an authenticated note save; explain one UI race and one cross-user denial |
| 3 | Q131–Q186 | Draw generation/RAG separately; explain stale workers, token windows, and citation limits |
| 4 | Q187–Q240 | Recalculate traffic/storage/cost without looking; defend your proposed bottleneck fixes |
| 5 | Q241–Q264 and revision sheet | Conduct timed mock rounds and inspect every source path you cannot explain |

If you have only one evening, prioritize Q1–Q2, Q11–Q23, Q25–Q35, Q91–Q99, Q111–Q123, Q131–Q138, Q147–Q174, Q211–Q220, Q240, and the traps above.

### A reviewable demonstration sequence

Use your normal authorized local account and avoid destructive or stress-test actions during an interview demo.

1. Show the signed-in course list and explain where identity is checked.
2. Open an existing course/lesson; distinguish YouTube video delivery from app data.
3. Write a small note, wait for saved state, switch tabs, and reopen it.
4. Open existing summary/quiz material and explain shared content versus per-video access.
5. If providers/quota are available, prepare/ask about an owned video and inspect the actual excerpts.
6. Show an unrelated question's insufficient-evidence behavior; do not promise deterministic model output.
7. Find the saved resource in Study Library and explain its current search implementation.
8. Open the code for one ownership check and one claim guard. Explain what happens if a stale worker returns.

Do not import a giant playlist, load-test, expose environment files, apply migrations, or reset data during a demo just to prove a point.

### Source map: verify before the interview

Paths below are relative to this document. Source is authoritative; documentation records can contain historical states.

| Topic | Read |
| --- | --- |
| Project overview and dependency versions | [README](../README.md), [frontend dependencies](../frontend/package.json), [backend dependencies](../backend/pyproject.toml) |
| Latest recorded checks and UI state | [Newest continuation note](development/SESSION_HANDOFF.md) |
| Architecture and HTTP contracts | [Architecture](ARCHITECTURE.md), [API](API.md) |
| Data relationships/constraints | [Models](../backend/app/models.py), [schemas](../backend/app/schemas.py) |
| Engine/session lifecycle | [Database](../backend/app/database.py), [runtime](../backend/app/runtime.py) |
| Configuration defaults | [Settings](../backend/app/config.py); inspect local secrets privately, never display them |
| Authentication and object ownership | [Auth router](../backend/app/routers/auth.py), [dependencies](../backend/app/dependencies.py) |
| Origin validation, errors, safe logging, health | [Application entry](../backend/app/main.py) |
| Import and sync | [Course router](../backend/app/routers/courses.py), [YouTube adapter](../backend/app/services/youtube.py) |
| Progress, notes, unlock reads, generation stages | [Video router](../backend/app/routers/videos.py) |
| Statistics caveats | [Statistics router](../backend/app/routers/stats.py) |
| Study Library query/search | [Library router](../backend/app/routers/study_library.py) |
| Summary claims and generation | [AI router](../backend/app/routers/ai.py), [Gemini adapter](../backend/app/services/gemini.py), [transcript adapter](../backend/app/services/transcripts.py) |
| RAG HTTP validation | [RAG router](../backend/app/routers/rag.py) |
| Chunking, claims, throttle, exact retrieval, publication | [RAG service](../backend/app/services/rag.py) |
| Cloudflare batches and token limits | [Embedding adapter](../backend/app/services/rag_embeddings.py), [chunker](../backend/app/services/rag_chunking.py) |
| Follow-up rewriting, answer shape, provider errors | [RAG provider](../backend/app/services/rag_provider.py) |
| Schema history | [Initial migration](../backend/migrations/versions/0001_initial.py), [RAG migration](../backend/migrations/versions/0002_video_rag.py), [variable-dimension migration](../backend/migrations/versions/0003_variable_embedding_dimensions.py) |
| Browser/server API boundary | [Vercel rewrite](../vercel.json), [browser API helper](../frontend/src/lib/backend.ts) |
| UI auth state | [Auth provider](../frontend/src/components/auth/AuthProvider.tsx), [protected layout](../frontend/src/components/auth/ProtectedLayout.tsx) |
| Player and optimistic progress | [Player modal](../frontend/src/components/course/VideoPlayerModal.tsx), [course content](../frontend/src/components/course/CourseContent.tsx) |
| Autosave and close/save behavior | [Note editor](../frontend/src/components/notes/NoteEditor.tsx), [workspace](../frontend/src/components/learning/LearningWorkspace.tsx) |
| Chat lifecycle and rendering | [Video chat](../frontend/src/components/learning/VideoChat.tsx) |
| Honest generation indicators | [Progress component](../frontend/src/components/course/AiGenerationProgress.tsx) |
| Tests and live scripts | [Backend tests](../backend/tests/), [frontend tests](../frontend/tests/), [explicit check scripts](../backend/scripts/) |
| RAG evidence and history | [RAG guide](RAG_GUIDE.md), [RAG status](RAG_STATUS.md) |
| Migration and hosting limitations | [Migration status](MIGRATION_STATUS.md), [deployment plan](DEPLOYMENT_GUIDE.md), [development guide](DEVELOPMENT.md) |

### What to be able to draw without notes

- Browser → frontend proxy → FastAPI → database/providers, with YouTube delivery drawn separately.
- User → course → owned video → personal note; shared AI/RAG data associated by external video ID.
- Login redirect → verified provider identity → random application session → hashed database lookup.
- Generation claim → saved transcript → Gemini → validated output → guarded publish → per-video unlock.
- Full transcript → overlapping chunks → local vectors → document-scoped retrieval → grounded answer → server-built citations.
- Proposed high-traffic design with bounded queues, connection budgets, and provider limits clearly marked as future work.
