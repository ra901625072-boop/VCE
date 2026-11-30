# Migration Plan: Render (`vce-pali-backend`) -> Railway + MongoDB Atlas M0

**Status**: Proposed Plan — **Locked: Backend-Only on Railway Free Plan** (Ready for Execution via `railway_mcp`)  
**Scope**: Move **only** the FastAPI backend API (`vce-pali-api`) from Render (`render.yaml`) to **Railway Free Plan** (`asia-southeast1-eqsg3a` Singapore) using Railway's free `*.up.railway.app` domain, connected to **MongoDB Atlas M0** (`cluster0.rqvnnem.mongodb.net`), while keeping the React SPA and APK binary hosting on Vercel (`https://vce-xi.vercel.app`).

---

## 1. Verified Pre-Migration Baseline (Evidence)

| Component | Current Verified State | Evidence |
| :--- | :--- | :--- |
| **Railway Account & Workspace** | `@ra901625072-boop` (`Akshaysinh Rajput's Projects`, ID `21d86152-9613-441d-86d7-0c93725fdd8b`), 2 existing projects (`famdoc-backend`, `hermes-agent`), no VCE project yet | Verified via `railway_mcp` (`whoami`, `list-workspaces`, `list-projects`) |
| **GitHub Repository** | `https://github.com/ra901625072-boop/VCE.git` (`main` branch) | `git remote -v` |
| **Render Service** | Web service `vce-pali-backend`, `singapore` region, Free plan, `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, health check `/api/health` | `render.yaml:5-14` |
| **MongoDB Atlas M0** | Connected to `cluster0.rqvnnem.mongodb.net` (`vce` DB, MongoDB `8.0.39`, `58.94 ms` warm ping, `0` collections initialized yet) | Live Atlas probe + `.env:17-21` |
| **Frontend Proxy (Vercel)** | Rewrites `/api/:path*` and `/download/:path*` to `https://vce-pali-backend.onrender.com/...`; SPA code calls relative `/api/...` on `window.location.origin` | `vercel.json:6-27`, `frontend/vercel.json:6-27`, `frontend/src/api/client.ts:39-42` |
| **Android App** | WebView loads `DEFAULT_SERVER_URL = "https://vce-xi.vercel.app"` (already routed through Vercel); `DEFAULT_BACKEND_URL` points to `vce-pali-backend.onrender.com` with 12s HTTP timeout | `android/app/src/main/java/com/vcegujarat/app/NetworkUtils.kt:17-18,65-66` |
| **Python Runtime & Deps** | Python 3.12 (`render.yaml:17`), dependencies in `requirements.txt` (`fastapi`, `uvicorn[standard]`, `pymongo`, `dnspython`, `openpyxl`, `reportlab`, etc.) | `requirements.txt:1-15` |

---

## 2. Target Architecture & Region Placement

```mermaid
flowchart LR
    Web["Vercel Frontend SPA<br/>vce-xi.vercel.app"] -->|"/api/* & /download/*<br/>Vercel Rewrite"| Rwy["Railway Backend Service<br/>vce-pali-api (asia-southeast1-eqsg3a)<br/>FastAPI + Uvicorn + Railpack"]
    Apk["Android App<br/>WebView -> vce-xi.vercel.app"] --> Web
    Rwy -->|"TLS + SCRAM-SHA-256<br/>maxPoolSize=10 (~59ms)"| Atlas["MongoDB Atlas M0<br/>cluster0.rqvnnem.mongodb.net<br/>(vce database)"]
    GHA["GitHub Actions<br/>mongo-backup.yml (Daily 02:00 IST)"] -->|"mongodump --gzip"| Atlas
```

### Key Platform Choices & Free Plan Guardrails
- **Backend-Only Hosting (`SERVE_FRONTEND=false`, free `*.up.railway.app` domain)**:
  - React SPA (`frontend/dist`) and APK static downloads (`/download/apk`, `/api/download/apk`) remain on **Vercel** (`vercel.json:12-18`), keeping build time, memory, and bandwidth off Railway.
  - Database remains external on **MongoDB Atlas M0** (`$0/month`), avoiding any Railway DB compute/volume charges.
