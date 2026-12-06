# Hosting FocusTube

The React frontend runs on Vercel. FastAPI runs separately at `https://focustube-api.onrender.com`. PostgreSQL and provider credentials belong only to the backend.

## Vercel configuration

The repository-root `vercel.json` configures:

| Setting | Value |
| --- | --- |
| Framework | Vite |
| Install | `npm ci` |
| Build | `npm run build` |
| Output | `frontend/dist` |
| API forwarding | `/api/*` to the existing Render service |
| Frontend routes | Fallback to `/index.html` |

In the existing project's Settings → Build and Deployment, leave Root Directory empty for the repository root, choose Vite and use Node.js 22.x. Clear conflicting dashboard overrides. The config uses the existing Render URL directly; a Vercel `BACKEND_URL` variable is not used. Change the rewrite destination and redeploy if the backend host changes.

Use the production branch selected in Vercel's Git settings. Deploy the intended new commit rather than redeploying an older revision. Keep existing domains and secrets unless intentionally changing the deployment.

## Backend and login

Render's `FRONTEND_ORIGIN` must exactly match the production frontend origin, without a trailing slash. Set `COOKIE_SECURE=true` for HTTPS. Keep database/provider settings and the auth secret on Render.

Google OAuth's authorized redirect URI must be:

```text
https://YOUR-FRONTEND-HOST/api/auth/callback/google
```

When retaining the same frontend domain, its existing origin and callback settings can stay. Login and API calls go through the frontend host so application cookies remain same-origin. Preview URLs need deliberate origin/OAuth configuration before authenticated testing.

API proxying precedes the SPA fallback and API responses use `Cache-Control: no-store`. Allow long AI requests within the host's supported proxy timeout. Cold backend starts may exceed the browser's ten-second session timeout; retry after the backend wakes. Never put secrets in browser-visible `VITE_` variables.

## Render backend build and RAG rollout

On the native Python service use `backend` as Root Directory. With uv available in the build environment, use:

```sh
uv sync --locked --no-dev && uv run --no-sync python -m scripts.setup_tokenizer
```

```sh
uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --no-access-log
```

The build includes only the pinned Qwen tokenizer, around 11 MB on disk, and the tokenizer runtime. Build-time installation keeps the asset available after Render Free spin-downs and redeploys. Cloudflare hosts Qwen inference, and optional Apify hosts Whisper. Cold starts and long, request-bound preparation can still approach hosting and proxy deadlines. Render Free resource usage under load remains to be measured. [Render Free service limits](https://render.com/docs/free)

Leave `RAG_ENABLED=false` while preparing the release. Set `CLOUDFLARE_ACCOUNT_ID` and a Workers AI `CLOUDFLARE_API_TOKEN` on Render. Confirm the existing FastAPI database target, then apply the approved migrations separately from the build. Include `0004` before enabling `APIFY_API_TOKEN` and `0005` before rolling out Qwen. Check the database revision, schema and `/api/health/ready`. Enable RAG after checking the Cloudflare connection and a cached video. Check authenticated chat through the Vercel frontend. Videos with incompatible embedding indexes rebuild on demand. [Rollout and rollback](RAG_GUIDE.md#configuration-and-rollout)

Set `RAG_HYBRID_SEARCH_ENABLED=false` during rollout until `0006` is verified. The BM25 migration requires Neon PostgreSQL 16+ with `lakebase_text`; it builds a stored lexical index from existing text. Compatible video indexes can be reused without provider calls. BM25 runs on Neon and RRF merges small ranked lists on Render, so there is no additional service or model bundle for Render Free. Measure latency and hosted capacity separately. For rollback, set the hybrid flag to `false` on Render and redeploy with `0006` applied. [Hybrid setup and maintenance](RAG_GUIDE.md#configuration-and-rollout)

Leave `RAG_RERANK_ENABLED=false` until you want to test reranking. For that deployment, append `--reranker` to the build's `scripts.setup_tokenizer` command and use the existing Workers AI token. The build caches tokenizer data and Cloudflare runs inference. Set `RAG_RERANK_ENABLED=true`, deploy, then check the rerank event and source excerpts on a prepared video. To roll back, set it to `false` and redeploy. Revision `0006` and existing indexes are sufficient for both modes. [Reranking setup and rollback](RAG_GUIDE.md#enable-or-roll-back-reranking)

## Verification

From the repository root:

```powershell
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run test
npm.cmd run build
node frontend/scripts/check-vercel.mjs
node frontend/scripts/check-proxy.mjs
```

Local checks cover build output, deployment settings, assets and forwarding behavior with a mock backend. They do not establish hosted OAuth, live provider behavior or browser playback. After Vercel is Ready, check frontend `/api/health`, Google login/logout, a refreshed course deep link, the brand favicon, notes, playback progress and AI resources.

`npm.cmd run start` is local Vite preview, not a production server. Render needs no code redeployment when only frontend files change. Never reset or recreate the database as part of frontend deployment.

If a deployment fails, use Vercel's earlier deployment/rollback controls and fix the frontend configuration. Preserve backend data and existing secrets.

References: [Vercel configuration](https://vercel.com/docs/project-configuration/vercel-json), [Vite on Vercel](https://vercel.com/docs/frameworks/frontend/vite).
