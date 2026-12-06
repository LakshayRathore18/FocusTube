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
    D --> L[PostgreSQL generates search terms and updates the BM25 index from chunk text]
```

RAG first checks its own saved transcript, then the shared AI transcript cache. Summary and quiz generation check the same caches in the opposite order. On a miss, Supadata requests native captions. Apify Whisper can transcribe eligible videos when native captions are unavailable. See the [transcript policy](ARCHITECTURE.md#transcript-extraction).

The pinned Qwen tokenizer measures each passage. The splitter works down from paragraph breaks to sentence endings, whitespace and token offsets, including Hindi danda punctuation. It prefers natural boundaries near the token budget, verifies the final slice and preserves the original character offsets. The initial settings are **512 tokens with up to 64 tokens of overlap inside the budget**. Short transcripts use one chunk. Very long sentences or unbroken text split safely, and the splitter can shorten overlap to maintain forward progress.

Cloudflare Workers AI embeds every passage independently with **Qwen3-Embedding-0.6B**. Each normalized vector has **1,024 values**. The tokenizer is the only Qwen asset installed on the backend. The full transcript is indexed. The summary/quiz path still sends its first 20,000 characters to Gemini.

## Part two: answering your question

```mermaid
sequenceDiagram
    participant You
    participant API as FastAPI
    participant DB as Neon / pgvector / lakebase_text
    participant CF as Cloudflare Qwen3
    participant CE as Cloudflare BGE reranker
    participant AI as Gemini
    You->>API: Question + recent conversation
    API->>API: Verify login, ownership and request allowance
    API->>AI: Resolve follow-up wording if needed
    API->>CF: Embed the standalone question with a retrieval instruction
    CF-->>API: Query vector
    API->>DB: Find up to 20 exact cosine candidates in the ready document
    API->>DB: Find up to 20 BM25 matches in the same document
    DB-->>API: Ranked candidates with source offsets
    API->>API: Fuse dense and BM25 ranks with RRF
    opt Reranking enabled and both retrievers matched
        API->>CE: Standalone question + up to 15 token-budgeted passages
        CE-->>API: Input indexes and relevance scores
        API->>API: Sort by score or keep RRF order on failure
    end
    API->>API: Keep up to six original passages
    API->>AI: Answer using only these passages
    AI-->>API: Answer, evidence flag and source IDs
    API->>API: Validate source IDs and build citations
    API-->>You: Answer + expandable transcript excerpts
