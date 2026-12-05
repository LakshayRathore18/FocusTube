# How video chat works in FocusTube

RAG means **Retrieval-Augmented Generation**. In everyday language: **find useful parts of the video transcript, then ask the AI to answer using those parts**.

Think of an open-book exam. The transcript is the textbook. Retrieval finds the relevant pages. Gemini writes an answer with those pages in front of it. The excerpts under the answer let you check its work.

This feature answers questions about **one selected video**. You can use it before generating a summary or completing the video.

## Try it

The quickest way: open **Courses → your course** and click the blue **Ask AI** button beside a video's Play, study notes and personal notes actions. This opens that video's Ask AI tab directly; no summary is required. Close the workspace to return to the course list.

Alternatively, open a saved resource in **Study Library** and select **Ask AI** for that resource's video. The shared workspace has Ask AI alongside Personal notes, AI summary, and Quiz when video chat is enabled by the backend. Chat is video-specific and is not stored as a library item.

1. Click **Prepare video chat**. This fetches and indexes the transcript if needed. Preparing a video can take longer than asking a question.
2. Ask something specific about the lesson. For example, “Why does the instructor use this approach?”
3. Expand the sources under the answer and compare the explanation with the transcript passages. The video link opens the original video; there are no timestamp links in this version.
4. Ask a follow-up such as “Can you explain that example?” The chat uses recent messages to interpret “that.”

The chat has suggested starter questions, separate question/answer bubbles and expandable transcript source cards. The question box stays visible while messages scroll in their own pane with a dark scrollbar. It starts as one line and grows to a fixed limit for longer questions. The top-right X closes the workspace. Press **Enter** to send or **Shift+Enter** for a new line. While an answer is being prepared, your question appears in the conversation with a working indicator. If it fails, the question remains in the box for retry.

Closing the workspace clears the conversation. The prepared transcript remains in the database, so reopening the same video usually needs no new preparation. Switching between workspace tabs keeps the conversation while that workspace stays open.

## Preparing a video

```mermaid
flowchart TD
    Y[Owned YouTube video] --> I{Compatible ready index?}
    I -->|Yes| R[Reuse existing passages and embeddings]
    I -->|No| C[Claim preparation and check transcript caches]
    C -->|Cache hit| V[Use saved transcript]
    C -->|Cache miss| S[Supadata native captions]
    S -->|Usable captions| V
    S -->|Confirmed no captions and fallback enabled| A[Apify Whisper with language detection]
    A -->|Usable transcript| V
    S -->|Other failure or fallback disabled| X[Return safe error]
    A -->|Failure| X
    V --> T[Validate transcript and save before indexing]
    T --> P[Split by Qwen tokens and source boundaries]
    P --> E[Cloudflare Qwen3 document batches]
    E --> D[Publish 1024-dimensional vectors and passages in PostgreSQL with pgvector]
```

