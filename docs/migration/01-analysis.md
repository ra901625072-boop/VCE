# Phase 0 — VCE Pali Codebase & Database Discovery Analysis

## 0. Project Context & Inferred Parameters

| Field | Value / Inference | Evidence / Status |
| :--- | :--- | :--- |
| **Project** | **VCE Pali — e-Gram Digital Services & Financial Ledger**: Governance service tracking, citizen Udhar khata, prepaid portal wallets, daily cash book (Rojmel), and govt work-order ledger for Village Computer Entrepreneurs (VCEs) at Pali e-Gram Kendra (Gujarat). | `README.md:1-12`, `backend/core/config.py:17`, `backend/main.py:38` |
| **Source DB** | **Dual-mode SQLite 3 (WAL mode) & PostgreSQL (Supabase)**. Local dev/tests use `database/vce.db` (SQLite 3); production config targets Supabase PostgreSQL via `DATABASE_URL`. | `backend/database/connection.py:1-20,146-173`, `.env:16`, `render.yaml:43-44` |
| **Access Layer** | **Raw SQL** (`sqlite3` + `psycopg2` via custom `PostgresConnectionAdapter` / `PostgresCursorAdapter` converting `?` placeholders to `%s`). No ORM is used. | `backend/database/connection.py:23-173`, `requirements.txt:13` |
| **Backend** | **Python 3.12 + FastAPI + Pydantic v2 + Uvicorn**. | `requirements.txt:2-4`, `render.yaml:12,17`, `backend/main.py:35-43` |
| **Frontend / Clients** | **React 18 + TypeScript + Vite + TanStack React Query SPA** (`frontend/`) and **Android WebView Native Wrapper** (`android/`, package `com.vcegujarat.app`). | `frontend/package.json:11-26`, `ANDROID_APP_PLAN.md:93`, `android/app/src/main/java/com/vcegujarat/app/MainActivity.kt:26` |
| **Target DB & ODM** | **NOT FOUND** in repository. MongoDB version, hosting (Atlas vs self-hosted), and Python ODM/driver (`pymongo`/`motor` vs `Beanie`/`MongoEngine`) must be confirmed. *(ASSUMPTION: MongoDB 7.0/8.0 on Atlas with PyMongo/Motor or Beanie given Python 3.12 FastAPI stack).* | Open Questions #1–#3 |
| **Scale** | Local `database/vce.db` is **196,608 bytes** (~192 KB) with seed/lookup rows only (0 transactional rows). Live Supabase production row counts/GB are **NOT FOUND** in repo (Rule 1 forbids querying remote DB). | `database/vce.db` inspection, Open Question #4 |
| **Traffic** | **NOT FOUND** in repo. Hosted on Render `plan: free` (`render.yaml:9`) and designed for a single e-Gram Kendra operator (`PROJECT.md:21-22`), suggesting low concurrency and read-heavy dashboard/Rojmel/reporting bursts. | `render.yaml:9`, `PROJECT.md:21-22`, Open Question #5 |
| **Downtime Tolerance** | **NOT FOUND** in repo. | Open Question #6 |
| **Constraints** | Render `plan: free` (`render.yaml:9`), Vercel static hosting (`vercel.json:1-27`), Indian financial/tax rules (integer paise precision, Income Tax Sec 44ADA in `report_service.py:391`, TDS Sec 194C in `schemas/vce.py:88`, Gujarat ₹20/unit mandate in `README.md:28`). Team size & deadline are **NOT FOUND**. | `render.yaml:9`, `backend/services/report_service.py:391`, `backend/schemas/vce.py:88`, Open Questions #7–#8 |

---

## 1. Architecture Inventory

### 1.1 Layers & Modules

The system is a three-tier web application with an Android WebView shell:

1. **Client Layer**:
   - **Web SPA** (`frontend/src/`): React 18 + TypeScript + TanStack Query (`frontend/package.json:12-17`). Communicates strictly via HTTP REST calls in `frontend/src/api/client.ts:39-126` (no direct DB/Supabase SDK usage).
   - **Android Companion App** (`android/app/src/main/java/com/vcegujarat/app/MainActivity.kt:26-100`, `VceNativeBridge.kt:15-85`): Loads the web UI in a `WebView` with native bridges for WhatsApp Udhar reminders and PDF/Excel/CSV downloads.
2. **API / Router Layer** (`backend/main.py:56-68`, `backend/api/`):
   - Entry point: `backend/main.py:35-43` (`FastAPI` app with `lifespan` hook calling `init_db(settings.DB_PATH)` at `backend/main.py:26-30`).
   - 11 routers mounted under `/api`:
     - `auth.py` (`/api/auth`) — `backend/api/auth.py:10`
     - `people.py` (`/api/people`) — `backend/api/people.py:8`
     - `work.py` (`/api/work`) — `backend/api/work.py:8`
     - `payments.py` (`/api/payments`) — `backend/api/payments.py:8`
     - `expenses.py` (`/api/expenses`) — `backend/api/expenses.py:8`
     - `savings.py` (`/api/savings`) — `backend/api/savings.py:8`
     - `dashboard.py` (`/api/dashboard`) — `backend/api/dashboard.py:7`
     - `search.py` (`/api/search`) — `backend/api/search.py:6`
     - `reports.py` (`/api/reports`) — `backend/api/reports.py:6`
     - `settings.py` (`/api/settings`) — `backend/api/settings.py:12`
     - `vce.py` (`/api/vce`) — `backend/api/vce.py:26`
3. **Schema / Validation Layer** (`backend/schemas/`):
   - 9 Pydantic v2 schema modules (`auth.py`, `dashboard.py`, `expense.py`, `payment.py`, `person.py`, `savings.py`, `settings.py`, `vce.py`, `work.py`) plus helpers in `backend/core/validation.py:7-34`.
4. **Service / Business Logic Layer** (`backend/services/`):
   - 10 service classes: `AuthService`, `DashboardService`, `ExpenseService`, `PaymentService`, `PersonService`, `ReportService`, `SavingsService`, `SearchService`, `SettingsService`, `WorkService`.
   - **Architectural inconsistency**: `backend/api/vce.py:273-899` bypasses the service layer and embeds raw SQL queries directly in FastAPI route handlers.