```

For “Why did it fail?”, a short rewriting step may use the recent conversation to identify what “it” means. If rewriting fails, the system searches with the original question. History helps interpret your question; it is never treated as transcript evidence.

The rewrite prompt resolves references in follow-up questions and may clarify mixed-language wording. It has no translation instruction, and the first question in a conversation goes through as entered. The reranker uses the same standalone question as dense retrieval and adds no Gemini call. BM25 also receives the original wording when it differs.

**Dense retrieval** compares Qwen vectors by exact cosine distance. A smaller distance means the embedding directions are closer. It can match a paraphrase or a question in another language, but similar concepts can crowd out a rare abbreviation, version number, or code identifier. Each query searches one video's chunks, so exact scoring keeps the baseline simple and avoids approximate index tuning. Keeping pgvector and lexical search in PostgreSQL uses one data store and one publication transaction, including on the current Render Free architecture. Moving vectors to Qdrant would introduce a second service and coordination for the same video scope. [pgvector documentation](https://github.com/pgvector/pgvector)

**Sparse retrieval** uses BM25 to rank passages with matching lexemes. Like TF-IDF it favors rare terms through inverse document frequency (IDF). It also saturates the value of repeated terms (`k1=1.2`) and normalizes for passage length (`b=0.75`). The `lakebase_bm25` index provides native BM25 scores based on index-wide statistics and can push down a top-K scan. PostgreSQL's built-in `ts_rank` uses a different ranking formula. FocusTube prefilters by document before the index candidate cap when the planner uses the BM25 scan. It sorts the native negative scores ascending and accepts only scores below zero. [Neon extension reference](https://neon.com/docs/extensions/lakebase-text)

Document and query terms use `pg_catalog.simple` for case normalization without English stemming. When Gemini rewrites a follow-up, lexical search includes the rewritten question and the original wording to retain exact identifiers without a second model call. The PostgreSQL parser can split punctuation and identifiers. Local PostgreSQL 17.5 with UTF-8 and `en-US` kept `http/2`, `v1.2`, `tls-handshake`, `प्रकाश` and `संश्लेषण`, and split `foo_bar` into `foo` and `bar`. Locale can affect the parser. Lexical matching requires shared terms and does not perform translation, transliteration, stemming or typo correction. Qwen can retrieve by meaning across those differences. [PostgreSQL text-search parsers](https://www.postgresql.org/docs/16/textsearch-parsers.html)

**Hybrid retrieval** uses equal-weight reciprocal rank fusion (RRF). Each list contributes `1 / (60 + rank)` for a chunk it contains, using one-based ranks. Matching IDs share one fused result. Final ties use passage position and then ID. RRF avoids mixing negative BM25 scores with distances on a different scale. Twenty candidates per method give both rankings room to contribute while bounding fusion work. `k=60` limits how strongly small rank differences dominate. Six passages retain the existing Gemini context budget. These are starting settings to evaluate. An empty lexical result or a database error in the lexical savepoint keeps the dense results. [Neon RRF example](https://neon.com/docs/ai/lakebase-search-get-started#fuse-ranks-with-rrf)

**Cross-encoder reranking** reads each query and passage together and assigns a relevance score to the pair. A bi-encoder such as Qwen3 embeds the question and passage separately, so stored passage vectors can be searched by cosine distance. BM25 finds shared terms, including identifiers that semantic search can miss. RRF combines those rankings using their positions and cannot tell whether a passage answers a particular part of the question. The cross-encoder can use the wording of both inputs to distinguish related concepts, such as oxygen release and chemical energy storage.

Reranking after RRF lets the model consider candidates from both search methods in one request while bounding the amount of text, quota and latency. Scoring every stored chunk would repeat inference for every question. The starting shortlist of 15 leaves room to promote evidence from below rank six. Six final passages keep the existing Gemini context budget. Shortlists under two chunks, dense-only runs, and BM25 fallbacks skip the call.

Cloudflare Workers AI already supplies embeddings and account authentication for FocusTube. Its hosted BGE cross-encoder reuses that integration and runs inference off Render Free. Pinecone's BGE-reranker-v2-m3 would add a second provider and operational setup. No head-to-head comparison was run. BAAI lists the base model for Chinese and English. FocusTube's five-query smoke test ranked the expected answer first in four cases and second for the Hinglish gas-release question. The English equivalent ranked the same Hindi answer first. These results cover only five short questions. [BAAI model card](https://huggingface.co/BAAI/bge-reranker-base), [smoke-test results](RAG_STATUS.md#optional-cross-encoder-reranking)

Gemini receives source labels such as `S1` and `S2`. It must return structured data with an answer, whether evidence is sufficient, and the source labels it used. FastAPI rejects unknown labels or an answered result without a citation. Excerpts, titles and URLs are built from server-side records.

## What the database remembers

| Table | What it stores | Why |
| --- | --- | --- |
| `rag_documents` | Full transcript, hash, model/version, preparation status and claim | Reuse work and recover interrupted preparation |
| `rag_chunks` | Ordered passages, source offsets, 1,024-dimensional embeddings and generated search terms | Find transcript evidence by meaning and wording |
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

Course-wide search, personal-note retrieval, saved chats, timestamps, uploads and a worker queue remain outside the current scope. Very long videos may exceed the preparation deadline. Preparation requires the complete transcript.

## Where the implementation lives

| File | Plain-language job |
| --- | --- |
| `backend/app/routers/rag.py` | Receives chat requests, checks access and validates question/history sizes |
| `backend/app/services/rag.py` | Claims preparation, reuses transcripts, publishes indexes, searches and validates citations |
| `backend/app/services/rag_provider.py` | Calls Gemini for rewriting and structured answers |
| `backend/app/services/rag_embeddings.py` | Cloudflare document batching, instructed query embedding and response validation |
| `backend/app/services/rag_chunking.py` | Pinned Qwen tokenizer, overlapping chunks and source offsets |
| `backend/app/services/rag_reranking.py` | Cross-encoder interface, BGE pair limits, result validation and fallback |
| `backend/app/services/rag_cloudflare.py` | Shared Workers AI REST authentication and HTTP client |
| `backend/app/services/transcripts.py` | Supadata native captions and guarded Apify Whisper fallback |
| `backend/app/models.py` | Declares the three RAG tables |
| `backend/migrations/versions/0002_video_rag.py` | Adds those tables and enables pgvector |
| `backend/migrations/versions/0003_variable_embedding_dimensions.py` | Allows mixed vector lengths while preserving stored values |
| `backend/migrations/versions/0004_apify_retry_after.py` | Stores Apify's retry deadline |
| `backend/migrations/versions/0005_qwen_embedding_dimensions.py` | Enforces 1,024 dimensions in Qwen document metadata |
| `backend/migrations/versions/0006_rag_bm25.py` | Generates lexical terms from stored text and builds the BM25 index |
| `frontend/src/components/learning/VideoChat.tsx` | Preparation controls, messages, questions, polling, retries and citations |
| `frontend/src/components/learning/LearningWorkspace.tsx` | Shared resource workspace and video-specific Ask AI tab |
| `frontend/src/lib/use-video-chat.ts` | Reads the backend capability so disabled chat stays hidden |
| `backend/tests/test_rag.py` | Isolated behavior/security tests with mocked providers |
| `frontend/tests/video-chat.test.tsx` | Chat interaction, cancellation and polling tests |
| `backend/scripts/check_rag.py` | Explicit live database/embedding availability check |
| `backend/scripts/verify_rag_postgres.py` | Explicit migration, vector, BM25 and concurrency checks in dedicated test databases |
| `backend/scripts/benchmark_rag.py` | Opt-in comparison of dense, BM25, hybrid and hybrid with reranking |

## Configuration and rollout

Copy the placeholders from `backend/.env.example` into ignored `backend/.env`. Set `CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_API_TOKEN` for an account-scoped Workers AI token. Use Cloudflare's Workers AI token template or assign **Workers AI Read** and **Workers AI Edit** to the custom token. [Cloudflare REST setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)

Gemini needs `GEMINI_API_KEY` for rewriting and answers. Fresh transcripts need `SUPADATA_API_KEY`, with `APIFY_API_TOKEN` optional. Use `RAG_ENABLED=false` during setup. `RAG_CHUNK_SIZE_TOKENS=512` and `RAG_CHUNK_OVERLAP_TOKENS=64` are configurable starting values. Use a size of 4 to 8,176 and overlap from zero to one less than the size. Remove the retired `RAG_EMBEDDING_MODEL` variable from new deployments.

```dotenv
RAG_HYBRID_SEARCH_ENABLED=true
RAG_DENSE_CANDIDATES=20
RAG_BM25_CANDIDATES=20
RAG_RRF_K=60
RAG_RERANK_ENABLED=false
RAG_RERANK_MODEL=@cf/baai/bge-reranker-base
RAG_RERANK_CANDIDATES=15
RAG_RERANK_TIMEOUT_SECONDS=5
```

Hybrid needs PostgreSQL 16+, `lakebase_text` availability, a role permitted to install it and the `lakebase_text` preloaded library. Neon preloads it by default. Check the preflight's available/installed version on the confirmed target. The reported available version for this project was `0.1.3`. A development target without the extension can run dense-only using schema revision `0005` and the hybrid flag off. `0006` fails explicitly if the required extension is unavailable. [Neon extension requirements](https://neon.com/docs/extensions/lakebase-text)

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

Revision `0006` builds `rag_chunks_bm25` over `rag_chunks.search_terms` from saved chunk text. It preserves transcripts, chunk IDs and vectors, so compatible videos require no preparation or provider calls. The generated column rewrites the chunk table and the index build runs in the migration transaction. Schedule the upgrade around writes and verify it on an isolated Neon target first. Leave `0006` in place for application rollback. Set Render's `RAG_HYBRID_SEARCH_ENABLED=false` and redeploy, or set it in `backend/.env` and restart Uvicorn. The next request uses exact dense retrieval with six passages. The migration intentionally disables schema downgrade.

### Enable or roll back reranking

1. From `backend/`, install the pinned BGE tokenizer using the existing Python environment.

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.setup_tokenizer --reranker
   ```

