# VCE Pali — Cloud Deployment & Operations Guide
## Frontend on Vercel + Backend on Railway + MongoDB Atlas M0

This repository runs a decoupled 3-tier free-tier stack:
- **Frontend & APK**: Hosted on [Vercel](https://vercel.com) using `vercel.json` / `frontend/vercel.json`.
- **Backend API**: Hosted on [Railway](https://railway.com) (`vce-pali` / `vce-pali-api`, Singapore `asia-southeast1-eqsg3a`, Railpack Python builder).
- **Database**: Hosted externally on **MongoDB Atlas M0** (`$jsonSchema` validators + indexes initialized via `backend/database/mongo_schema.py`).

---

## Part 1: Backend on Railway (Free Plan)

Railway deploys directly from the GitHub `main` branch using Railpack (`requirements.txt`):

- **Region**: `asia-southeast1-eqsg3a` (Singapore Metal, colocated with Atlas M0)
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`
- **Healthcheck Path**: `/api/health` (timeout `60s`)
- **Free Plan Optimization**:
  - `sleepApplication: true` (Serverless App-Sleeping during idle periods)
  - `SERVE_FRONTEND=false` (Frontend assets and `/download/apk` stay on Vercel)
  - Resource cap: `0.5 vCPU`, `0.5 GB RAM`, `1` replica
- **Required Railway Environment Variables**:
  - `APP_ENV=production`, `DEBUG=false`, `HOST=0.0.0.0`, `PYTHON_VERSION=3.12.0`
  - `SECRET_KEY` (256-bit random key), `DEFAULT_OPERATOR_ID`, `DEFAULT_OPERATOR_PASS`, `REQUIRE_AUTH=true`
  - `DB_BACKEND=mongodb`, `MONGODB_URI`, `MONGODB_DB_NAME=vce`, `MONGODB_MAX_POOL_SIZE=10`
  - `BACKEND_URL=https://vce-pali-api-production.up.railway.app`, `FRONTEND_URL=https://vce-xi.vercel.app`, `CORS_ORIGINS=https://vce-xi.vercel.app`

Verify deployment by opening:
```text
https://vce-pali-api-production.up.railway.app/api/health
```
Expected response:
```json
{"status":"ok","app":"VCE Pali — e-Gram Seva & Financial Ledger","version":"2.0.0","env":"production","database":"mongodb","db_connected":true,"db_latency_ms":62.15}
```

---

## Part 2: Frontend on Vercel (Edge Reverse Proxy)

Vercel serves the React SPA (`frontend/dist`) and APK downloads (`vercel.json`) while proxying `/api/*` calls transparently to Railway:
- Requests to `https://vce-xi.vercel.app/api/*` rewrite to `https://vce-pali-api-production.up.railway.app/api/*`.
- Requests to `/download/apk` and `/api/download/apk` serve `/apk/VCE_Pali.apk` directly from Vercel's edge CDN.
- Zero CORS issues in the browser since the SPA calls relative `/api/...` routes.

---

## Part 3: Automated Daily Backups (Atlas M0)

Because MongoDB Atlas M0 does not include built-in cloud snapshots, `.github/workflows/mongo-backup.yml` runs `mongodump --gzip` daily at `20:30 UTC` (`02:00 IST`) with 30-day artifact retention. Add `MONGODB_URI` (and optional `BACKUP_PASSPHRASE`) to your GitHub Repository Secrets.

For manual local backups:
```powershell
python scripts/backup_database.py --backend mongodb --keep 30
```

---

## Part 4: Local Development Run

To test locally on Windows:
```cmd
run.bat
```
Or directly with Python:
```powershell
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```
Open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.