- **Railway Free Plan ($0/month) Architecture**:
  - Per Railway's Free Plan documentation (`docs.railway.com/pricing/free-plan`), the Free tier provides **`$1/month` of resource usage** (no credit card; builds are free; active usage bills `$20/vCPU-month`, `$10/GB-month` RAM, `$0.05/GB` egress — all workspace projects including `famdoc-backend` and `hermes-agent` share this allowance, and new accounts transition after their 30-day `$5` Trial).
  - Enable **Serverless (`sleepApplication: true`)**: Automatically sleeps `vce-pali-api` during idle periods (e.g. nights/weekends) so usage stays well inside the `$1/month` Free credit. *Trade-off*: First request after idle wakes the container (~2–5s including FastAPI + Atlas TLS connect), which fits comfortably inside Android `NetworkUtils.kt:65-66`'s `12,000 ms` timeout.
  - Cap resource footprint to **1 replica** in **Singapore Metal (`asia-southeast1-eqsg3a`)** with `limits: {"memoryGB": 0.5, "vCPUs": 0.5}` to prevent memory spikes from draining the `$1/month` quota.
- **Builder `RAILPACK` (No `railway.toml` required)**: Directly managed via `railway_mcp` `update-service` (note `update-service.json` flags `railwayConfigFile` as deprecated for new services). Builds Python 3.12 from `requirements.txt` without needing Node.js.
- **Port Binding**: Do **not** hardcode `PORT` in Railway variables; Railway injects `$PORT` dynamically into `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`.
- **MongoDB Egress Security**: Railway Free Plan uses dynamic outbound IPs. Ensure MongoDB Atlas Network Access permits connections with strong SCRAM-SHA-256 credentials + TLS.

---

## 3. Code & Configuration Changes Required

| File | Required Change | Risk | Timing |
| :--- | :--- | :---: | :--- |
| `vercel.json:9,21` & `frontend/vercel.json:9,21` | Replace `https://vce-pali-backend.onrender.com` with `https://<railway-domain>.up.railway.app` in `/api/:path*` and `/download/:path*` rewrites | Low | Phase 6 (Cutover) |
| `backend/core/config.py:46` | Update default `BACKEND_URL` from `https://vce-pali-backend.onrender.com` to Railway URL | Low | Phase 6 |
| `android/.../NetworkUtils.kt:18` | Update `DEFAULT_BACKEND_URL` constant to Railway URL (note `DEFAULT_SERVER_URL` already points to Vercel, so existing APKs continue working immediately via Vercel rewrite) | Low | Post-cutover APK refresh |
| `docs/DEPLOYMENT.md` & `scripts/migrate_live_to_supabase.py:10` | Update documented backend URL and legacy migration helper URL | Low | Phase 6 |
| `render.yaml` | Retain untouched as warm standby during 7-day soak; remove or archive afterward | None | Phase 7 (Decommission) |

*Note*: `frontend/src/api/client.ts` uses `window.location.origin` relative `/api/...` paths and requires **zero** frontend code changes. `.github/workflows/mongo-backup.yml` runs directly against `MONGODB_URI` on GitHub Actions and is completely unaffected by moving Render -> Railway.

---

## 4. Detailed Execution Plan (Using `railway_mcp`)

### Phase 1: Provision Empty Railway Project & Service
1. **`create-project`**:
   - `workspaceId`: `"21d86152-9613-441d-86d7-0c93725fdd8b"`
   - `name`: `"vce-pali"`
   - `defaultEnvironmentName`: `"production"`
   - `description`: `"VCE Pali e-Gram Backend API (FastAPI + MongoDB Atlas M0)"`
   - `prDeploys`: `false`
2. **`create-service`** (empty service first so secrets and start/health commands are configured before the first GitHub build):
   - `projectId`: `<new_project_id>`
   - `environmentId`: `<production_env_id>`
   - `name`: `"vce-pali-api"`
   - *Tip*: Avoid deploying before setting `MONGODB_URI` and `SECRET_KEY`, because FastAPI `lifespan()` calls `init_db()` on boot (`backend/main.py:29-31`) and will fail healthcheck if `MONGODB_URI` is missing.