5. **Data Access Layer** (`backend/database/`):
   - `connection.py`: `get_db()` context manager routing to either `psycopg2.pool.ThreadedConnectionPool` (Postgres) or `sqlite3.connect` (SQLite) (`backend/database/connection.py:12-20,146-173`).
   - `migrations.py`: `SCHEMA_SQL` DDL + `_migrate_columns()` + `init_postgres()` / `init_db()` seeding (`backend/database/migrations.py:9-591`).
   - `queries.py`: Shared helper SQL (`log_activity`, `get_work_with_balances`, `get_person_financial_summary`) (`backend/database/queries.py:7-87`).
6. **Core & Utilities** (`backend/core/`, `backend/utils/`):
   - `config.py` (Pydantic `BaseSettings` reading `.env`), `security.py` (PBKDF2-HMAC-SHA256 + HS256 JWT), `exceptions.py`, `dates.py`, `money.py` (integer paise + Indian numbering), `exports.py` (CSV, `openpyxl` Excel, `reportlab` PDF).

### 1.2 Deployment & Configuration Files

| File | Purpose | Key Details |
| :--- | :--- | :--- |
| `render.yaml` | Backend PaaS blueprint | Python 3.12, Singapore region, `plan: free`, `uvicorn backend.main:app`, `DATABASE_URL` pointing to Supabase pooler (`render.yaml:5-44`). |
| `vercel.json`, `frontend/vercel.json` | Frontend edge hosting | Builds Vite React app to `frontend/dist`, rewrites `/api/:path*` to `https://vce-pali-backend.onrender.com/api/:path*` (`vercel.json:4-27`). |
| `.env`, `.env.example` | Environment config | Defines `SECRET_KEY`, `DATABASE_URL`, `DEFAULT_OPERATOR_ID`, `DEFAULT_OPERATOR_PASS`, `SERVE_FRONTEND=False` (`.env:1-16`, `.env.example:1-30`). |
| `requirements.txt` | Python dependencies | `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`, `PyJWT`, `openpyxl`, `reportlab`, `psycopg2-binary`, `pytest` (`requirements.txt:1-13`). |
| `run.bat`, `start_server_mobile.bat` | Local dev launchers | Starts `uvicorn backend.main:app` on `127.0.0.1:8000` or `0.0.0.0:8000` (`run.bat:101,113`, `start_server_mobile.bat:18`). |
| `pytest.ini` | Test configuration | Sets `pythonpath = .` and `testpaths = tests` (`pytest.ini:1-3`). |

---

## 2. Complete Database Touchpoint Inventory

| Category | File | Lines | DB Interaction Summary |
| :--- | :--- | :--- | :--- |
| **Connection & Pool** | `backend/database/connection.py` | 12–173 | `get_pg_pool()`, `convert_sql_placeholders()` (`?` -> `%s`), `PostgresCursorAdapter` (auto-appends `RETURNING id`), `PostgresConnectionAdapter`, `get_sqlite_connection()` (`WAL`, `foreign_keys=ON`), `get_db()` tx manager. |
| **DDL & Seed** | `backend/database/migrations.py` | 9–591 | `SCHEMA_SQL` (18 `CREATE TABLE` + 16 `CREATE INDEX`), `_migrate_columns()` (`PRAGMA table_info` + `ALTER TABLE`), `init_postgres()` (seeds lookup rows only; no DDL), `init_db()`. |
| **Shared Queries** | `backend/database/queries.py` | 7–87 | `log_activity()`, `get_work_with_balances()` (JOIN `work`+`people`+`payments` GROUP BY), `get_person_financial_summary()` (2 aggregate queries on `work` and `payments`). |
| **App Boot & Health** | `backend/main.py` | 26–30, 72–81 | Calls `init_db(settings.DB_PATH)` in `lifespan`. `/api/health` checks `settings.DATABASE_URL` string only (does not ping DB). |
| **Auth Service** | `backend/services/auth_service.py` | 16–22, 79–85 | `SELECT` on `users` by `LOWER(username)`. |
| **Dashboard Service** | `backend/services/dashboard_service.py` | 22–373 | ~19 SQL queries across `payments`, `expenses`, `work`, `expense_categories`, `dept_work_orders`, `portal_wallets`, `panchayat_remittances`, `panchayat_profile`. |
| **Person Service** | `backend/services/person_service.py` | 16–153 | CRUD on `people`; `list_all()` calls `get_person_financial_summary()` in a loop (N+1); `delete(cascade=True)` deletes `payments`, `work`, `people` + `log_activity`; `get_full_detail()` queries `work`+`payments`. |
| **Work Service** | `backend/services/work_service.py` | 15–276 | CRUD on `work`; `_deduct_portal_wallet()` reads/updates `portal_wallets` & inserts `wallet_transactions`; `delete()` cascades or soft-archives; `get_timeline()` queries `payments`, `expenses`, `activity_log` (`IN (SELECT id FROM payments ...)`). |
| **Payment Service** | `backend/services/payment_service.py` | 23–203 | CRUD on `payments`; auto-creates walk-in or named `people` record; verifies `people` and `work`; joins `people` and `work` on reads; logs to `activity_log`. |
| **Expense Service** | `backend/services/expense_service.py` | 17–142 | CRUD on `expenses`; `LEFT JOIN` to `expense_categories` and `work`; logs to `activity_log`. |
| **Savings Service** | `backend/services/savings_service.py` | 16–77 | CRUD on `savings`; logs to `activity_log`. |
| **Report Service** | `backend/services/report_service.py` | 22–441 | 11 report branches (`revenue`, `expense`, `person_wise`, `work_wise`, `outstanding`, `dept_claims`, `panchayat_share`, `payment_method`, `balance_sheet`, `accrual_pnl`, `profit`) across 8 tables. |
| **Search Service** | `backend/services/search_service.py` | 43–169 | Dynamic `LIKE '%term%'` + range/filter queries across `people`, `work`, `payments`, `expenses`. |
| **Settings Service** | `backend/services/settings_service.py` | 12–86 | CRUD on `work_categories`, `expense_categories`, `payment_methods`, `work_statuses`, `settings` (`ON CONFLICT(key) DO UPDATE`). |
| **VCE Router (Direct SQL)** | `backend/api/vce.py` | 276–899 | Direct SQL for `panchayat_profile`, `portal_wallets`, `wallet_transactions`, `dept_work_orders`, `panchayat_remittances`, `rojmel_day_closes`, and `get_daily_rojmel()` (~14 SQL queries across 7 tables). |
| **Scripts** | `scripts/seed_database.py` | 32–235 | Truncates 9 tables + `sqlite_sequence`, seeds `demo_data.json` via services & SQL. |
| **Scripts** | `scripts/backup_database.py` | 13–27 | File copy (`shutil.copy2`) of `database/vce.db` to `database/backups/`. |
| **Scripts** | `scripts/reset_database.py` | 13–27 | Deletes `vce.db`, `-wal`, `-shm` and calls `init_db()`. |
| **Scripts** | `scripts/migrate_live_to_supabase.py` | 19–101 | Fetches `/api/people`, `/api/work`, `/api/payments` via HTTP, upserts into Postgres, resets `setval(pg_get_serial_sequence(...))`. |
| **Scripts** | `scripts/restore_data_to_supabase.py` | 7–61 | Hardcoded SQL `INSERT ... ON CONFLICT (id) DO UPDATE` + `setval` into Postgres. |
| **Scripts** | `scripts/verify_project.py` | 125–165 | Verifies 11 SQLite tables and 8 indexes in `sqlite_master`. |
| **Tests** | `tests/conftest.py` | 13–43 | `temp_db` fixture creates temp SQLite DB with `init_db(path)` and overrides `settings.DATABASE_URL = None`. |
| **Tests** | `tests/backend/test_*.py`, `tests/integration/test_work_payment_flow.py` | All | 8 backend unit test files + 1 E2E integration test suite executing against temporary SQLite DBs. |
| **Triggers / Views / Stored Procs / Cron** | — | — | **NONE FOUND**. Verified via `backend/database/migrations.py` and `sqlite_master` inspection of `database/vce.db` (0 triggers, 0 views), and codebase search for background workers/cron. |