2. Verify hybrid retrieval, then set `RAG_RERANK_ENABLED=true` in `backend/.env` or on Render. Keep `RAG_ENABLED=true` and `RAG_HYBRID_SEARCH_ENABLED=true` for the test. Restart Uvicorn or redeploy Render. Existing prepared videos can be reused with revision `0006`.
3. Ask a question on a prepared video and check that the `rag_operation` event with phase `rerank` reports the model, duration, submitted and truncated candidate counts, and success or fallback reason. Compare the answer's excerpts with the original video transcript.
4. To roll back just reranking, set `RAG_RERANK_ENABLED=false` and restart or redeploy. The next question uses the original top six from RRF, or dense retrieval if lexical search is unavailable.

The shortlist must be between 6 and 15. The timeout is in seconds and must be greater than zero and at most 10. The checked-in model is the supported default. A replacement under the Cloudflare adapter must use the same request/response schema and compatible token budget. A different protocol belongs behind the scoring interface.

### Index maintenance

PostgreSQL derives `search_terms` on insert/update and maintains the BM25 index as rows change. Row visibility follows PostgreSQL MVCC. Corpus statistics are global to the index, even though only one document is retrieved. Neon updates those statistics at index build and vacuum time. Statistics for small buffered batches can lag, including after the first load of an empty database. Scores can change during a transaction when vacuum refreshes the statistics. Revision `0006` fixes the insert autovacuum scale factor at zero so the insert threshold stays independent of the table size. The threshold itself uses the server default. [Neon index maintenance](https://neon.com/docs/extensions/lakebase-text#keep-the-index-accurate)

On the confirmed target, run maintenance as standalone SQL outside a transaction. After a bulk or first load, run `VACUUM (ANALYZE) rag_chunks;` and verify queries. If buffered statistics still lag and need an immediate refresh, schedule `REINDEX INDEX CONCURRENTLY rag_chunks_bm25;`. Reindexing uses existing text and can consume extra storage and I/O. Extension SQL versions and index storage formats are upgraded separately. Verify maintenance and fresh-write ranking on the deployed `0.1.3` setup before enabling hybrid in production. [Neon extension and index upgrades](https://neon.com/docs/extensions/lakebase-text#upgrade-the-extension-and-indexes)

### Workers AI limits and failure behavior

- Model `@cf/qwen/qwen3-embedding-0.6b` has an 8,192-token input window. FocusTube reserves 16 tokens for provider formatting and counts Qwen's instructed query form. Document payloads use `documents`. Query payloads use `queries` plus the instruction "Given a question about an educational video, retrieve transcript passages that answer the question." The native result is a positional matrix. The adapter checks success, row count, shape when supplied, dimensions and finite, nonzero vectors, and preserves row order. The response has no per-row IDs to independently detect a provider-side reorder. [Cloudflare model schema](https://developers.cloudflare.com/workers-ai/models/qwen3-embedding-0.6b/)
- FocusTube sends up to 16 passages per request. The native schema allows 32 inputs. Each attempt has a six-second deadline with at most one retry on transient errors. The adapter honors short `Retry-After` delays up to two seconds. Longer delays return immediately, with the provider wait reflected in the 429 response when valid. The defaults for text embeddings are 3,000 requests per minute, and general REST limits such as 1,200 requests per five minutes may also apply. Other workloads on the account can consume shared capacity. [Workers AI limits](https://developers.cloudflare.com/workers-ai/platform/limits/) and [REST API limits](https://developers.cloudflare.com/fundamentals/api/reference/limits/)
- Workers AI currently lists a shared free allowance of 10,000 Neurons per day. Qwen's listed rate is $0.0118 per million input tokens. Check the account's plan and usage before reindexing many videos. Cloudflare quota and Gemini quota are independent. [Workers AI pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
- Missing or rejected credentials, absent tokenizer files, timeouts, request errors and malformed outputs produce safe error codes. Requests retry within the same model. The RAG database claim prevents concurrent duplicate indexing of one video. Failed or interrupted retries can repeat already billed Cloudflare batches.

For BGE reranking, one Workers AI REST request sends `query`, an array of `contexts` objects with `text`, and `top_k` equal to the submitted count. Cloudflare returns zero-based `id` and numeric `score` records in `result.response`. The adapter requires one finite score per unique input index and sorts with original RRF order as the tie-break. It applies no score threshold. FocusTube caps submissions at 15 because the Cloudflare schema publishes no model-specific maximum for `contexts`. [Cloudflare reranker schema](https://developers.cloudflare.com/workers-ai/models/bge-reranker-base/)

Each pair has a 512-token BGE budget. The adapter reserves space for the full standalone question and the tokenizer's pair special tokens, then shortens any oversized passage to a source-text prefix and rechecks the pair. A query that leaves insufficient space for a usable passage prefix falls back to RRF. The shortened text is used only for scoring. Gemini and citations use the complete original chunks. Evidence near a chunk's end can be absent from the scoring input, so a relevant chunk may rank lower and miss the final six. The `candidates_truncated` log field counts shortened candidates in the attempted request. [BAAI tokenizer configuration](https://huggingface.co/BAAI/bge-reranker-base/resolve/2cfc18c9415c912f9d8155881c133215df768a70/tokenizer_config.json)

The reranker uses one attempt within the configured timeout. Network errors, timeouts, missing configuration or tokenizer, quota and rate limits, provider errors and invalid results keep the original RRF order. Logs omit the question, passage text and credentials. The Workers AI limits page lists 2,000 requests per minute for text classification. Cloudflare publishes a BGE rate of 283 neurons per million input tokens against the shared 10,000-neuron daily free allocation. Measure actual account usage and end-to-end chat latency during rollout. [Workers AI limits](https://developers.cloudflare.com/workers-ai/platform/limits/), [pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/), [error codes](https://developers.cloudflare.com/workers-ai/platform/errors/)

### Manual verification

Run from `backend/` using its virtual environment. Confirm the server before running the isolated verifier. It may create `focustube_rag_test` and `focustube_rag_test_fresh` on that server and migrates only those test databases. The default path seeds `0005` before upgrading when the test database is new or still on `0005`. `--fresh` exercises an empty install on its first run. The verifier uses synthetic vectors and mocked providers.

```powershell
python -m scripts.verify_rag_postgres
python -m scripts.verify_rag_postgres --fresh
```

The optional `python -m scripts.check_rag` checks pgvector and makes a small Cloudflare document and query embedding call.

### Compare retrieval on labeled questions

Use the default isolated test database and install the BGE tokenizer first. The benchmark inserts temporary benchmark documents, refreshes the test index statistics and deletes only its own documents on cleanup. Both commands explicitly opt in to live Cloudflare usage. The four-mode benchmark exercises reranking independently of the application's feature flag.

```powershell
python -m scripts.benchmark_rag --live
python -m scripts.benchmark_rag --live --dataset path/to/reviewed-transcripts.json
```

The built-in cases use synthetic passages with reviewed answer labels for semantic questions, exact identifiers, Hindi, English and Hinglish, including related passages that answer a different question. For real-video evaluation, provide a JSON array of video objects. Each has `passages` containing the ordered text of the prepared chunks and `questions` containing entries with `label`, `query`, optional `rewritten` and `relevance`. The relevance object maps zero-based passage positions (JSON string keys) to integer grades 1 through 3, from relevant to directly answering. Omit positions with grade zero. Supply the actual standalone rewrite only if it was captured or reviewed for that question. The benchmark does not call Gemini. Use transcripts approved for sharing with the configured inference provider, and aim for 50–100 human-labeled questions across representative videos. Label all known relevant chunks to make recall interpretable.

All four modes reuse the same questions, source corpus and labels. Hybrid with reranking uses exactly the same fused order as the hybrid baseline before taking its shortlist. The report includes Hits@1, Recall@6, MRR@6, nDCG@6 for binary or graded judgments, and shortlist recall. It reports truncated candidates as a share of submitted candidates and fallbacks as a share of queries eligible for reranking. Skipped queries are counted separately. Total retrieval latency includes query embedding where used, database query time, fusion and reranking where applied. It excludes indexing, database connection acquisition, Gemini and browser time. Mean timings are shown and p95 is reported starting at 20 samples. Quota estimates use local token counts for Qwen indexing and queries and for the BGE pairs after truncation. The estimates omit provider-side accounting or repeated Qwen attempts. Compare quality by language and examine truncation and fallback rates on real chunk lengths before enabling reranking for general use.

On an approved database, use the SQL editor to verify the revision, index, and deployed parser without provider calls.

```sql
SELECT version_num FROM alembic_version;
SELECT extversion FROM pg_extension WHERE extname = 'lakebase_text';
SELECT indexdef FROM pg_indexes WHERE indexname = 'rag_chunks_bm25';
SELECT alias, token, lexemes
FROM ts_debug('pg_catalog.simple', 'OIDC HTTP/2 tls-handshake foo_bar v1.2 प्रकाश संश्लेषण');
```

After enabling chat, prepare a video with a saved transcript. Ask a specific question and a follow-up, compare expanded excerpts against the source, try an unrelated question, and reopen the same video to confirm the index is reused. If verifying transcription separately, choose a video with confirmed missing native captions and verify that a subsequent summary, quiz or preparation uses the saved transcript. Live tests can consume credits.

For deployment commands, see [Hosting FocusTube](DEPLOYMENT_GUIDE.md). For a record of automated checks and outstanding live validation, see [RAG status](RAG_STATUS.md).

## What the loading indicators mean

Generating AI notes/summary now shows a rotating indicator and two steps: **Getting video transcript**, then **Creating summary and quiz**. The transcript gets a checkmark only when the backend has saved it. If the transcript was already saved, the first step can complete immediately. Summary and quiz are produced together, so there is no separate invented quiz-generation stage. The finished generation opens the existing study material view.

These labels follow a read-only backend progress endpoint while generation is running. No percentages are guessed. Full transcripts are saved even before successful AI generation so retries can reuse them. This does not automatically prepare chat embeddings. Chat preparation and question submission also display rotating indicators; the question label covers finding evidence and writing the answer, without pretending to know a more detailed provider stage. Animations respect reduced-motion settings.