RAG first checks its own saved transcript, then the shared AI transcript cache. Summary and quiz generation check the same caches in the opposite order. On a miss, Supadata requests native captions. Apify Whisper can transcribe eligible videos when native captions are unavailable. See the [transcript policy](ARCHITECTURE.md#transcript-extraction).

The pinned Qwen tokenizer measures each passage. The splitter works down from paragraph breaks to sentence endings, whitespace and token offsets, including Hindi danda punctuation. It prefers natural boundaries near the token budget, verifies the final slice and preserves the original character offsets. The initial settings are **512 tokens with up to 64 tokens of overlap inside the budget**. Short transcripts use one chunk. Very long sentences or unbroken text split safely, and the splitter can shorten overlap to maintain forward progress.

Cloudflare Workers AI embeds every passage independently with **Qwen3-Embedding-0.6B**. Each normalized vector has **1,024 values**. The tokenizer is the only Qwen asset installed on the backend. The full transcript is indexed. The summary/quiz path still sends its first 20,000 characters to Gemini.

## Part two: answering your question

```mermaid
sequenceDiagram
    participant You
    participant API as FastAPI
    participant DB as Neon / pgvector
    participant CF as Cloudflare Qwen3
    participant AI as Gemini
    You->>API: Question + recent conversation
    API->>API: Verify login, ownership and request allowance
    API->>AI: Resolve follow-up wording if needed
    API->>CF: Embed the standalone question with a retrieval instruction
    CF-->>API: Query vector
    API->>DB: Find six closest passages in this video's document
    DB-->>API: Transcript passages
    API->>AI: Answer using only these passages
    AI-->>API: Answer, evidence flag and source IDs
    API->>API: Validate source IDs and build citations
    API-->>You: Answer + expandable transcript excerpts
```

For “Why did it fail?”, a short rewriting step may use the recent conversation to identify what “it” means. If rewriting fails, the system searches with the original question. History helps interpret your question; it is never treated as transcript evidence.

Retrieval uses **cosine distance**: a comparison of vector direction. Lower distance means closer meaning. We search exactly within the selected video's chunks and take up to six. There is no approximate search index yet; the smaller scope makes exact search a reasonable first implementation ([pgvector Python documentation](https://github.com/pgvector/pgvector-python)).

The model receives source labels such as `S1` and `S2`. It must return structured data with an answer, whether evidence is sufficient, and the source labels it used. FastAPI rejects unknown labels or an answered result without a citation. Excerpts, titles and URLs are built from server-side records.

## What the database remembers

| Table | What it stores | Why |
| --- | --- | --- |
| `rag_documents` | Full transcript, hash, model/version, preparation status and claim | Reuse work and recover interrupted preparation |
| `rag_chunks` | Ordered passages, source offsets and 1,024-dimensional embeddings | Find relevant transcript evidence |
| `rag_rate_limits` | Each user's current request-window start and counter | Enforce limits across server processes |

Documents are shared by YouTube video ID to avoid paying to index the same video repeatedly. Sharing storage does **not** share authorization: every status, prepare and ask request checks that the signed-in user owns the application video. Deleting a course removes access through that course, even when the shared index stays cached.

Questions and answers are **not stored by FocusTube**. The browser holds the conversation in memory and sends at most six previous messages per question. The necessary text is sent to the external AI provider to answer the request; memory-only history does not mean provider processing is local.

Preparing chat does not change summaries, quizzes, progress, AI attempts or unlock timestamps.

## What can go wrong

| What you see | Meaning / next step |
| --- | --- |
| Prepare video chat | No compatible index is ready. Prepare it explicitly. |
| Preparing | Another request may be preparing this shared video. Status checks are free. |
| Taking longer | Automatic polling stopped after two minutes. Refresh status later. An abandoned claim becomes retryable after five minutes. |
| Captions unavailable | There is no usable transcript. We cannot answer from missing source material. |
| Not enough transcript evidence | The retrieved passages did not support an answer. Try a more specific question. |
| Request allowance reached | Wait and retry. RAG allows ten mutation requests per user per minute; provider quotas also apply. |
| Technical failure | Retry is safe. A fetched transcript survives embedding failure. Failed questions remain in the input for retry. |

A database **claim** is a temporary reservation: “this request is preparing this document.” Only the current claim can publish. The complete index becomes visible atomically, so users never search a half-built transcript. Provider calls happen outside database transactions. Preparation has a 90-second deadline plus the optional Apify allowance; the answer pipeline has a 60-second deadline, including rewriting and generation failover.

The browser cancels its requests when the workspace closes or the video changes and discards old responses. Cancellation does not guarantee server work stops. Expiring claims provide recovery if that happens.

## Limits to understand

RAG reduces unsupported answers; it does not guarantee correctness. A valid citation proves the passage was retrieved, **not** that every claim in the answer follows from it. Captions can be inaccurate, retrieval can miss useful passages, and the model can misinterpret them. Check the excerpts and video when accuracy matters.

Transcript instructions and browser history are treated as untrusted input in prompts. That is a safeguard, not proof that all prompt-injection attacks are impossible.

This version has no course-wide search, personal-note retrieval, saved chats, timestamps, uploads, worker queue or retrieval reranking. Very long videos may exceed the preparation deadline and need a later architecture change; we do not silently index only their beginning.

## Where the implementation lives

| File | Plain-language job |
| --- | --- |
| `backend/app/routers/rag.py` | Receives chat requests, checks access and validates question/history sizes |
| `backend/app/services/rag.py` | Claims preparation, reuses transcripts, publishes indexes, searches and validates citations |
| `backend/app/services/rag_provider.py` | Calls Gemini for rewriting and structured answers |
| `backend/app/services/rag_embeddings.py` | Cloudflare document batching, instructed query embedding and response validation |
| `backend/app/services/rag_chunking.py` | Pinned Qwen tokenizer, overlapping chunks and source offsets |
| `backend/app/services/transcripts.py` | Supadata native captions and guarded Apify Whisper fallback |
| `backend/app/models.py` | Declares the three RAG tables |
| `backend/migrations/versions/0002_video_rag.py` | Adds those tables and enables pgvector |
| `backend/migrations/versions/0003_variable_embedding_dimensions.py` | Allows mixed vector lengths while preserving stored values |
| `backend/migrations/versions/0004_apify_retry_after.py` | Stores Apify's retry deadline |
| `backend/migrations/versions/0005_qwen_embedding_dimensions.py` | Enforces 1,024 dimensions in Qwen document metadata |
| `frontend/src/components/learning/VideoChat.tsx` | Preparation controls, messages, questions, polling, retries and citations |
| `frontend/src/components/learning/LearningWorkspace.tsx` | Shared resource workspace and video-specific Ask AI tab |
| `frontend/src/lib/use-video-chat.ts` | Reads the backend capability so disabled chat stays hidden |
| `backend/tests/test_rag.py` | Isolated behavior/security tests with mocked providers |
| `frontend/tests/video-chat.test.tsx` | Chat interaction, cancellation and polling tests |
| `backend/scripts/check_rag.py` | Explicit live database/embedding availability check |
| `backend/scripts/verify_rag_postgres.py` | Explicit migration/vector/concurrency checks in a dedicated test database |

## Configuration and rollout

Copy the placeholders from `backend/.env.example` into ignored `backend/.env`. Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` for an account-scoped Workers AI token. Use Cloudflare's Workers AI token template or assign **Workers AI Read** and **Workers AI Edit** to the custom token. [Cloudflare REST setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)

Gemini needs `GEMINI_API_KEY` for rewriting and answers. Fresh transcripts need `SUPADATA_API_KEY`, with `APIFY_API_TOKEN` optional. Use `RAG_ENABLED=false` during setup. `RAG_CHUNK_SIZE_TOKENS=512` and `RAG_CHUNK_OVERLAP_TOKENS=64` are configurable starting values. Use a size of 4 to 8,176 and overlap from zero to one less than the size. Remove the retired `RAG_EMBEDDING_MODEL` variable from new deployments.

From `backend/`, after dependency installation:

```powershell
.\.venv\Scripts\python.exe -m scripts.setup_tokenizer
.\.venv\Scripts\python.exe -m scripts.check_database
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
```

Confirm the separate FastAPI database target before applying migrations and get explicit approval for a live target. The database preflight reads the configured database and checks archive separation. The tokenizer setup downloads only `tokenizer.json` from a pinned Qwen revision, checks SHA-256 and caches it in `backend/.cache/tokenizers/`. Runtime uses the local file and generates no model downloads.

Revision `0004` adds the Apify cooldown field. Revision `0005` adds a Qwen-only dimension check on document metadata. The dimension-flexible `vector` column from `0003` already accepts 1,024 values. The migration preserves all rows, vectors and transcript caches. Every prepared index must match the embedding model, dimensions, tokenizer revision, splitter version, size and overlap. Incompatible ready indexes show `index_incompatible`. After enabling RAG and restarting, select **Prepare video chat** again as needed. Preparation reuses cached transcripts and replaces the old derived chunks and embeddings in one transaction. Work that fails midway can be retried from the saved transcript. A lost or abandoned request can need up to five minutes for its claim to expire.

For operational rollback, set `RAG_ENABLED=false` and restart or deploy the previous backend release. Leave `0005` applied. Its constraint permits the previous model. If using the previous embedding release with RAG enabled, supply that release's model files and configuration and prepare any videos already rebuilt by Qwen. It rebuilds its own vectors from cached transcripts. Stored captions, Whisper text, AI study materials, notes and progress need no restore. Avoid running both embedding releases with chat enabled against one database during rollout.

### Workers AI limits and failure behavior

- Model `@cf/qwen/qwen3-embedding-0.6b` has an 8,192-token input window. FocusTube reserves 16 tokens for provider formatting and counts Qwen's instructed query form. Document payloads use `documents`. Query payloads use `queries` plus the instruction "Given a question about an educational video, retrieve transcript passages that answer the question." The native result is a positional matrix. The adapter checks success, row count, shape when supplied, dimensions and finite, nonzero vectors, and preserves row order. The response has no per-row IDs to independently detect a provider-side reorder. [Cloudflare model schema](https://developers.cloudflare.com/workers-ai/models/qwen3-embedding-0.6b/)
- FocusTube sends up to 16 passages per request. The native schema allows 32 inputs. Each attempt has a six-second deadline with at most one retry on transient errors. The adapter honors short `Retry-After` delays up to two seconds. Longer delays return immediately, with the provider wait reflected in the 429 response when valid. The defaults for text embeddings are 3,000 requests per minute, and general REST limits such as 1,200 requests per five minutes may also apply. Other workloads on the account can consume shared capacity. [Workers AI limits](https://developers.cloudflare.com/workers-ai/platform/limits/) and [REST API limits](https://developers.cloudflare.com/fundamentals/api/reference/limits/)
- Workers AI currently lists a shared free allowance of 10,000 Neurons per day. Qwen's listed rate is $0.0118 per million input tokens. Check the account's plan and usage before reindexing many videos. Cloudflare quota and Gemini quota are independent. [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- Missing or rejected credentials, absent tokenizer files, timeouts, request errors and malformed outputs produce safe error codes. Requests retry within the same model. The RAG database claim prevents concurrent duplicate indexing of one video. Failed or interrupted retries can repeat already billed Cloudflare batches.

### Manual verification

With authorization and real credentials, run `python -m scripts.check_rag` after confirming the database target. It checks pgvector and makes a small document and query embedding call. `python -m scripts.benchmark_rag --live` runs a synthetic retrieval check using only Cloudflare. It reports expected-passage rank for English, Hindi, English-to-Hindi and Hinglish-to-Hindi questions plus Hits@1 and mean reciprocal rank. Use actual representative videos and a reviewed baseline before drawing conclusions about retrieval accuracy.

After enabling chat, prepare a video with a saved transcript. Ask a specific question and a follow-up, compare expanded excerpts against the source, try an unrelated question, and reopen the same video to confirm the index is reused. If verifying transcription separately, choose a video with confirmed missing native captions and verify that a subsequent summary, quiz or preparation uses the saved transcript. Live tests can consume credits.

For deployment commands, see [Hosting FocusTube](DEPLOYMENT_GUIDE.md). For a record of automated checks and outstanding live validation, see [RAG status](RAG_STATUS.md).

## What the loading indicators mean

Generating AI notes/summary now shows a rotating indicator and two steps: **Getting video transcript**, then **Creating summary and quiz**. The transcript gets a checkmark only when the backend has saved it. If the transcript was already saved, the first step can complete immediately. Summary and quiz are produced together, so there is no separate invented quiz-generation stage. The finished generation opens the existing study material view.

These labels follow a read-only backend progress endpoint while generation is running. No percentages are guessed. Full transcripts are saved even before successful AI generation so retries can reuse them. This does not automatically prepare chat embeddings. Chat preparation and question submission also display rotating indicators; the question label covers finding evidence and writing the answer, without pretending to know a more detailed provider stage. Animations respect reduced-motion settings.