---

## 3. Schema Inventory

All monetary fields store **integer paise** (`100 paise = ₹1.00`) (`backend/utils/money.py:5-18`). All DDL below is verified against both `backend/database/migrations.py:9-336` and `PRAGMA table_info` / `sqlite_master` on `database/vce.db`.
*(Note: Local `database/vce.db` row counts are exact observed values; live Supabase row counts are **NOT FOUND** in the repo).*

### 3.1 `users` (local rows: `1`)
- **Source**: `backend/database/migrations.py:11-20,324-334`
- **Columns**:
  - `id`: `INTEGER` | PK (`AUTOINCREMENT`) | nullable=False (SQLite PK)
  - `username`: `TEXT` | `NOT NULL` | `UNIQUE` (`sqlite_autoindex_users_1`)
  - `password_hash`: `TEXT` | `NOT NULL`
  - `salt`: `TEXT` | `NOT NULL`
  - `full_name`: `TEXT` | nullable | default `'Akshay Rajput'`
  - `role`: `TEXT` | nullable | default `'VCE Operator'`
  - `is_active`: `INTEGER` | `NOT NULL` | default `1`
  - `created_at`: `TEXT` | `NOT NULL`
- **FKs / Checks / Explicit Indexes**: None beyond `UNIQUE(username)`.

### 3.2 `people` (local rows: `0`)
- **Source**: `backend/database/migrations.py:24-41,259-260,282-295,336`
- **Columns**:
  - `id`: `INTEGER` | PK (`AUTOINCREMENT`)
  - `name`: `TEXT` | `NOT NULL`
  - `phone`: `TEXT` | nullable
  - `email`: `TEXT` | nullable
  - `company`: `TEXT` | nullable
  - `address`: `TEXT` | nullable
  - `notes`: `TEXT` | nullable
  - `tags`: `TEXT` | nullable
  - `village`: `TEXT` | nullable | default `''`
  - `aadhaar_last4`: `TEXT` | nullable | default `''`
  - `ration_card_no`: `TEXT` | nullable | default `''`
  - `khata_no`: `TEXT` | nullable | default `''`
  - `citizen_type`: `TEXT` | nullable | default `'General'`
  - `is_archived`: `INTEGER` | `NOT NULL` | default `0`
  - `created_at`: `TEXT` | `NOT NULL`
  - `updated_at`: `TEXT` | `NOT NULL`
- **Indexes**: `idx_people_name(name)`, `idx_people_phone(phone)`, `idx_people_village(village)`.
- **FKs / Unique / Checks**: None.

### 3.3 `work` (local rows: `0`)
- **Source**: `backend/database/migrations.py:77-102,261-264,296-312`
- **Columns**:
  - `id`: `INTEGER` | PK (`AUTOINCREMENT`)
  - `person_id`: `INTEGER` | `NOT NULL` | FK -> `people(id) ON DELETE RESTRICT`
  - `title`: `TEXT` | `NOT NULL`
  - `description`: `TEXT` | nullable
  - `category`: `TEXT` | `NOT NULL` | default `'General'`
  - `agreed_amount`: `INTEGER` | `NOT NULL` | default `0`
  - `status`: `TEXT` | `NOT NULL` | default `'New'`
  - `priority`: `TEXT` | `NOT NULL` | default `'Medium'`
  - `start_date`: `TEXT` | nullable
  - `deadline`: `TEXT` | nullable
  - `completed_date`: `TEXT` | nullable
  - `notes`: `TEXT` | nullable
  - `service_category`: `TEXT` | nullable | default `'General'`
  - `service_name`: `TEXT` | nullable | default `''`
  - `portal_name`: `TEXT` | nullable | default `''`
  - `token_no`: `TEXT` | nullable | default `''`
  - `ack_no`: `TEXT` | nullable | default `''`
  - `portal_cost`: `INTEGER` | `NOT NULL` | default `0`
  - `panchayat_share`: `INTEGER` | `NOT NULL` | default `0`
  - `vce_commission`: `INTEGER` | `NOT NULL` | default `0`
  - `is_archived`: `INTEGER` | `NOT NULL` | default `0`
  - `created_at`: `TEXT` | `NOT NULL`
  - `updated_at`: `TEXT` | `NOT NULL`
- **Indexes**: `idx_work_person_id(person_id)`, `idx_work_status(status)`, `idx_work_deadline(deadline)`, `idx_work_created_at(created_at)`.
- **Unique / Checks**: None.

