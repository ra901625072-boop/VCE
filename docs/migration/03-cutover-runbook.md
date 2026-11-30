# VCE Pali — MongoDB Atlas M0 Staging & Production Cutover Runbook

This runbook governs Milestone 5 cutover from PostgreSQL/SQLite to **MongoDB Atlas M0** (`ap-southeast-1` Singapore), following the locked-in architecture in [02-migration-plan.md](02-migration-plan.md).

---

## 1. Credential Rotation & Production Hardening (Pre-Cutover T-24h)

Before connecting production Atlas M0 or flipping Render traffic:

1. **Generate fresh cryptographic secrets** (PowerShell / Python):
   ```powershell
   python -c "import secrets; print('SECRET_KEY=' + secrets.token_urlsafe(48))"
   ```
2. **Rotate operator password**:
   - Choose a new strong password (>= 12 chars) for `akrajput2005` (`DEFAULT_OPERATOR_PASS`).
   - Do **not** reuse previously committed dev passwords or keys checked by `Settings.security_audit()`.
3. **Rotate Supabase PostgreSQL password** (warm 7-day fallback) in Supabase Dashboard before decommissioning.
4. **Update Render Web Service Environment Variables** (`vce-pali-backend` in Singapore):
   - `APP_ENV=production`
   - `DEBUG=false`
   - `SECRET_KEY=<newly generated 48-char key>`
   - `DEFAULT_OPERATOR_ID=akrajput2005`
   - `DEFAULT_OPERATOR_PASS=<newly rotated strong password>`
   - `REQUIRE_AUTH=true`
   - `DB_BACKEND=mongodb`
   - `MONGODB_URI=mongodb+srv://<app_user>:<url_encoded_pw>@<cluster>.mongodb.net/?retryWrites=true&w=majority&appName=VCE`
   - `MONGODB_DB_NAME=vce`
   - `MONGODB_MAX_POOL_SIZE=10`
5. **Configure GitHub Repository Secrets** (for [.github/workflows/mongo-backup.yml](../../.github/workflows/mongo-backup.yml)):
   - `MONGODB_URI`: same Atlas M0 connection string (`readWrite` or `read` user on `vce`).
   - `BACKUP_PASSPHRASE` (recommended): AES-256 GPG passphrase to encrypt uploaded backup artifacts.

---

## 2. MongoDB Atlas M0 Provisioning Checklist

- **Tier & Region**: Atlas **M0 Free Tier** in **AWS `ap-southeast-1` (Singapore)** (co-located with Render Singapore).
- **Database User**: SCRAM-SHA-256 authentication with least-privilege `readWrite` role on database `vce` only.
- **Network Access**: Add static Render IPs if on paid tier, or `0.0.0.0/0` paired with 32-char SCRAM-SHA-256 credentials + TLS 1.2+ if using Render Free Tier dynamic egress.
- **M0 Alerts**: Configure Atlas alerts for Connections > **400** (80% of 500 ceiling), Logical/Data Storage > **350 MB** (70% of 512 MB cap), and Slow Queries > **200 ms**.

---

## 3. Staging Shadow Dry-Run (T-24h to T-1h)

Run against a staging MongoDB database (never `vce` prod) to confirm zero-paise drift and index readiness:

```powershell
# 1. Verify code & local test suite (52+ tests)
python scripts/verify_project.py
pytest -v tests/

# 2. Initialize target schema, $jsonSchema validators, indexes & counters
python -c "from backend.database.mongo_schema import init_mongo; init_mongo()"

# 3. Run ETL dry-run -> shadow DB -> full parity validation
python scripts/etl_sql_to_mongo.py --source postgres --target-db vce_staging
python scripts/validate_mongo_migration.py --source postgres --target-db vce_staging --json-out database/backups/staging_validation.json

# 4. Run Go/No-Go preflight and load benchmark
python scripts/cutover_preflight.py --mode shadow --source sqlite
python scripts/benchmark_mongo_vs_sql.py --scale staging --target-db vce_benchmark
```

---

## 4. Cutover Window Runbook (Off-Hours, ~30–45 Minutes)

1. **Freeze Writes**: Pause Render web service / enable maintenance mode so no writes enter Supabase PostgreSQL during extract.
2. **Pre-Cutover SQL Backup**:
   ```powershell
   pg_dump "$DATABASE_URL" -Fc -f "database/backups/pre_cutover_pg.dump"
   ```
3. **Production ETL**:
   ```powershell
   python scripts/etl_sql_to_mongo.py --source postgres --target-db vce
   ```
   Confirm `quarantined_count == 0` and exit code `0`.
4. **Full Reconciliation & Invariant Check**:
   ```powershell
   python scripts/validate_mongo_migration.py --source postgres --target-db vce --skip-parity --json-out database/backups/prod_validation.json
   ```
5. **Run Live Preflight Gate**:
   ```powershell
   python scripts/cutover_preflight.py --mode live --target-db vce
   ```
6. **Go / No-Go Sign-Off (ALL must be GREEN)**:
   - [ ] `quarantined_count == 0` and 18/18 collection document counts match SQL 100%.
   - [ ] All financial checksums (`work`, `payments`, `expenses`, `portal_wallets`, `dept_work_orders`, `panchayat_remittances`, `work.receivedAmount`) show `0` paise delta.
   - [ ] `APP_ENV=production` security audit passes with rotated `SECRET_KEY`, rotated `DEFAULT_OPERATOR_PASS`, and `REQUIRE_AUTH=true`.
   - [ ] `GET /api/health` returns `{"status": "ok", "database": "mongodb"}` with ping `< 100 ms`.
   - [ ] Authenticated smoke test (`POST /api/auth/login` -> `GET /api/dashboard` -> `GET /api/vce/rojmel` -> create+delete test note/work) succeeds from web frontend and Android APK.
7. **Flip Traffic Live**: Enable Render service with `DB_BACKEND=mongodb` and monitor Render logs + Atlas metrics for 30 minutes.
8. **Trigger First Production Backup**: Manually dispatch **Daily MongoDB Atlas M0 Backup** workflow (`.github/workflows/mongo-backup.yml`) or run:
   ```powershell
   python scripts/backup_database.py --backend mongodb --keep 30
   ```

---

## 5. Rollback Triggers & `< 5 Minute` Recovery

- **Immediate Rollback Triggers**:
  - Any financial checksum or `receivedAmount` drift > `0` paise
  - API 5xx rate > 1% in the first 30 minutes
  - Broken `/api/auth/login`, Balance Sheet, or Daily Rojmel endpoints
- **Procedure** (before real post-cutover writes accrue — Point of No Return = first real operator mutation on MongoDB):
  1. In Render Dashboard, set `DB_BACKEND=postgres` (leaving `DATABASE_URL` connected to Supabase).
  2. Restart/redeploy Render service (`< 3 min`).
  3. Keep Supabase PostgreSQL untouched as a warm read-only/standby fallback for **7 days**.

---

## 6. Ongoing Operations & Monthly Restore Drill

- Daily `mongodump --gzip` executes automatically at `20:30 UTC` (`02:00 IST`) via GitHub Actions with 30-day artifact retention (plus local `scripts/backup_database.py`).
- Once per month, download the latest `.gz` (or `.gz.gpg` and decrypt via `gpg -d`) archive and verify recovery into a temporary test database:
  ```powershell
  mongorestore --uri="$TEST_MONGODB_URI" --archive=vce_YYYY-MM-DD_HH-MM-SS.gz --gzip --nsFrom="vce.*" --nsTo="vce_restore_drill.*"
  ```