### Phase 2: Pre-Cutover MongoDB Atlas Readiness (Before Railway Boot)
1. Rotate `SECRET_KEY` and `DEFAULT_OPERATOR_PASS` (must pass `Settings.security_audit()` in `backend/core/config.py:49-81`).
2. Confirm MongoDB Atlas cluster `cluster0.rqvnnem.mongodb.net` (`vce` DB) is initialized and seeded/migrated:
   - Empty start: run `python -c "from backend.database.mongo_schema import init_mongo; init_mongo()"`
   - With existing SQLite/Postgres data: run `python scripts/etl_sql_to_mongo.py --source <sqlite|postgres>` + `python scripts/validate_mongo_migration.py`.
3. Verify local `python scripts/cutover_preflight.py --mode live --target-db vce` returns `"ready_for_cutover": true`.

### Phase 3: Configure Environment Variables & Service Settings (`railway_mcp`)
1. **`set-variables`** (`projectId`, `environmentId`, `serviceId`, `skipDeploys: true`):
   - `APP_NAME`: `"VCE Pali — e-Gram Seva & Financial Ledger"`
   - `APP_ENV`: `"production"`
   - `DEBUG`: `"false"`
   - `HOST`: `"0.0.0.0"`
   - `PYTHON_VERSION`: `"3.12.0"`
   - `TIMEZONE`: `"Asia/Kolkata"`
   - `CURRENCY_SYMBOL`: `"₹"`
   - `SERVE_FRONTEND`: `"false"`
   - `FRONTEND_URL`: `"https://vce-xi.vercel.app"`
   - `CORS_ORIGINS`: `"https://vce-xi.vercel.app,http://localhost:5173,http://127.0.0.1:5173"`
   - `REQUIRE_AUTH`: `"true"`
   - `SECRET_KEY`: `"<rotated-48-char-secret>"`
   - `DEFAULT_OPERATOR_ID`: `"akrajput2005"`
   - `DEFAULT_OPERATOR_PASS`: `"<rotated-strong-password>"`
   - `DB_BACKEND`: `"mongodb"`
   - `MONGODB_URI`: `"<atlas-srv-uri>"`
   - `MONGODB_DB_NAME`: `"vce"`
   - `MONGODB_MAX_POOL_SIZE`: `"10"`
2. **`update-service`** (`projectId`, `environmentId`, `serviceId`):
   - `builder`: `"RAILPACK"`
   - `buildCommand`: `"pip install -r requirements.txt"`
   - `startCommand`: `"uvicorn backend.main:app --host 0.0.0.0 --port $PORT"`
   - `healthcheckPath`: `"/api/health"`
   - `healthcheckTimeout`: `60`
   - `limits`: `{"memoryGB": 0.5, "vCPUs": 0.5}`
   - `regions`: `{"asia-southeast1-eqsg3a": {"numReplicas": 1}}`
   - `restartPolicyType`: `"ON_FAILURE"`
   - `restartPolicyMaxRetries`: `5`
   - `overlapSeconds`: `10`
   - `drainingSeconds`: `15`
   - `sleepApplication`: `true` *(Serverless App-Sleeping enabled for Railway Free Plan `$1/month` budget)*

### Phase 4: Generate Public Domain, Connect Repo & Deploy (`railway_mcp`)
1. **`generate-domain`**: Generate `<service>-production.up.railway.app` (save hostname).
2. **`set-variables`** (`skipDeploys: true`): Set `BACKEND_URL` = `"https://<generated-railway-domain>"`.
3. **`connect-service-source`**:
   - `projectId`, `serviceId`, `repo`: `"ra901625072-boop/VCE"`, `branch`: `"main"`.
   - Triggers immediate Railpack build and deployment.
4. Monitor build & startup using `list-deployments`, `get-status`, and `get-logs` (and `get-deployment-diagnosis` if a build/healthcheck error occurs).