### 3.4 `payments` (local rows: `0`)
- **Source**: `backend/database/migrations.py:105-120,265-269`
- **Columns**:
  - `id`: `INTEGER` | PK (`AUTOINCREMENT`)
  - `person_id`: `INTEGER` | `NOT NULL` | FK -> `people(id) ON DELETE RESTRICT`
  - `work_id`: `INTEGER` | nullable | FK -> `work(id) ON DELETE SET NULL`
  - `amount`: `INTEGER` | `NOT NULL`
  - `payment_method`: `TEXT` | `NOT NULL`
  - `payment_status`: `TEXT` | `NOT NULL` | default `'received'`
  - `transaction_reference`: `TEXT` | nullable
  - `payment_date`: `TEXT` | `NOT NULL`
  - `payment_time`: `TEXT` | `NOT NULL`
  - `notes`: `TEXT` | nullable
  - `created_at`: `TEXT` | `NOT NULL`
  - `updated_at`: `TEXT` | `NOT NULL`
- **Indexes**: `idx_payments_person_id(person_id)`, `idx_payments_work_id(work_id)`, `idx_payments_method(payment_method)`, `idx_payments_date(payment_date)`, `idx_payments_amount(amount)`.

### 3.5 `expenses` (local rows: `0`)
- **Source**: `backend/database/migrations.py:123-141,270-272`
- **Columns**:
  - `id`: `INTEGER` | PK (`AUTOINCREMENT`)
  - `category_id`: `INTEGER` | nullable | FK -> `expense_categories(id) ON DELETE SET NULL`
  - `title`: `TEXT` | `NOT NULL`
  - `description`: `TEXT` | nullable
  - `amount`: `INTEGER` | `NOT NULL`
  - `payment_method`: `TEXT` | `NOT NULL` | default `'Cash'`
  - `expense_date`: `TEXT` | `NOT NULL`
  - `expense_time`: `TEXT` | `NOT NULL`
  - `vendor`: `TEXT` | nullable
  - `work_id`: `INTEGER` | nullable | FK -> `work(id) ON DELETE SET NULL`
  - `receipt_ref`: `TEXT` | nullable
  - `notes`: `TEXT` | nullable
  - `is_archived`: `INTEGER` | `NOT NULL` | default `0`
  - `created_at`: `TEXT` | `NOT NULL`
  - `updated_at`: `TEXT` | `NOT NULL`
- **Indexes**: `idx_expenses_category_id(category_id)`, `idx_expenses_date(expense_date)`, `idx_expenses_amount(amount)`.

### 3.6 `savings` (local rows: `0`)
- **Source**: `backend/database/migrations.py:144-153`
- **Columns**: `id` (`INTEGER` PK), `title` (`TEXT` NOT NULL), `target_amount` (`INTEGER` NOT NULL default `0`), `saved_amount` (`INTEGER` NOT NULL default `0`), `target_date` (`TEXT` nullable), `notes` (`TEXT` nullable), `created_at` (`TEXT` NOT NULL), `updated_at` (`TEXT` NOT NULL).
- **Indexes / FKs**: None.

### 3.7 `activity_log` (local rows: `0`)
- **Source**: `backend/database/migrations.py:156-163`
- **Columns**: `id` (`INTEGER` PK), `timestamp` (`TEXT` NOT NULL), `entity_type` (`TEXT` NOT NULL), `entity_id` (`INTEGER` NOT NULL), `action` (`TEXT` NOT NULL), `description` (`TEXT` NOT NULL).
- **Indexes / FKs**: None.

### 3.8 `portal_wallets` (local rows: `4`)
- **Source**: `backend/database/migrations.py:173-180`
- **Columns**: `id` (`INTEGER` PK), `portal_name` (`TEXT` NOT NULL `UNIQUE`), `current_balance` (`INTEGER` NOT NULL default `0`), `min_alert_balance` (`INTEGER` NOT NULL default `10000`), `last_recharge_date` (`TEXT` nullable), `updated_at` (`TEXT` NOT NULL).
- **Indexes**: `sqlite_autoindex_portal_wallets_1` (`UNIQUE(portal_name)`).

### 3.9 `wallet_transactions` (local rows: `0`)
- **Source**: `backend/database/migrations.py:183-194`
- **Columns**: `id` (`INTEGER` PK), `wallet_id` (`INTEGER` NOT NULL FK -> `portal_wallets(id) ON DELETE CASCADE`), `transaction_type` (`TEXT` NOT NULL), `amount` (`INTEGER` NOT NULL), `balance_after` (`INTEGER` NOT NULL default `0`), `reference_no` (`TEXT` nullable), `transaction_date` (`TEXT` NOT NULL), `notes` (`TEXT` nullable), `created_at` (`TEXT` NOT NULL).
- **Indexes**: None (missing index on `wallet_id` and `transaction_date`).

### 3.10 `dept_work_orders` (local rows: `0`)
- **Source**: `backend/database/migrations.py:197-216,313-322`
- **Columns**: `id` (`INTEGER` PK), `dept_name` (`TEXT` NOT NULL), `scheme_name` (`TEXT` NOT NULL), `order_ref` (`TEXT` nullable), `target_units` (`INTEGER` NOT NULL default `0`), `completed_units` (`INTEGER` NOT NULL default `0`), `unit_rate` (`INTEGER` NOT NULL default `2000`), `total_claim_amount` (`INTEGER` NOT NULL default `0`), `amount_received` (`INTEGER` NOT NULL default `0`), `tds_deducted` (`INTEGER` NOT NULL default `0`), `disallowed_amount` (`INTEGER` NOT NULL default `0`), `claim_status` (`TEXT` NOT NULL default `'In Progress'`), `order_date` (`TEXT` nullable), `submission_date` (`TEXT` nullable), `disbursement_date` (`TEXT` nullable), `notes` (`TEXT` nullable), `created_at` (`TEXT` NOT NULL), `updated_at` (`TEXT` NOT NULL).
- **Indexes / FKs**: None.

### 3.11 `panchayat_remittances` (local rows: `0`)
- **Source**: `backend/database/migrations.py:219-229,273`
- **Columns**: `id` (`INTEGER` PK), `amount` (`INTEGER` NOT NULL), `payment_method` (`TEXT` NOT NULL default `'Cash'`), `remittance_date` (`TEXT` NOT NULL), `talati_receipt_no` (`TEXT` NOT NULL), `period_from` (`TEXT` nullable), `period_to` (`TEXT` nullable), `notes` (`TEXT` nullable), `created_at` (`TEXT` NOT NULL).
- **Indexes**: `idx_panchayat_remittances_date(remittance_date)`.

### 3.12 `rojmel_day_closes` (local rows: `0`)
- **Source**: `backend/database/migrations.py:232-243,274`
- **Columns**: `id` (`INTEGER` PK), `close_date` (`TEXT` NOT NULL `UNIQUE`), `system_closing_cash` (`INTEGER` NOT NULL), `physical_cash_total` (`INTEGER` NOT NULL), `cash_variance` (`INTEGER` NOT NULL default `0`), `denominations_json` (`TEXT` NOT NULL default `'{}'`), `is_locked` (`INTEGER` NOT NULL default `1`), `closed_by` (`TEXT` NOT NULL default `'VCE Operator'`), `notes` (`TEXT` nullable), `created_at` (`TEXT` NOT NULL).
- **Indexes**: `idx_rojmel_day_closes_date(close_date)`, `sqlite_autoindex_rojmel_day_closes_1` (`UNIQUE(close_date)`).

### 3.13 `panchayat_profile` (local rows: `1`)
- **Source**: `backend/database/migrations.py:246-256`
- **Columns**: `id` (`INTEGER` PK default `1`), `district`, `taluka`, `gram_panchayat`, `center_id`, `vce_name`, `vce_phone`, `talati_name` (all `TEXT NOT NULL DEFAULT ''`), `updated_at` (`TEXT` NOT NULL).

### 3.14 Lookup & Config Tables (`work_categories`, `work_statuses`, `payment_methods`, `expense_categories`, `settings`)
- `work_categories` (local rows: `9`, `migrations.py:44-49`): `id` PK, `name` (`TEXT` NOT NULL `UNIQUE`), `is_default` (`INTEGER` NOT NULL default `0`), `created_at` (`TEXT` NOT NULL).
- `work_statuses` (local rows: `6`, `migrations.py:52-58`): `id` PK, `name` (`TEXT` NOT NULL `UNIQUE`), `color` (`TEXT` NOT NULL default `'#64748b'`), `sort_order` (`INTEGER` NOT NULL default `0`), `is_default` (`INTEGER` NOT NULL default `0`).
- `payment_methods` (local rows: `6`, `migrations.py:61-66`): `id` PK, `name` (`TEXT` NOT NULL `UNIQUE`), `is_system` (`INTEGER` NOT NULL default `0`), `is_default` (`INTEGER` NOT NULL default `0`).
- `expense_categories` (local rows: `9`, `migrations.py:69-74`): `id` PK, `name` (`TEXT` NOT NULL `UNIQUE`), `is_default` (`INTEGER` NOT NULL default `0`), `created_at` (`TEXT` NOT NULL).
- `settings` (local rows: `8`, `migrations.py:166-170`): `key` (`TEXT` PK), `value` (`TEXT` NOT NULL), `updated_at` (`TEXT` NOT NULL).

---

## 4. Relationships & ERD

### 4.1 Explicit & Implicit Relationships

| Relationship | Type | FK / Link | Cascade / Delete Rule | Evidence |
| :--- | :--- | :--- | :--- | :--- |
| `people` → `work` | 1:N | `work.person_id` → `people.id` | SQL `ON DELETE RESTRICT`; App soft-archives `people` if linked records exist, or hard-deletes with `cascade=True`. | `migrations.py:101`, `person_service.py:101-118` |
| `people` → `payments` | 1:N | `payments.person_id` → `people.id` | SQL `ON DELETE RESTRICT`; App soft-archives or `cascade=True`. | `migrations.py:118`, `person_service.py:101-118` |
| `work` → `payments` | 1:N (optional) | `payments.work_id` → `work.id` | SQL `ON DELETE SET NULL`; App soft-archives `work` if `payments` exist, or hard-deletes with `cascade=True`. | `migrations.py:119`, `work_service.py:225-240` |
| `work` → `expenses` | 1:N (optional) | `expenses.work_id` → `work.id` | SQL `ON DELETE SET NULL`. | `migrations.py:140` |
| `expense_categories` → `expenses` | 1:N (optional) | `expenses.category_id` → `expense_categories.id` | SQL `ON DELETE SET NULL`. | `migrations.py:139` |
| `portal_wallets` → `wallet_transactions` | 1:N | `wallet_transactions.wallet_id` → `portal_wallets.id` | SQL `ON DELETE CASCADE`. | `migrations.py:193` |
| `work` ↔ `portal_wallets` | Implicit N:1 | `work.portal_name` fuzzy `LIKE` match to `portal_wallets.portal_name`; `wallet_transactions.reference_no = 'WORK-' + work.id` | None (app-level idempotent debit on completion). | `work_service.py:20-35` |
| `work` / `payments` / `expenses` / `people` / etc. → `activity_log` | Polymorphic 1:N (logical) | `(activity_log.entity_type, activity_log.entity_id)` | None; audit rows persist after hard deletes. | `queries.py:7-12`, `work_service.py:263-271` |
| `work` → `work_categories` / `work_statuses` | Implicit N:1 (string) | `work.category` / `work.status` matched by name string | None (no FK). | `migrations.py:82,84`, `settings_service.py:11-26,62-73` |
| `payments` / `expenses` / `panchayat_remittances` → `payment_methods` | Implicit N:1 (string) | `payment_method` stored as text string | None (no FK). | `migrations.py:110,129,222` |
| **M:N / Join Tables** | — | **NONE** | No explicit many-to-many join tables exist. | `migrations.py:9-256` |

### 4.2 Entity Relationship Diagram