### Phase 5: Parallel Smoke Verification (Zero User Impact)
Before changing Vercel rewrites:
1. Hit `GET https://<railway-domain>/api/health` -> expect HTTP `200`, `"database": "mongodb"`, `"db_connected": true`, `"db_latency_ms" < 100`.
2. Verify `GET https://<railway-domain>/docs` returns `404` (because `APP_ENV=production` and `DEBUG=false` disables Swagger in `backend/main.py:36-45`).
3. Test `POST /api/auth/login`, `GET /api/dashboard`, and `GET /api/vce/rojmel` using the Bearer token directly against `https://<railway-domain>`.
4. Verify `/api/apk/info` and `/download/apk` (`backend/main.py:100-152`) work if an `.apk` binary is committed in the repo (`apk/VCE_Pali.apk` or `frontend/public/apk/VCE_Pali.apk`).

### Phase 6: Cutover Traffic (Vercel Proxy + Repo URL Sync)
1. Update `vercel.json:9,21` and `frontend/vercel.json:9,21` destination URLs from `https://vce-pali-backend.onrender.com` to `https://<railway-domain>`.
2. Update `backend/core/config.py:46` (`BACKEND_URL`), `android/.../NetworkUtils.kt:18`, and `docs/DEPLOYMENT.md`.
3. Push to `main` -> Vercel rebuilds & switches edge proxy in ~30 seconds; Railway auto-deploys latest `main` cleanly with `overlapSeconds: 10`.
4. Verify end-to-end through `https://vce-xi.vercel.app/api/health`, web login, dashboard charts, payments, and Android WebView app.

### Phase 7: Monitoring & Render Decommission
1. Inspect Railway telemetry via `railway_mcp`: `http-error-rate`, `http-response-time`, `get-service-metrics`, and optionally configure alerts (`create-monitor`).
2. Keep Render web service `vce-pali-backend` intact (without deleting it) for **48 hours to 7 days** as an instant warm fallback (since both Render and Railway point to the **same** MongoDB Atlas M0 `vce` database, switching back requires only reverting Vercel's rewrite URL!).
3. Once stable for 7 days, disable/delete the Render web service and remove/archive `render.yaml` if no longer needed.

---

## 5. Rollback Plan (< 1 Minute)

Because both Render and Railway share the single external **MongoDB Atlas M0** database (`vce`), **there is zero database split-brain**:
- **Rollback Trigger**: HTTP 5xx > 1%, `/api/health` failing, latency spikes > 1s, or login/proxy issues after cutover.
- **Rollback Steps**:
  1. Revert the `vercel.json` and `frontend/vercel.json` rewrite URLs back to `https://vce-pali-backend.onrender.com` (or promote the previous Vercel deployment in Vercel Dashboard in 1 click).
  2. Confirm Render `vce-pali-backend` has matching `DB_BACKEND=mongodb` + `MONGODB_URI` + rotated `SECRET_KEY`.
  3. Traffic immediately routes back to Render with zero data loss.

---

## 6. Locked Scope & Remaining Confirmations Before Executing

- **Locked Choices**:
  - **Scope**: Backend API only on Railway (`vce-pali-api`, `SERVE_FRONTEND=false`); React SPA & `/download/apk` stay on Vercel (`https://vce-xi.vercel.app`), DB stays on MongoDB Atlas M0.
  - **Plan & Domain**: Railway Free Plan (`sleepApplication: true`, `0.5 vCPU` / `0.5 GB RAM` cap, free `*.up.railway.app` domain).
- **Reply `"deploy"` (or confirm these 2 items) to execute via `railway_mcp`**:
  1. Should I initialize Atlas `vce` (`init_mongo()`) as a fresh empty DB, or also migrate existing rows from SQLite (`database/vce.db`) / Supabase Postgres (`DATABASE_URL`)?
  2. Should I generate a fresh rotated `SECRET_KEY` and set `DEFAULT_OPERATOR_PASS` in Railway (keeping your current login password or setting a new one)?