```mermaid
erDiagram
    people ||--o{ work : "requests (RESTRICT)"
    people ||--o{ payments : "pays / udhar (RESTRICT)"
    work ||--o{ payments : "receives (SET NULL)"
    work ||--o{ expenses : "incurs (SET NULL)"
    expense_categories ||--o{ expenses : "categorizes (SET NULL)"
    portal_wallets ||--o{ wallet_transactions : "logs (CASCADE)"
    work }o..|| portal_wallets : "debits by portal_name"
    work ||..o{ activity_log : "polymorphic entity_id"
    people ||..o{ activity_log : "polymorphic entity_id"
    payments ||..o{ activity_log : "polymorphic entity_id"
    expenses ||..o{ activity_log : "polymorphic entity_id"

    users {
        int id PK
        string username UK
        string password_hash
        string salt
        int is_active
    }
    people {
        int id PK
        string name
        string phone
        string village
        string khata_no
        string ration_card_no
        int is_archived
    }
    work {
        int id PK
        int person_id FK
        string title
        string category
        int agreed_amount
        string status
        string portal_name
        int portal_cost
        int panchayat_share
        int vce_commission
        int is_archived
    }
    payments {
        int id PK
        int person_id FK
        int work_id FK
        int amount
        string payment_method
        string payment_status
        string payment_date
    }
    expenses {
        int id PK
        int category_id FK
        int work_id FK
        string title
        int amount
        string payment_method
        string expense_date
        int is_archived
    }
    portal_wallets {
        int id PK
        string portal_name UK
        int current_balance
        int min_alert_balance
    }
    wallet_transactions {
        int id PK
        int wallet_id FK
        string transaction_type
        int amount
        int balance_after
        string reference_no
        string transaction_date
    }
    dept_work_orders {
        int id PK
        string dept_name
        string scheme_name
        int completed_units
        int unit_rate
        int total_claim_amount
        int amount_received
        int tds_deducted
        int disallowed_amount
        string claim_status
    }
    panchayat_remittances {
        int id PK
        int amount
        string payment_method
        string remittance_date
        string talati_receipt_no
    }
    rojmel_day_closes {
        int id PK
        string close_date UK
        int system_closing_cash
        int physical_cash_total
        int cash_variance
        string denominations_json
    }
    panchayat_profile {
        int id PK
        string gram_panchayat
        string center_id
        string vce_name
    }
    savings {
        int id PK
        string title
        int target_amount
        int saved_amount
    }
    activity_log {
        int id PK
        string entity_type
        int entity_id
        string action
        string timestamp
    }
    settings {
        string key PK
        string value
    }
```

---

## 5. Query Patterns & Table Workload Classification

### 5.1 Top Frequent & Top Complex Queries

| Query / Endpoint | Location | Complexity & Pattern |
| :--- | :--- | :--- |
| **Dashboard Aggregation** (`GET /api/dashboard`) | `backend/services/dashboard_service.py:13-415` | Executes **~19 SQL queries** per call: conditional `SUM(CASE WHEN ...)` across `payments`, `expenses`, `work`; subquery `LEFT JOIN` for global pending Udhar (`lines 99-115`); 7-day trend `GROUP BY`; expense category `LEFT JOIN` + `GROUP BY`; payment method `GROUP BY`; work status `GROUP BY`; 4 `LIMIT 5` operational lists (`todays_work`, `upcoming_deadlines`, `recent_payments`, `recent_expenses`); VCE KPIs across `dept_work_orders`, `portal_wallets`, `panchayat_remittances`. |
| **Daily Rojmel Calculation** (`GET /api/vce/rojmel`) | `backend/api/vce.py:574-899` | Executes **~14 SQL queries** per call: 5 full-history range scans (`< target_date`) across `payments`, `dept_work_orders`, `expenses`, `wallet_transactions` (parsing `notes LIKE '%cash%'`), and `panchayat_remittances` to compute exact opening cash/bank balances; today's inflows/outflows; `NOT IN (SELECT work_id ...)` and `IN (SELECT id FROM work ...)` subqueries for Udhar tracking (`lines 690-710`); and 5 itemized ledger queries merged and returned in memory. |
| **Financial Reports** (`GET /api/reports`) | `backend/services/report_service.py:13-441` | `person_wise` (`lines 83-138`) joins `people` to two grouped subqueries (`work` + `payments`) and sorts by computed sum; `outstanding` (`lines 165-209`) uses `GROUP BY` + `HAVING` > 0 + separate direct-Udhar query; `balance_sheet` (`lines 281-343`) executes **12 aggregate queries** across 6 tables (`payments`, `expenses`, `wallet_transactions`, `panchayat_remittances`, `dept_work_orders`, `portal_wallets`, `work`) to synthesize Assets = Liabilities + Equity. |
| **Citizen List (N+1 Pattern)** (`GET /api/people`) | `backend/services/person_service.py:53-71`, `backend/database/queries.py:43-87` | Fetches all matching `people`, then executes **2 aggregate queries per person** (`work` + `payments`) inside a Python `for` loop (`person_service.py:66-70`). At $N$ citizens, this issues $1 + 2N$ SQL queries. |
| **Unified Multi-Entity Search** (`GET /api/search`) | `backend/services/search_service.py:11-175` | Dynamic parameterized `LIKE '%term%'` across 4 tables (`people`, `work`+`people`+`payments` `GROUP BY`, `payments`+`people`+`work`, `expenses`+`expense_categories`+`work`), filtering by date/amount ranges, `LOWER()` comparisons, `LIMIT 50` per entity. |
| **Work Balance & Timeline** (`GET /api/work/{id}`, `/timeline`) | `backend/database/queries.py:15-40`, `backend/services/work_service.py:241-276` | `JOIN people` + `LEFT JOIN payments` + `GROUP BY w.id, p.id` to compute `received_amount` & `pending_amount`; timeline adds 3 queries (`payments`, `expenses`, and `activity_log` with `entity_id IN (SELECT id FROM payments WHERE work_id = ?)`). |

**Pagination Note**: None of `list_people`, `list_work`, `list_payments`, `list_expenses`, or `get_financial_report` implement SQL `LIMIT`/`OFFSET` pagination (`person_service.py:53-71`, `work_service.py:128-185`, `payment_service.py:121-173`, `expense_service.py:54-108`). Only `SearchService` (`LIMIT 50`), `DashboardService` (`LIMIT 5`), `get_wallet_transactions` (`LIMIT 50`), and `get_panchayat_remittances` (`LIMIT 50`) use `LIMIT`.

### 5.2 Table Workload Classification

| Table | Classification | Primary Read / Write Drivers |
| :--- | :--- | :--- |
| `people` | **Read-heavy** | Read on every `work`, `payments`, `search`, `dashboard`, `rojmel`, `report` JOIN; written on citizen registration/edit. |
| `work` | **Mixed** | Created/updated per citizen application; read heavily for dashboard, Rojmel, search, person balances, reports. |
| `payments` | **Mixed** | Appended per citizen receipt/Udhar; heavily aggregated in dashboard, Rojmel, balance sheet, person/work summaries. |
| `expenses` | **Mixed** | Appended per center expense; aggregated in dashboard, Rojmel, P&L, balance sheet. |
| `portal_wallets` | **Mixed** | Read on dashboard & settings; updated on every wallet top-up and every completed service with `portal_cost > 0`. |
| `wallet_transactions` | **Mixed (Append + Read)** | Append-only on top-ups and service debits; scanned on Rojmel and balance sheet (`notes LIKE '%cash%'`). |
| `dept_work_orders` | **Read-heavy** | Occasional writes for govt drives/disbursals; read on dashboard, Rojmel, balance sheet, P&L, dept claims report. |
| `panchayat_remittances` | **Read-heavy** | Occasional writes on Talati settlement; scanned on Rojmel, dashboard, balance sheet. |
| `rojmel_day_closes` | **Read-heavy** | Written once per day close (`vce.py:541-567`); read on Rojmel view. |
| `activity_log` | **Write-heavy (Append-only)** | Inserted on almost every create/update/delete/topup/day-close (`queries.py:7-12`); read only on `work/{id}/timeline` (`work_service.py:263-271`). |
| `users`, `panchayat_profile`, `settings`, `work_categories`, `work_statuses`, `payment_methods`, `expense_categories`, `savings` | **Read-heavy** | Seeded once, rarely modified; read on login, dashboard, dropdowns, settings. |

---

## 6. SQL-Dependent Logic

1. **Transactions & Atomicity**:
   - Every `with get_db() as conn:` block wraps operations in a single DB transaction (`commit()` on success, `rollback()` on exception — `backend/database/connection.py:156-171`).
   - Multi-table atomic mutations relying on this boundary:
     - `WorkService.create` / `WorkService.update` -> `_deduct_portal_wallet()` (`backend/services/work_service.py:15-53,115-116,220-221`): updates `work`, checks `wallet_transactions` for idempotency (`reference_no = f"WORK-{work_id}"`), updates `portal_wallets.current_balance`, inserts `wallet_transactions`, inserts `activity_log`.
     - `topup_portal_wallet()` (`backend/api/vce.py:357-387`): updates `portal_wallets.current_balance` + inserts `wallet_transactions` + inserts `activity_log`.
     - `PersonService.delete(cascade=True)` (`backend/services/person_service.py:107-111`) and `WorkService.delete(cascade=True)` (`backend/services/work_service.py:230-233`): multi-table hard deletes + `activity_log`.
   - **Nested Connection Risk**: `PaymentService.create` (`payment_service.py:23,33,44`) calls `PersonService.create()` inside an active `get_db()` block, opening a second connection; `close_rojmel_day` (`vce.py:544-545`) calls `get_daily_rojmel()`, also opening a second connection inside an active transaction.
2. **Sequences / Auto-Increment**:
   - 16 of 18 tables use `INTEGER PRIMARY KEY AUTOINCREMENT` (`migrations.py:12-233`), returning `cur.lastrowid` (emulated in Postgres via `RETURNING id` in `PostgresCursorAdapter.execute`, `connection.py:52-68`).
   - `panchayat_profile` uses singleton `id = 1` (`migrations.py:247`). `settings` uses string PK `key` (`migrations.py:167`).
   - `scripts/migrate_live_to_supabase.py:52,77,97` explicitly synchronizes Postgres sequences via `setval(pg_get_serial_sequence(...))`.
3. **DB-Enforced Constraints**:
   - Foreign keys with `RESTRICT` (`work.person_id`, `payments.person_id`), `SET NULL` (`payments.work_id`, `expenses.category_id`, `expenses.work_id`), `CASCADE` (`wallet_transactions.wallet_id`) (`migrations.py:101,118-119,139-140,193`).
   - `UNIQUE` constraints on `users.username`, `work_categories.name`, `work_statuses.name`, `payment_methods.name`, `expense_categories.name`, `portal_wallets.portal_name`, `rojmel_day_closes.close_date`.
   - No `CHECK` constraints, triggers, views, or stored procedures exist.
4. **Locking & Concurrency**:
   - SQLite uses `WAL` mode + `busy_timeout = 5000` (`connection.py:141-142`).
   - Postgres uses `ThreadedConnectionPool(1, 10)` (`connection.py:19`) with default `READ COMMITTED` isolation and **no `SELECT ... FOR UPDATE`** on wallet balance updates (`work_service.py:39-45`, `vce.py:366-372`), meaning concurrent wallet writes currently have a read-modify-write race condition.

---

## 7. External Consumers of the Database

| Consumer | Access Mechanism | Notes & Evidence |
| :--- | :--- | :--- |
| **React Web SPA** | FastAPI REST API (`/api/*`) via Vercel rewrite proxy | Zero direct DB access (`frontend/src/api/client.ts:39-126`, `vercel.json:7-10`). |
| **Android APK (`com.vcegujarat.app`)** | WebView loading Web SPA + `/api/*` | Zero direct DB access (`MainActivity.kt`, `ANDROID_APP_PLAN.md:27-39`). |
| **File Exports (CSV / XLSX / PDF)** | On-demand via `GET /api/reports/export` | Built in-memory via `csv`, `openpyxl`, `reportlab` (`backend/utils/exports.py:14-139`). |
| **Maintenance & Sync Scripts** | Direct `sqlite3` / `psycopg2` / `shutil.copy2` | `scripts/backup_database.py`, `seed_database.py`, `reset_database.py`, `migrate_live_to_supabase.py`, `restore_data_to_supabase.py`, `verify_project.py`. |
| **BI Tools / External ETL / Blob Storage** | **NONE FOUND** | No external warehouse, CDC, S3/blob storage, or third-party DB consumers exist in the repo. |

---

## 8. Data-Quality & Technical Debt Signals

1. **Dual-DB Schema Drift**: `init_db()` skips `SCHEMA_SQL` and `_migrate_columns()` when `is_postgres()` is true (`backend/database/migrations.py:470-472`), meaning PostgreSQL DDL is not managed by code in the repo.
2. **String Dates/Times & Mixed Timezones**: Dates (`YYYY-MM-DD`), times (`HH:MM:SS`), and timestamps (`YYYY-MM-DD HH:MM:SS`) are stored as `TEXT`. `now_utc_iso()` writes UTC (`backend/utils/dates.py:6-8`), while `current_date_str()` / `current_time_str()` use host local time (`dates.py:11-21`) and `dashboard_service.py:93` mixes `<=` against `YYYY-MM-DD 23:59:59`.
3. **Unstructured Text Parsing for Accounting**:
   - `wallet_transactions` has no `payment_method` column; `vce.py:610,666,815` and `report_service.py:285,292` classify Cash vs Online wallet recharges using `LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%'`!
   - `today_udhar_recovered` (`vce.py:708`) relies on `LOWER(notes) LIKE '%udhar%'` or `work.start_date < date_str`.
4. **Soft String References Without FKs**: `work.category`, `work.status`, `work.portal_name`, `payments.payment_method`, and `expenses.payment_method` store raw strings (`migrations.py:82,84,92,110,129`). Renaming or deleting a category/method leaves stale strings; `work_service.py:31` uses fuzzy substring `LIKE` matching to resolve `portal_name` to `portal_wallets`.
5. **Non-Unique Token Numbers**: `WorkService.create` generates `TK-YYYYMMDD-XXXX` using the last 4 digits of epoch milliseconds (`work_service.py:66-67`), which can collide under concurrent/fast inserts or across bulk seeding.
6. **JSON Blob in Text Column**: `rojmel_day_closes.denominations_json` stores currency counts as a raw JSON string (`migrations.py:238`).
7. **Unindexed Polymorphic Audit Table**: `activity_log` has no indexes on `(entity_type, entity_id)` or `timestamp` (`migrations.py:156-163`), and `entity_id` can point to deleted rows.
8. **Missing Auth Enforcement on Business Endpoints**: Only `/api/auth/me` uses `Depends(get_current_user)` (`backend/api/auth.py:73`); all other routers (`people`, `work`, `payments`, `expenses`, `savings`, `dashboard`, `reports`, `search`, `settings`, `vce`) are currently unauthenticated at the API layer.
9. **Corrupted Auth Hash Healing**: Legacy tuple-formatted `password_hash`/`salt` strings required runtime string stripping (`backend/core/security.py:34-40`, `backend/database/migrations.py:358-366`).
10. **Committed Secrets & Credentials**: Real `SECRET_KEY`, `DEFAULT_OPERATOR_PASS`, and Supabase `DATABASE_URL` password are present in `.env:7-16`, `render.yaml:25,44`, and `backend/core/config.py:22,29`.
11. **Missing `is_archived` on `payments` & Missing `category_id` FK enforcement**: `payments` has no `is_archived` column (unlike `people`, `work`, `expenses`), and `people` fields (`village`, `aadhaar_last4`, `ration_card_no`, `khata_no`, `citizen_type`) mix `NULL` vs `''` defaults (`migrations.py:33-37` vs `schemas/person.py:15-19`).

---

## 9. Open Questions (Please Answer Before Phase 1)

1. **Target MongoDB Version & Hosting**: Which MongoDB version (e.g., `7.0` or `8.0`) and hosting (MongoDB Atlas M0/M10 vs self-hosted) will you use?
2. **Target Python Driver / ODM**: Do you prefer `PyMongo` (sync/async), `Motor` (async native driver), or `Beanie` (Pydantic-based async ODM, closest to existing Pydantic v2 schemas)?
3. **Production Data Volume & Source of Truth**: Does the live Supabase PostgreSQL instance hold production data that must be migrated, and roughly how many rows / MB currently exist in `people`, `work`, `payments`, `expenses`, and `wallet_transactions`?
4. **Expected Scale & Traffic**: What is the expected 1–3 year growth (number of citizens/applications/payments per year) and peak RPS (single Pali center vs multi-center SaaS)?
5. **Downtime Tolerance**: Is a brief cutover maintenance window acceptable (e.g., 30–60 minutes after business hours), or is zero-downtime dual-write required?
6. **Team Size & Timeline**: How many engineers are executing the migration, and what is the target deadline / budget constraint (e.g., staying on Render Free + MongoDB Atlas M0 Free Tier)?
7. **Auth Hardening Scope**: Should the migration keep current endpoint behavior or enforce `Depends(get_current_user)` across all `/api/*` routes during the refactor?
8. **Historical Audit & Reporting Accuracy**: Are you open to introducing materialized/cached daily balances (e.g., for Rojmel opening balances) or fixing the `notes LIKE '%cash%'` heuristic with an explicit `payment_method` field during migration?

---

## 10. MongoDB Fit Assessment

| Domain / Area | Fit Rating | Reason |
| :--- | :--- | :--- |
| **Citizens (`people`) & Profile / Settings / Categories / Panchayat Profile** | **Good** | Natural document entities; `panchayat_profile`, `settings`, `work_statuses`, `categories`, and `denominations_json` map cleanly to structured JSON documents without rigid schema migrations. |
| **Applications (`work`) + Embedded Fee Split & Timeline** | **Good** | Each service application has rich portal metadata, fee-split fields, and can embed or reference timeline/status history cleanly without `ALTER TABLE` friction. |
| **Portal Wallets (`portal_wallets` + `wallet_transactions`)** | **Acceptable** | Atomic `$inc` updates (`{ current_balance: { $inc: -cost } }`) actually eliminate the current read-modify-write race; requires a multi-document transaction (replica set) to keep wallet balance + `wallet_transactions` + `work` in sync. |
| **Payments, Expenses & Udhar Ledger (`payments`, `expenses`)** | **Acceptable** | Simple flat documents, though cross-collection integrity (`person_id`, optional `work_id`, `RESTRICT` on delete) moves from DB-enforced foreign keys to application-layer checks + transactions. |
| **Daily Rojmel, Balance Sheet & Cross-Table Financial Reports** | **Poor** | `get_daily_rojmel()` and `balance_sheet` compute cumulative balances and multi-way reconciliations across 5–7 collections (`payments`, `expenses`, `work`, `wallet_transactions`, `panchayat_remittances`, `dept_work_orders`) with conditional sums and subqueries; SQL handles multi-table financial aggregations and strict relational accounting more naturally and reliably than MongoDB `$lookup` pipelines. |
| **Unified Multi-Entity Search (`SearchService`)** | **Acceptable** | `LIKE '%term%'` across 4 tables maps to Atlas Search or indexed `$regex` / text indexes, though MongoDB `$text` indexes do not natively support partial substring matching without Atlas Search / n-grams. |
