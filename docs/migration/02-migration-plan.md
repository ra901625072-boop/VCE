# Phase 1 — VCE Pali SQL-to-MongoDB Migration Plan

> **Basis**: Approved [Phase 0 Analysis](file:///d:/Projects/Personal%20project/VCE/docs/migration/01-analysis.md) + User Approval for **MongoDB Atlas M0** with best-fit project decisions locked in below.
> **Scope Note**: Analysis and planning only — no source code or databases have been modified.

---

## Locked-In Decisions & Project Assumptions (Tailored for Atlas M0)

### Approved Architectural Decisions
1. **Target Cluster & Tier — MongoDB 7.0/8.0 on Atlas M0 Free Tier (`ap-southeast-1` Singapore):** Matches Render's Singapore region (`render.yaml:10`) and free-tier budget (`render.yaml:9`). Replica set supports multi-document ACID transactions natively.
2. **Driver / ODM — `PyMongo 4.x` (synchronous) + existing Pydantic v2 schemas:** All 11 API routers, 10 services, and 9 pytest suites are synchronous (`def` + `TestClient`). PyMongo avoids an invasive `async/await` rewrite and keeps connection pooling lean (`maxPoolSize=10`) for M0's 500-connection limit.
3. **ID Strategy — Internal `ObjectId` (`_id`) + Preserved Integer `id: int` via `counters`:** `backend/schemas/*.py` (9 files), `backend/api/*.py` route params (`/{work_id: int}`), `frontend/src/types/index.ts` (`id: number`), and `apk/VCE_Pali.apk` all expect integer IDs. Using a pre-seeded `counters` collection preserves **100% API, frontend, and test compatibility** with zero breaking changes.
4. **Auth Hardening — Enforce `Depends(get_current_user)` on all business routes:** `frontend/src/api/client.ts:82-84` already sends `Authorization: Bearer <token>` on every API call, while `LoginPage.tsx:133` and `SettingsPage.tsx:432` use public `/download/apk`. Protecting all 10 business routers (keeping `/api/auth/login`, `/api/health`, `/download/apk`, `/api/download/apk`, `/api/apk/info` public) closes the unauthenticated API gap; `tests/conftest.py` overrides `get_current_user` (or injects a test JWT) for non-auth tests.

### Operational Assumptions (`ASSUMPTION:`)
- **ASSUMPTION 1 (Authoritative Source & Scale):** Live production data resides in **Supabase PostgreSQL** (`render.yaml:44`, `.env:16`) at single-center scale (< 50,000 rows, < 100 MB, well below M0's 512 MB cap), while `database/vce.db` is local dev/fallback (192 KB, 0 transactional rows).
- **ASSUMPTION 2 (Traffic Profile):** Single Pali e-Gram Kendra operator + Android WebView client (`PROJECT.md:21-22`), < 20 peak RPS, ~80% read / ~20% write.
- **ASSUMPTION 3 (Downtime Tolerance):** A scheduled **30–60 minute off-hours maintenance window** (night or Sunday) is acceptable.
- **ASSUMPTION 4 (Team & Timeline):** 1–2 engineers, 3–4 week delivery.

---

## A. Migration Strategy

### Comparison of Approaches

| Dimension | Big-Bang Cutover (with Shadow Validation) | Phased by Module | Dual-Write / Strangler Fig |
| :--- | :--- | :--- | :--- |
| **Downtime** | 30–60 min scheduled maintenance window | Multiple partial windows or cross-DB joins | Near-zero (< 1 min DNS/env flip) |
| **Engineering Effort** | **Low (2–3 weeks)** | High (4–6 weeks) | Very High (6–10 weeks) |
| **Cross-Table Reports (`Rojmel`, `Balance Sheet`, `Dashboard`)** | Clean — all 18 collections live in MongoDB together | **Broken/Complex** — `get_daily_rojmel` (`vce.py:574`) & `balance_sheet` (`report_service.py:281`) span 6–7 tables | Complex — requires dual-read parity reconciler across SQL & Mongo |
| **Data Consistency Risk** | Low — single freeze, deterministic ETL, full parity check before go-live | High — split source of truth during intermediate phases | High — dual-write partial failure / drift between Postgres and Mongo |
| **Rollback Simplicity** | **Instant** — re-point Render env / revert deployment back to Supabase Postgres | Hard — mixed writes across two DBs | Moderate — reverse CDC sync required if Mongo took writes |

### Recommendation: **Big-Bang Cutover with Pre-Cutover Shadow Dry-Runs**

Given **ASSUMPTION 5** (30–60 min off-hours window at a single Gram Panchayat center) and **ASSUMPTION 6** (1–2 engineers), **Big-Bang Cutover** is the clear winner:
- **Why**: VCE's core screens (`DashboardService` hitting 8 tables, `get_daily_rojmel` hitting 7 tables, `ReportService.balance_sheet` hitting 6 tables) are tightly coupled across the ledger. Splitting modules across PostgreSQL and MongoDB would force cross-database HTTP/Python joins and break atomic ledger invariants.
- **Trade-off**: Requires a brief freeze of writes (30–60 min) during final ETL and verification. Mitigated by running full dry-run ETL + parity tests against a clone before cutover night so final execution takes < 10 minutes.

```mermaid
flowchart LR
    A[1. Freeze Writes<br/>Render Maintenance / Read-Only] --> B[2. Snapshot & Extract<br/>Supabase Postgres -> JSONL]
    B --> C[3. Transform & Load<br/>MongoDB Atlas Bulk Upsert]
    C --> D[4. Parity & Checksum<br/>Counts, Ledger Sums, Rojmel]
    D -->|Pass| E[5. Deploy Mongo Backend<br/>Render Env + Code Cutover]
    D -->|Fail| F[Abort & Rollback<br/>Unfreeze Postgres]
    E --> G[6. Smoke Tests<br/>Web SPA + Android APK]
```

---

## B. Target MongoDB Data Model

### B.1 Collection Architecture & Embed vs. Reference Decisions

Following Rule 6, we avoid forcing nested mega-documents where financial ledger access patterns require independent date-range queries and cross-entity reporting.

| SQL Table(s) | MongoDB Collection | Strategy | Justification (Cardinality, Growth, Access Pattern, 16 MB Limit) |
| :--- | :--- | :--- | :--- |
| `users` | `users` | 1:1 Collection | Small bounded auth records (`1`–`10` operators). |
| `people` | `people` | Separate Collection (Referenced) | Citizens have unbounded `1:N` `work` and `payments` over years (especially `"Walk-in Citizen"`). `payments` & `work` are queried independently by date/status. Keeps `people` docs < 2 KB. |
| `work` | `work` | Separate Collection (Referenced to `people`, embeds `personSnapshot` + `receivedAmount`) | Queried by `status`, `deadline`, `createdAt`, `personId`. Embedding `personSnapshot` (`name`, `phone`, `village`) and cached `receivedAmount` eliminates `JOIN people` and `LEFT JOIN payments GROUP BY` on list/dashboard queries. |
| `payments` | `payments` | Separate Collection (Referenced to `people` and optional `work`) | Supports direct counter payments & direct Udhar (`workId: null`, `payment_service.py:41-51`). Queried heavily by `paymentDate` + `paymentMethod` for Rojmel and Balance Sheet. Embeds `personName` and `workTitle` snapshot. |
| `expenses` | `expenses` | Separate Collection (Referenced to `expense_categories` and optional `work`) | Queried independently by `expenseDate` + `categoryId` + `paymentMethod`. Embeds `categoryName` and `workTitle` snapshot. |
| `portal_wallets` | `portal_wallets` | Separate Collection (~4–20 docs) | Low-cardinality balance docs; updated atomically via `$inc` inside transactions. |
| `wallet_transactions` | `wallet_transactions` | **Separate Collection (NOT embedded in `portal_wallets`)** | Unbounded append-only ledger (one row per service debit + top-ups). Embedding in `portal_wallets` would cause unbounded array growth and hit the 16 MB limit. Adds explicit `paymentMethod` field to eliminate `notes LIKE '%cash%'` hack. |
| `dept_work_orders` | `dept_work_orders` | Separate Collection | Independent ₹20/unit Govt campaign tracker; queried by `claimStatus` and `disbursementDate`. |
| `panchayat_remittances` | `panchayat_remittances` | Separate Collection | Independent Talati royalty settlement log; queried by `remittanceDate`. |
| `rojmel_day_closes` | `rojmel_day_closes` | Separate Collection | One document per closed day; converts `denominations_json` string into native nested BSON object `denominations`. |
| `panchayat_profile` | `panchayat_profile` | Singleton Document (`_id: "default"`) | Always 1 center profile (`id = 1`). |
| `savings` | `savings` | Separate Collection | Independent goals list. |
| `activity_log` | `activity_log` | Separate Append-Only Collection | Unbounded audit stream. Separate collection avoids bloating `work`/`people` documents; adds optional `workId` so `work/{id}/timeline` needs no subquery. |
| `work_categories`, `work_statuses`, `payment_methods`, `expense_categories`, `settings` | Same 5 small collections | Separate Small Collections | Preserves 1:1 CRUD endpoints in `backend/api/settings.py` without array-element ID emulation. |

---

### B.2 Schemas, Target JSON Documents & Field Mappings

*(All monetary fields remain **integer paise** (`int64` / `bsonType: "long"` or `"int"`) to preserve zero floating-point error.)*

#### 1. `users`
- **Target Document Example**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60001",
  "legacyId": 1,
  "username": "akrajput2005",
  "usernameLower": "akrajput2005",
  "passwordHash": "e3b0c442...",
  "salt": "9f86d081...",
  "fullName": "Akshay Rajput",
  "role": "VCE Operator",
  "isActive": true,
  "createdAt": "2026-09-20T10:30:00Z"
}
```
- **Field Mapping**:

| SQL Column (`users`) | Mongo Field | Type Conversion | Default | Validation |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `_id` / `legacyId` | `INTEGER` -> `ObjectId` (+ `int` `legacyId`) | Auto | Unique `_id` |
| `username` | `username`, `usernameLower` | `TEXT` -> `string` (+ lowercase copy) | — | Required, unique on `usernameLower` |
| `password_hash` | `passwordHash` | `TEXT` -> `string` (strip legacy tuple chars in ETL) | — | Required, 64-char hex |
| `salt` | `salt` | `TEXT` -> `string` (strip legacy tuple chars in ETL) | — | Required, 32-char hex |
| `full_name` | `fullName` | `TEXT` -> `string` | `"Akshay Rajput"` | String |
| `role` | `role` | `TEXT` -> `string` | `"VCE Operator"` | String |
| `is_active` | `isActive` | `INTEGER (0/1)` -> `bool` | `true` | Boolean |
| `created_at` | `createdAt` | `TEXT` -> `ISODate` (`datetime`) | UTC now | Required date |

#### 2. `people`
- **Target Document Example**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60101",
  "legacyId": 1,
  "name": "કનુભાઈ પટેલ",
  "phone": "9427465591",
  "email": null,
  "company": null,
  "address": null,
  "notes": null,
  "tags": [],
  "village": "ભગવતી પરુ",
  "aadhaarLast4": "",
  "rationCardNo": "",
  "khataNo": "533",
  "citizenType": "Farmer",
  "isArchived": false,
  "createdAt": "2026-09-21T06:59:33Z",
  "updatedAt": "2026-09-21T06:59:33Z"
}
```
- **Field Mapping**:

| SQL Column (`people`) | Mongo Field | Type Conversion | Default | Validation |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `_id` / `legacyId` | `INTEGER` -> `ObjectId` (+ `int` `legacyId`) | Auto | Unique |
| `name` | `name` | `TEXT` -> `string` | — | Required, minLen 1, maxLen 200 |
| `phone`, `email`, `company`, `address`, `notes` | `phone`, `email`, `company`, `address`, `notes` | `TEXT` -> `string \| null` | `null` | Max lengths per `PersonBase` |
| `tags` | `tags` | `TEXT` (comma-sep) -> `array<string>` (or string if API preserved) | `[]` | Array of strings |
| `village`, `aadhaar_last4`, `ration_card_no`, `khata_no` | `village`, `aadhaarLast4`, `rationCardNo`, `khataNo` | `TEXT` -> `string` (`null` normalized to `""`) | `""` | String |
| `citizen_type` | `citizenType` | `TEXT` -> `string` | `"General"` | String |
| `is_archived` | `isArchived` | `INTEGER` -> `bool` | `false` | Boolean |
| `created_at`, `updated_at` | `createdAt`, `updatedAt` | `TEXT` -> `ISODate` | UTC now | Required date |

#### 3. `work`
- **Target Document Example**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60201",
  "legacyId": 1,
  "personId": "674a1f00a1b2c3d4e5f60101",
  "personSnapshot": {
    "name": "કનુભાઈ પટેલ",
    "phone": "9427465591",
    "village": "ભગવતી પરુ"
  },
  "title": "7/12 & 8-A Land Record Copy",
  "description": null,
  "category": "AnyRoR Land Records (7/12 & 8-A)",
  "agreedAmount": 2500,
  "receivedAmount": 2500,
  "status": "Completed / Delivered",
  "priority": "Medium",
  "startDate": "2026-09-20",
  "deadline": "2026-09-20",
  "completedDate": "2026-09-20",
  "notes": null,
  "serviceCategory": "AnyRoR Land Records (7/12 & 8-A)",
  "serviceName": "7/12 & 8-A Land Record Copy",
  "portalName": "AnyRoR",
  "tokenNo": "TK-20260920-4812",
  "ackNo": "",
  "portalCost": 500,
  "panchayatShare": 500,
  "vceCommission": 1500,
  "isArchived": false,
  "createdAt": "2026-09-20T06:00:00Z",
  "updatedAt": "2026-09-20T06:15:00Z"
}
```
- **Field Mapping**:

| SQL Column (`work`) | Mongo Field | Type Conversion | Default | Validation |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `_id` / `legacyId` | `INTEGER` -> `ObjectId` (+ `int` `legacyId`) | Auto | Unique |
| `person_id` | `personId` | `INTEGER FK` -> `ObjectId` | — | Required, must exist in `people` |
| *(joined `people`)* | `personSnapshot` | Embedded `{name, phone, village}` | — | Denormalized snapshot |
| `title`, `description`, `category`, `status`, `priority`, `notes` | `title`, `description`, `category`, `status`, `priority`, `notes` | `TEXT` -> `string \| null` | Per SQL | `title` required (1–255) |
| `agreed_amount`, `portal_cost`, `panchayat_share`, `vce_commission` | `agreedAmount`, `portalCost`, `panchayatShare`, `vceCommission` | `INTEGER` -> `int64` (paise) | `0` | `>= 0` |
| *(computed in SQL)* | `receivedAmount` | `int64` (paise), maintained via `$inc` | `0` | `>= 0` |
| `start_date`, `deadline`, `completed_date` | `startDate`, `deadline`, `completedDate` | `TEXT` -> `string (YYYY-MM-DD) \| null` | `null` | `^\d{4}-\d{2}-\d{2}$` |
| `service_category`, `service_name`, `portal_name`, `token_no`, `ack_no` | `serviceCategory`, `serviceName`, `portalName`, `tokenNo`, `ackNo` | `TEXT` -> `string` | `""` / `"General"` | String |
| `is_archived` | `isArchived` | `INTEGER` -> `bool` | `false` | Boolean |
| `created_at`, `updated_at` | `createdAt`, `updatedAt` | `TEXT` -> `ISODate` | UTC now | Required date |

*(Note: Keep `startDate`, `deadline`, `completedDate`, `paymentDate`, `expenseDate` as ISO `YYYY-MM-DD` strings because all VCE API date filters, Indian FY presets in `dates.py:32-80`, and Rojmel daybook queries operate on `YYYY-MM-DD` calendar dates in `Asia/Kolkata`, independent of UTC time-of-day. Lexicographical sorting and range comparisons `>=` / `<=` on `YYYY-MM-DD` are exact and index-friendly.)*

#### 4. `payments`
- **Target Document Example**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60301",
  "legacyId": 1,
  "personId": "674a1f00a1b2c3d4e5f60101",
  "personName": "કનુભાઈ પટેલ",
  "workId": "674a1f00a1b2c3d4e5f60201",
  "workTitle": "7/12 & 8-A Land Record Copy",
  "workStartDate": "2026-09-20",
  "amount": 2500,
  "paymentMethod": "Cash",
  "paymentMethodLower": "cash",
  "paymentStatus": "received",
  "transactionReference": null,
  "paymentDate": "2026-09-20",
  "paymentTime": "11:30:00",
  "notes": "Cash collected from citizen",
  "createdAt": "2026-09-20T06:00:00Z",
  "updatedAt": "2026-09-20T06:00:00Z"
}
```
- **Field Mapping**:

| SQL Column (`payments`) | Mongo Field | Type Conversion | Default | Validation |
| :--- | :--- | :--- | :--- | :--- |
| `id` | `_id` / `legacyId` | `INTEGER` -> `ObjectId` | Auto | Unique |
| `person_id` | `personId` | `INTEGER FK` -> `ObjectId` | — | Required |
| `work_id` | `workId` | `INTEGER FK \| NULL` -> `ObjectId \| null` | `null` | Nullable |
| *(joined)* | `personName`, `workTitle`, `workStartDate` | Denormalized snapshots | `null` | Updated on parent rename |
| `amount` | `amount` | `INTEGER` -> `int64` | — | `> 0` |
| `payment_method` | `paymentMethod`, `paymentMethodLower` | `TEXT` -> `string` (+ lowercase) | `"Cash"` | Required non-empty |
| `payment_status` | `paymentStatus` | `TEXT` -> `string` | `"received"` | Enum: `received`, `pending` |
| `transaction_reference`, `notes` | `transactionReference`, `notes` | `TEXT` -> `string \| null` | `null` | String |
| `payment_date`, `payment_time` | `paymentDate`, `paymentTime` | `TEXT` -> `string` | Today / Now | `YYYY-MM-DD`, `HH:MM(:SS)` |
| `created_at`, `updated_at` | `createdAt`, `updatedAt` | `TEXT` -> `ISODate` | UTC now | Required |

#### 5. `expenses`
- **Target Document Example**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60401",
  "legacyId": 1,
  "categoryId": "674a1f00a1b2c3d4e5f60901",
  "categoryName": "Paper Reams (A4 / Legal)",
  "workId": null,
  "workTitle": null,
  "title": "A4 JK Copier Paper Ream",
  "description": null,
  "amount": 32000,
  "paymentMethod": "Cash",
  "paymentMethodLower": "cash",
  "expenseDate": "2026-09-20",
  "expenseTime": "12:00:00",
  "vendor": "Ambica Stationery",
  "receiptRef": null,
  "notes": null,
  "isArchived": false,
  "createdAt": "2026-09-20T06:30:00Z",
  "updatedAt": "2026-09-20T06:30:00Z"
}
```
- **Field Mapping**: Maps `category_id` -> `categoryId` (`ObjectId | null`), `work_id` -> `workId` (`ObjectId | null`), `amount` -> `int64 (> 0)`, `payment_method` -> `paymentMethod` + `paymentMethodLower`, `expense_date`/`expense_time` -> `expenseDate`/`expenseTime`, `receipt_ref` -> `receiptRef`, `is_archived` -> `bool`, timestamps -> `ISODate`.

#### 6. `portal_wallets` & `wallet_transactions`
- **`portal_wallets` Document**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60501",
  "legacyId": 1,
  "portalName": "AnyRoR Land Records",
  "portalNameLower": "anyror land records",
  "currentBalance": 19500,
  "minAlertBalance": 10000,
  "lastRechargeDate": "2026-09-20",
  "updatedAt": "2026-09-20T06:15:00Z"
}
```
- **`wallet_transactions` Document**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60551",
  "legacyId": 1,
  "walletId": "674a1f00a1b2c3d4e5f60501",
  "portalName": "AnyRoR Land Records",
  "transactionType": "topup",
  "paymentMethod": "Cash",
  "amount": 20000,
  "balanceAfter": 20000,
  "referenceNo": "DRAWER-RECHARGE-01",
  "workId": null,
  "transactionDate": "2026-09-20",
  "notes": "[Cash] Cash from center drawer",
  "createdAt": "2026-09-20T06:10:00Z"
}
```
- **Key Improvement**: Adding explicit `paymentMethod` (`"Cash"` vs `"UPI"` / `"Online"`) populated from `WalletTopupRequest.payment_method` on write and parsed from `[cash]`/`cash` in `notes` during ETL removes fragile substring regex in Rojmel & Balance Sheet!

#### 7. `dept_work_orders`, `panchayat_remittances`, `rojmel_day_closes`, `panchayat_profile`, `savings`, `activity_log`, & Lookups
- **`dept_work_orders`**: Maps `dept_name`, `scheme_name`, `order_ref`, `target_units`, `completed_units`, `unit_rate` (default `2000`), `total_claim_amount`, `amount_received`, `tds_deducted`, `disallowed_amount`, `claim_status`, `order_date`, `submission_date`, `disbursement_date`, `notes`, `created_at`/`updated_at` -> camelCase fields (`int64` paise, `ISODate` timestamps).
- **`panchayat_remittances`**: Maps `amount` (`int64`), `payment_method` + `paymentMethodLower`, `remittance_date`, `talati_receipt_no`, `period_from`, `period_to`, `notes`, `created_at` (`ISODate`).
- **`rojmel_day_closes`**:
```json
{
  "_id": "674a1f00a1b2c3d4e5f60701",
  "legacyId": 1,
  "closeDate": "2026-09-18",
  "systemClosingCash": 100000,
  "physicalCashTotal": 100000,
  "cashVariance": 0,
  "denominations": { "500": 2 },
  "isLocked": true,
  "closedBy": "Amit Patel (VCE)",
  "notes": "Verified against physical cash drawer",
  "createdAt": "2026-09-18T14:00:00Z"
}
```
  - `denominations_json` (`TEXT`) converts to native BSON object `denominations`. `close_date` has a unique index.
- **`panchayat_profile`**: Singleton `_id: "default"`, camelCase fields (`district`, `taluka`, `gramPanchayat`, `centerId`, `vceName`, `vcePhone`, `talatiName`, `updatedAt`).
- **`savings`**: `title`, `targetAmount` (`int64`), `savedAmount` (`int64`), `targetDate`, `notes`, `createdAt`, `updatedAt`.
- **`activity_log`**: `timestamp` (`ISODate`), `entityType`, `entityId` (`ObjectId` or `int`), `legacyEntityId` (`int` from ETL), `workId` (`ObjectId | null`, populated for both `work` and `payment` activities linked to a work item), `action`, `description`.
- **Lookups (`work_categories`, `work_statuses`, `payment_methods`, `expense_categories`, `settings`)**:
  - Same field structure (`name`, `isDefault` bool, `isSystem` bool, `color`, `sortOrder`, `createdAt` `ISODate`), with `settings` using `_id: <key>` (e.g. `"app_title"`, `"vce_min_govt_rate"`) so key lookups are instant `_id` point reads.

#### Pydantic v2 Document Base Model Example (`backend/database/models.py`)
```python
from typing import Annotated, Any, Optional
from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field, BeforeValidator

def _validate_object_id(v: Any) -> ObjectId:
    if isinstance(v, ObjectId):
        return v
    if isinstance(v, str) and ObjectId.is_valid(v):
        return ObjectId(v)
    raise ValueError(f"Invalid ObjectId: {v}")

PyObjectId = Annotated[ObjectId, BeforeValidator(_validate_object_id)]

class MongoDoc(BaseModel):
    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True)
    mongo_id: Optional[PyObjectId] = Field(default=None, alias="_id")
    id: int  # Preserved SQL-compatible integer ID via `counters` collection
```

---

### B.3 ID Strategy (**LOCKED IN: Internal `ObjectId` + Preserved Integer `id` via `counters`**)

| Aspect | **Selected: Preserved Integer `id` + Internal `_id: ObjectId`** | Rejected Alternative: Hex String `ObjectId` in API |
| :--- | :--- | :--- |
| **MongoDB `_id`** | Native `ObjectId` | Native `ObjectId` |
| **API `id` & FK fields** | Preserved `id: int`, `person_id: int`, `work_id: Optional[int]` via `counters` collection | `str` (`ObjectId` hex) across all schemas & TS types |
| **How IDs are generated** | `counters` collection (`{ _id: "work", seq: N }`) pre-seeded in `init_mongo()` and incremented atomically via `find_one_and_update(..., {"$inc": {"seq": 1}}, return_document=ReturnDocument.AFTER)` | `ObjectId()` |
| **Pros** | **Zero breaking changes** to `backend/schemas/*.py`, `backend/api/*.py` int path params, `frontend/src/types/index.ts`, `apk/VCE_Pali.apk`, or pytest assertions | No `counters` doc lookup on insert |
| **Cons / Trade-off** | 1 extra atomic `find_one_and_update` per insert (< 2 ms at < 20 RPS; run sequence fetch before opening multi-doc transaction to avoid write-conflicts on `counters`) | Requires coordinated rewrite of 9 Pydantic schemas, 11 API routers, TS types, and all 9 test suites |

*Note: All reference fields (`personId`, `workId`, `walletId`, `categoryId`) store the integer `id` matching the parent collection's unique `{ id: 1 }` index, ensuring 1:1 parity with SQL queries and zero serialization friction.*

---

### B.4 Query-Driven Index Plan

Every index below maps directly to verified queries in Phase 0 (plus `{ id: 1 }` unique index on every sequence-backed collection):

| Collection | Index Definition | Type | Source Query Justifying Index |
| :--- | :--- | :--- | :--- |
| *All 16 sequence-backed collections* | `{ id: 1 }` | Unique | Point lookups & API compatibility (`GET /api/*/{id}`) |
| `users` | `{ usernameLower: 1 }` | Unique | `auth_service.py:19,82` (`LOWER(username) = LOWER(?)`) |
| `people` | `{ isArchived: 1, name: 1 }` | Compound | `person_service.py:55-63` (`WHERE is_archived = 0 ORDER BY name ASC`) |
| `people` | `{ phone: 1 }`, `{ village: 1 }` | Single | `person_service.py:60` search filters |
| `work` | `{ isArchived: 1, createdAt: -1 }` | Compound | `work_service.py:155,179`, `report_service.py:151` |
| `work` | `{ personId: 1, isArchived: 1, createdAt: -1 }` | Compound | `person_service.py:124-133`, `queries.py:45-52` |
| `work` | `{ isArchived: 1, status: 1, deadline: 1 }` | Compound | `dashboard_service.py:52,257,271` (today's work & upcoming deadlines) |
| `work` | `{ tokenNo: 1 }` | Partial (`tokenNo != ""`) | `work_service.py:175` token search |
| `payments` | `{ paymentDate: -1, paymentTime: -1 }` | Compound | `payment_service.py:172`, `dashboard_service.py:286`, `report_service.py:39` |
| `payments` | `{ personId: 1, paymentDate: -1, paymentTime: -1 }` | Compound | `person_service.py:140-147`, `queries.py:60-68` |
| `payments` | `{ workId: 1, paymentDate: 1, paymentTime: 1 }` | Compound | `work_service.py:245-251`, `queries.py:27` |
| `payments` | `{ paymentStatus: 1, paymentMethodLower: 1, paymentDate: 1 }` | Compound | `dashboard_service.py:24-35,60-71`, `vce.py:580-645`, `report_service.py:283-289` |
| `payments` | `{ amount: 1 }` | Single | `search_service.py:121-126` |
| `expenses` | `{ isArchived: 1, expenseDate: -1, expenseTime: -1 }` | Compound | `expense_service.py:104`, `dashboard_service.py:292-300`, `vce.py:597-662` |
| `expenses` | `{ categoryId: 1, expenseDate: -1 }` | Compound | `expense_service.py:78-92`, `dashboard_service.py:179-192` |
| `expenses` | `{ workId: 1, expenseDate: 1 }` | Compound | `work_service.py:254-260` |
| `portal_wallets` | `{ portalNameLower: 1 }` | Unique | `vce.py:338-352`, `work_service.py:29-33` |
| `wallet_transactions` | `{ walletId: 1, _id: -1 }` | Compound | `vce.py:394-396` |
| `wallet_transactions` | `{ transactionType: 1, transactionDate: 1, paymentMethod: 1 }` | Compound | `vce.py:608-673`, `report_service.py:285,292` |
| `wallet_transactions` | `{ referenceNo: 1, transactionType: 1 }` | Partial (`referenceNo != null`) | `work_service.py:21-24` idempotency guard |
| `dept_work_orders` | `{ claimStatus: 1, _id: -1 }`, `{ disbursementDate: 1 }` | Single | `dashboard_service.py:306,339,368`, `vce.py:591,646` |
| `panchayat_remittances` | `{ remittanceDate: -1, _id: -1 }` | Compound | `vce.py:501-504,619-684` |
| `rojmel_day_closes` | `{ closeDate: 1 }` | Unique | `vce.py:532,549-562` |
| `activity_log` | `{ workId: 1, timestamp: 1 }`, `{ entityType: 1, entityId: 1, timestamp: 1 }` | Compound | `work_service.py:263-271` |
| Lookups (`work_categories`, `work_statuses`, `payment_methods`, `expense_categories`) | `{ name: 1 }` | Unique | `migrations.py:46,54,63,71` |

---

## C. Logic Translation

### C.1 JOINs → Denormalize vs. `$lookup` & Consistency Cost

| SQL JOIN | MongoDB Strategy | Consistency Cost & Mitigation |
| :--- | :--- | :--- |
| `work JOIN people` (`work_service.py:148`, `queries.py:26`) | **Denormalize** `personSnapshot: { name, phone, village }` inside `work` | **Cost**: Updating `people.name/phone/village` must execute `db.work.updateMany({ personId }, { $set: { "personSnapshot.name": ... } })` inside the same `PersonService.update` transaction. |
| `payments JOIN people LEFT JOIN work` (`payment_service.py:109-112`) | **Denormalize** `personName`, `workTitle`, `workStartDate` inside `payments` | **Cost**: `PersonService.update` and `WorkService.update` propagate title/name changes via `updateMany` inside their transaction. |
| `expenses LEFT JOIN expense_categories LEFT JOIN work` (`expense_service.py:41-44`) | **Denormalize** `categoryName` and `workTitle` inside `expenses` | **Cost**: `WorkService.update` propagates `title`; category renames aren't exposed in API (`settings.py`), delete sets `categoryId: null`. |
| `work LEFT JOIN payments GROUP BY w.id` (`queries.py:27`, `work_service.py:149`) | **Denormalize** `receivedAmount` on `work` (updated atomically via `$inc` when linked payment changes) | **Cost**: Every `PaymentService.create/update/delete` with a `workId` MUST run in a transaction and `$inc` `work.receivedAmount` (+ nightly/admin reconciliation check). |
| `PersonService.list_all` N+1 (`person_service.py:66-70`) | **Replace N+1 with 2 batch `$group` aggregations** (`work` by `personId` + `payments` by `personId`) merged in Python | **Zero consistency cost** — fixes the existing $1+2N$ SQL N+1 bottleneck in MongoDB! |
| `WorkService.get_timeline` (`activity_log` subquery, `work_service.py:263-271`) | Store `workId` directly on `activity_log` for both `work` and `payment` events | Eliminates nested subquery `IN (SELECT id FROM payments WHERE work_id = ?)`. |

### C.2 Aggregation Pipelines for Key Reports & Queries

#### 1. `DashboardService`: Outstanding Udhar & Period Revenue (`dashboard_service.py:59-121`)
```python
# Total Pending Udhar from active non-cancelled work
work_udhar_pipeline = [
    {"$match": {"isArchived": False, "status": {"$nin": ["Cancelled", "Cancelled / Rejected"]}}},
    {"$project": {"pending": {"$max": [0, {"$subtract": ["$agreedAmount", "$receivedAmount"]}]}}},
    {"$group": {"_id": None, "totalPending": {"$sum": "$pending"}}}
]

# Today's & Period Revenue via $facet in one round-trip
pay_facet_pipeline = [
    {"$match": {"paymentStatus": "received"}},
    {"$facet": {
        "today": [
            {"$match": {"paymentDate": today}},
            {"$group": {
                "_id": None,
                "rev": {"$sum": {"$cond": [{"$ne": ["$paymentMethodLower", "udhar"]}, "$amount", 0]}},
                "cashRev": {"$sum": {"$cond": [{"$eq": ["$paymentMethodLower", "cash"]}, "$amount", 0]}},
                "upiRev": {"$sum": {"$cond": [{"$not": [{"$in": ["$paymentMethodLower", ["cash", "udhar"]]}]}, "$amount", 0]}}
            }}
        ],
        "period": [
            {"$match": {"paymentMethodLower": {"$ne": "udhar"}, **date_filter}},
            {"$group": {"_id": None, "rev": {"$sum": "$amount"}}}
        ],
        "byMethod": [
            {"$match": date_filter},
            {"$group": {"_id": "$paymentMethod", "amount": {"$sum": "$amount"}, "count": {"$sum": 1}}},
            {"$sort": {"amount": -1}}
        ]
    }}
]
```

#### 2. `ReportService`: `person_wise` Summary (`report_service.py:83-138`) & `PersonService.list_all`
```python
# Batch aggregate work & payments across all active people (eliminates N+1)
work_agg = list(db.work.aggregate([
    {"$match": {"isArchived": False}},
    {"$group": {
        "_id": "$personId",
        "workCount": {"$sum": 1},
        "workAgreed": {"$sum": {"$cond": [{"$nin": ["$status", ["Cancelled", "Cancelled / Rejected"]]}, "$agreedAmount", 0]}},
        "completedCount": {"$sum": {"$cond": [{"$in": ["$status", ["Completed", "Completed / Delivered"]]}, 1, 0]}},
        "activeCount": {"$sum": {"$cond": [{"$nin": ["$status", ["Completed", "Completed / Delivered", "Cancelled", "Cancelled / Rejected"]]}, 1, 0]}}
    }}
]))
pay_agg = list(db.payments.aggregate([
    {"$group": {
        "_id": "$personId",
        "totalReceived": {"$sum": {"$cond": [
            {"$and": [{"$eq": ["$paymentStatus", "received"]}, {"$ne": ["$paymentMethodLower", "udhar"]}]},
            "$amount", 0
        ]}},
        "directUdhar": {"$sum": {"$cond": [
            {"$and": [{"$eq": ["$paymentMethodLower", "udhar"]}, {"$eq": ["$workId", None]}]},
            "$amount", 0
        ]}},
        "directReceived": {"$sum": {"$cond": [
            {"$and": [{"$eq": ["$paymentStatus", "received"]}, {"$ne": ["$paymentMethodLower", "udhar"]}, {"$eq": ["$workId", None]}]},
            "$amount", 0
        ]}},
        "lastPaymentDate": {"$max": "$paymentDate"}
    }}
]))
```

#### 3. `get_daily_rojmel()` Prior & Today Cash/Bank Split (`backend/api/vce.py:579-735`)
```python
# Single aggregation on payments using $facet for prior (< date_str) and today (== date_str)
rojmel_pay_pipeline = [
    {"$match": {"paymentStatus": "received", "paymentDate": {"$lte": date_str}}},
    {"$facet": {
        "prior": [
            {"$match": {"paymentDate": {"$lt": date_str}}},
            {"$group": {
                "_id": None,
                "cashIn": {"$sum": {"$cond": [{"$eq": ["$paymentMethodLower", "cash"]}, "$amount", 0]}},
                "onlineIn": {"$sum": {"$cond": [{"$not": [{"$in": ["$paymentMethodLower", ["cash", "udhar"]]}]}, "$amount", 0]}}
            }}
        ],
        "today": [
            {"$match": {"paymentDate": date_str}},
            {"$group": {
                "_id": None,
                "cashIn": {"$sum": {"$cond": [{"$eq": ["$paymentMethodLower", "cash"]}, "$amount", 0]}},
                "upiIn": {"$sum": {"$cond": [{"$in": ["$paymentMethodLower", ["online", "upi", "bank transfer"]]}, "$amount", 0]}}
            }}
        ]
    }}
]
```
*(Same `$facet` pattern applies to `expenses`, `wallet_transactions`, and `panchayat_remittances`, cutting Rojmel from ~14 queries down to ~7 parallelizable/single-pass aggregations).*

### C.3 Multi-Document ACID Transactions & Atomic Operations

Because **Atlas Replica Sets support multi-document transactions**, translate SQL `with get_db() as conn:` boundaries as follows:

```python
with client.start_session() as session:
    with session.start_transaction():
        # 1. Atomically debit wallet (fixes existing SQL read-modify-write race!)
        wallet = db.portal_wallets.find_one_and_update(
            {"_id": wallet_id},
            {"$inc": {"currentBalance": -cost}, "$set": {"updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session
        )
        # 2. Insert wallet transaction + activity log inside same session
        db.wallet_transactions.insert_one({..., "balanceAfter": wallet["currentBalance"]}, session=session)
        db.activity_log.insert_one({...}, session=session)
```

Transactions are **required** for:
1. `WorkService.create` / `WorkService.update` -> `_deduct_portal_wallet` (`work` + `portal_wallets` + `wallet_transactions` + `activity_log`).
2. `topup_portal_wallet` (`portal_wallets` `$inc` + `wallet_transactions` + `activity_log`).
3. `PaymentService.create` / `update` / `delete` (auto-create `people` if needed + `payments` + `$inc` `work.receivedAmount` + `activity_log`).
4. `PersonService.delete(cascade=True)` & `WorkService.delete(cascade=True)` (multi-collection delete + `activity_log`).
5. `PersonService.update` / `WorkService.update` when `name`/`phone`/`village`/`title` changes (fan-out `updateMany` to snapshots).

**Important Fix**: Eliminate the nested `get_db()` calls found in `PaymentService.create` (`payment_service.py:33,44`) and `close_rojmel_day` (`vce.py:545`) by passing `session: Optional[ClientSession] = None` into internal service helpers.

### C.4 Triggers, Views & DB Constraints Translation

- **SQL Triggers / Stored Procedures / Views**: None exist in source DB (`0` in Phase 0), so no trigger/view migration is needed.
- **Unique & `$jsonSchema` Validators**:
  - Apply MongoDB `$jsonSchema` validation (`validationLevel: "strict"`, `validationAction: "error"`) on `users`, `people`, `work`, `payments`, `expenses`, `portal_wallets`, `wallet_transactions`, `dept_work_orders`, `panchayat_remittances`, `rojmel_day_closes` enforcing required fields, `bsonType: ["int", "long"]` for paise amounts, `minimum: 0` (or `> 0` via app + schema `minimum: 1` for payments/expenses).
  - Replace SQL `ON DELETE RESTRICT` (`work.person_id`, `payments.person_id`) with explicit count checks inside the delete transaction (`db.work.count_documents({"personId": pid})`, `db.payments.count_documents({"personId": pid})`).
  - Replace SQL `ON DELETE SET NULL` (`payments.work_id`, `expenses.work_id`, `expenses.category_id`) with `updateMany(..., {"$set": {"workId": None}})` inside the delete transaction when hard-deleting.
  - Replace SQL `ON DELETE CASCADE` (`wallet_transactions.wallet_id`) with `deleteMany({"walletId": wid})` inside wallet delete (if added).

---

## D. Code Change Inventory

| File | Required Change | Complexity | Risk |
| :--- | :--- | :---: | :---: |
| `requirements.txt` | Add `pymongo>=4.8.0,<5.0.0`, `dnspython>=2.6.0`; keep `psycopg2-binary` temporarily for ETL/rollback, remove post-cutover | **S** | Low |
| `backend/core/config.py`, `.env.example`, `render.yaml` | Add `MONGODB_URI`, `MONGODB_DB_NAME`, `DB_BACKEND` (`mongodb \| postgres \| sqlite`), remove committed plaintext secrets | **S** | Medium |
| `backend/database/connection.py` | Replace `PostgresConnectionAdapter`/`sqlite3` with singleton `MongoClient` (`maxPoolSize=10`, `minPoolSize=1`, `tz_aware=True`, `retryWrites=True`), `get_mongo_db()`, and `mongo_transaction()` session helper | **M** | Medium |
| `backend/database/migrations.py` | Replace `SCHEMA_SQL` with `init_mongo()` creating all indexes (`create_indexes`), `$jsonSchema` validators, pre-seeded `counters` docs, and idempotent seed upserts | **M** | Low |
| `backend/database/queries.py` | Replace SQL helpers (`log_activity`, `get_work_with_balances`, `get_person_financial_summary`, `next_seq_id`) with PyMongo helpers accepting optional `session` | **M** | Medium |
| `backend/schemas/*.py` (9 files) | **No ID type changes needed** (`id: int` preserved via `counters`) | **—** | None |
| `backend/api/*.py` (10 business routers) | Enforce `dependencies=[Depends(get_current_user)]` on all business routers (except `auth/login`, `health`, and `/download/apk` routes) | **S** | Low |
| `backend/services/auth_service.py` | Query `db.users.find_one({"usernameLower": username.lower()})` | **S** | Low |
| `backend/services/person_service.py` | Rewrite CRUD, `get_full_detail`, cascade/archive delete (with transaction), and batch aggregation replacing N+1 `list_all` | **M** | Medium |
| `backend/services/work_service.py` | Rewrite CRUD, atomic `_deduct_portal_wallet` (`find_one_and_update` + session), `get_timeline`, and cascade/archive delete | **M** | High |
| `backend/services/payment_service.py` | Rewrite CRUD, walk-in/auto-create citizen inside shared `session`, atomic `$inc` on `work.receivedAmount`, snapshot sync | **M** | High |
| `backend/services/expense_service.py` | Rewrite CRUD with `categoryName`/`workTitle` denormalization & `$regex` filter | **S** | Low |
| `backend/services/savings_service.py` | Rewrite simple CRUD + `log_activity` | **S** | Low |
| `backend/services/settings_service.py` | Rewrite category/status/method/config CRUD (`upsert` on `settings._id`) | **S** | Low |
| `backend/services/dashboard_service.py` | Rewrite ~19 SQL queries into batched `$facet` / `$group` aggregation pipelines | **L** | High |
| `backend/services/report_service.py` | Rewrite all 11 report branches (`revenue`, `expense`, `person_wise`, `work_wise`, `outstanding`, `dept_claims`, `panchayat_share`, `payment_method`, `balance_sheet`, `accrual_pnl`, `profit`) | **L** | High |
| `backend/services/search_service.py` | Rewrite dynamic multi-entity search using Mongo `$regex` (escaped) + range filters | **M** | Medium |
| `backend/api/vce.py` | Extract direct SQL into a new `backend/services/vce_service.py` using PyMongo aggregations (`get_daily_rojmel`, `close_rojmel_day`, wallets, dept orders, remittances, profile) | **L** | High |
| `backend/main.py` | Update `lifespan` to call `init_mongo()`, update `/api/health` to run `db.command("ping")` | **S** | Low |
| `frontend/src/types/index.ts`, `frontend/src/api/client.ts` | **Zero changes required** (`id: number` and `/api/*` contract preserved via `counters`) | **—** | None |
| `scripts/seed_database.py`, `backup_database.py`, `reset_database.py`, `verify_project.py` | Update to MongoDB (`mongodump`/PyMongo seed/collection+index verification); archive Postgres migration scripts | **M** | Low |
| `tests/conftest.py` & `tests/**/*.py` | Update `temp_db` fixture to ephemeral MongoDB test database (drop DB per test) and verify all 9 test suites pass | **M** | Medium |

---

## E. ETL Design

### E.1 Extract, Transform & Load Pipeline (`scripts/etl_sql_to_mongo.py`)

1. **Extract**: Connect read-only to authoritative **Supabase PostgreSQL** (`DATABASE_URL`, or fallback `database/vce.db` for dry-runs) and stream rows ordered by `id ASC` in chunks of `1,000`.
2. **Transform Rules**:
   - **ID Mapping & Counters**: Preserve `id: int` directly from SQL `id` (with deterministic 24-hex `_id: ObjectId` seeded by `(table_code, sql_id)` so re-runs produce identical `_id`s), and set `counters[_id=collection].seq = MAX(id)` at the end of load. Preserves all `personId`, `workId`, `walletId`, `categoryId` integer links verbatim.
   - **Timestamps**: Parse `"%Y-%m-%d %H:%M:%S"` (UTC) -> timezone-aware UTC `datetime` (`ISODate`). Fallback to `datetime.now(timezone.utc)` if null/malformed (logged as warning).
   - **Calendar Dates**: Keep `start_date`, `deadline`, `completed_date`, `payment_date`, `expense_date`, `remittance_date`, `close_date`, `order_date`, `submission_date`, `disbursement_date`, `transaction_date`, `last_recharge_date`, `target_date` as validated `YYYY-MM-DD` strings.
   - **Booleans**: `is_active`, `is_archived`, `is_default`, `is_system`, `is_locked` (`0/1` -> `bool`).
   - **Auth Cleanup**: Strip legacy tuple formatting `(hash,salt)` on `users.password_hash` and `users.salt` matching `backend/core/security.py:34-40`.
   - **Null Normalization**: Convert `None` on `people.{village, aadhaar_last4, ration_card_no, khata_no}` and `work.{service_name, portal_name, token_no, ack_no}` to `""`.
   - **Structured Fields**:
     - `rojmel_day_closes.denominations_json` -> `json.loads()` -> BSON dict `denominations` (fallback `{}` on parse error).
     - `wallet_transactions.paymentMethod`: derive `"Cash"` if `"[cash]"` or `"cash"` in `notes.lower()`, else `"UPI"`.
     - `work.receivedAmount`: precompute from `payments` (`payment_status == 'received' AND lower(payment_method) != 'udhar'`) during transform.
     - `activity_log.workId`: resolve `workId` for `entity_type == 'work'` (`id_map['work'][entity_id]`) and `entity_type == 'payment'` (via payment's `work_id`).
3. **Dirty Data & Orphan Handling**:
   - **Orphaned FKs**: If `work.person_id` or `payments.person_id` is missing from `people`, quarantine row to `etl_quarantine.jsonl` and halt before cutover; if optional `payments.work_id`, `expenses.work_id`, or `expenses.category_id` is orphaned, set to `None` and log warning.
   - **Duplicate `token_no`**: Preserve existing historical strings (`tokenNo` index is non-unique), while new app writes use `TK-YYYYMMDD-HHMMSS-<rand4>` to prevent millisecond collisions.
4. **Dependency-Ordered Load & Idempotency**:
   - **Load Order**:
     1. `users`, `panchayat_profile`, `settings`, `work_categories`, `work_statuses`, `payment_methods`, `expense_categories`, `portal_wallets`, `savings`, `dept_work_orders`, `panchayat_remittances`, `rojmel_day_closes`
     2. `people`
     3. `work` (resolves `personId`, `personSnapshot`, `receivedAmount`)
     4. `payments` (resolves `personId`, `workId`, snapshots)
     5. `expenses` (resolves `categoryId`, `workId`, snapshots)
     6. `wallet_transactions` (resolves `walletId`, `workId`)
     7. `activity_log` (resolves `entityId`, `workId`)
   - **Batch Size & Idempotency**: `bulk_write` with `ReplaceOne({"id": row["id"]}, doc, upsert=True)` (or `{"_id": row["key"]}` for `settings`) in batches of **500** documents, followed by `counters` sync (`$max: {"seq": max_id}`). Safe to re-run indefinitely without duplicates.
5. **CDC / Incremental Sync**: Not needed under the recommended **Big-Bang** strategy. *(If zero-downtime is chosen instead, add `updated_at`-based incremental polling or Postgres logical replication via Debezium -> Kafka/Python consumer).*

---

## F. Data & Query Validation

Run an automated reconciliation script (`scripts/validate_mongo_migration.py`) before flipping traffic:

1. **Row vs. Document Count Reconciliation**: Exact equality across all 18 collections vs. SQL tables.
2. **Financial Invariant & Checksum Parity** (all values in integer paise):
   - `SUM(work.agreed_amount)`, `SUM(work.portal_cost)`, `SUM(work.panchayat_share)`, `SUM(work.vce_commission)`
   - `SUM(payments.amount)` grouped by `(payment_status, LOWER(payment_method))`
   - `SUM(expenses.amount)` for `is_archived = 0`
   - `SUM(portal_wallets.current_balance)` and per-wallet `current_balance`
   - `SUM(dept_work_orders.total_claim_amount)`, `amount_received`, `tds_deducted`, `disallowed_amount`
   - `SUM(panchayat_remittances.amount)`
   - Verify `work.receivedAmount` matches sum of linked received non-Udhar payments for 100% of `work` docs.
3. **Referential Integrity Checks**: Zero dangling `work.personId`, `payments.personId`, `payments.workId`, `expenses.categoryId`, `wallet_transactions.walletId`.
4. **Top Query Parity Diff**: Execute identical HTTP/service calls against SQL backend and MongoDB backend and diff JSON responses (ignoring `_id` format if changed) for:
   - `GET /api/dashboard?preset=all` and `preset=this_month`
   - `GET /api/vce/rojmel` (for today + 3 historical dates)
   - `GET /api/reports?type=balance_sheet`, `accrual_pnl`, `person_wise`, `outstanding`
   - `GET /api/people` and `GET /api/search?min_amount=1000`

---

## G. Testing Plan

1. **Unit & Accounting Integrity Tests**:
   - Update `tests/conftest.py` (`temp_db`) to spin up an isolated MongoDB database (`vce_test_<uuid>`) on a local MongoDB 7/8 container or Atlas test cluster and `drop_database()` in teardown. *(Do NOT rely solely on `mongomock` because `mongomock` lacks multi-document transactions and full `$facet` parity).*
   - Run full existing pytest suite (`tests/backend/test_accounting_integrity.py`, `test_auth.py`, `test_expenses.py`, `test_payments.py`, `test_people.py`, `test_reports.py`, `test_vce_features.py`, `test_work.py`, `tests/integration/test_work_payment_flow.py`).
   - Add new concurrency tests: parallel `topup_portal_wallet` and `_deduct_portal_wallet` calls verifying zero lost updates.
2. **Load Benchmark (SQL vs. MongoDB)**:
   - Seed 10,000 `people`, 25,000 `work`, 35,000 `payments`, 5,000 `expenses` in staging and benchmark p50/p95 latency on:
     - `GET /api/dashboard` (target < 150 ms)
     - `GET /api/vce/rojmel` (target < 120 ms)
     - `GET /api/people` (expected dramatic improvement over SQL N+1)
     - `GET /api/reports?type=balance_sheet` (target < 200 ms)
3. **Failure & Rollback Drills**:
   - Simulate transaction abort mid-`_deduct_portal_wallet` (verify `portal_wallets.currentBalance` is unchanged and no `wallet_transactions` row is written).
   - Practice full rollback from Render MongoDB deployment back to Supabase PostgreSQL in staging in < 5 minutes.

---

## H. Cutover Runbook

### Pre-Cutover (T-24h to T-1h)
1. Provision MongoDB Atlas cluster, create DB user, configure TLS + Render outbound IP/network access, rotate exposed `SECRET_KEY` and operator credentials.
2. Run `init_mongo()` to create all indexes and `$jsonSchema` validators.
3. Run dry-run `etl_sql_to_mongo.py` + `validate_mongo_migration.py` against a Supabase snapshot; verify 100% parity.

### Cutover Window (T-0, ~30–45 min off-hours)
4. **Freeze writes**: Enable maintenance mode / temporarily disable write routes or pause Render service.
5. **Final Backup**: Take Supabase `pg_dump` backup and local snapshot.
6. **Final ETL**: Run `python scripts/etl_sql_to_mongo.py --source postgres --target-env prod`.
7. **Run Validation**: Run `python scripts/validate_mongo_migration.py`; inspect report.
8. **Go / No-Go Check** (ALL must be GREEN):
   - [ ] 0 quarantined orphan records; 18/18 collection counts match 100%.
   - [ ] All financial checksums (`total_assets == total_liabilities + equity`, `total_pending_udhar`, wallet balances, cash-in-hand) match to `0` paise delta.
   - [ ] `GET /api/health` returns `{"status": "ok", "database": "mongodb"}` with DB ping < 100 ms.
   - [ ] Smoke test login (`POST /api/auth/login`), create+read+delete test work/payment, and Rojmel tally pass.
9. **Flip Live**: Update Render env (`DB_BACKEND=mongodb`, `MONGODB_URI=...`), deploy MongoDB backend branch (+ Vercel frontend if IDs changed to `str`).
10. **Monitor**: Watch Render logs, API 4xx/5xx rates, and Atlas metrics for 30 minutes; verify Android APK connectivity.

### Rollback Triggers & Procedure
- **Triggers**: Any parity discrepancy > 0 paise, > 1% API 5xx errors in first 30 min, transaction failures, or broken Rojmel/Balance Sheet render.
- **Procedure (before new writes accrue — Point of No Return = first real operator write post-cutover)**:
  1. Revert Render `DB_BACKEND=postgres` (or redeploy previous Render commit) and restore `vercel.json` / frontend if changed.
  2. Re-enable traffic; Supabase PostgreSQL remains untouched as warm fallback for 7 days.
  *(Once real production writes occur on MongoDB after cutover, rolling back requires reverse-exporting new Mongo writes into Postgres).*

---

## I. Operations, Topology, Backup & Security (**Atlas M0 Tailored**)

- **Topology**: MongoDB Atlas **M0 Free Tier 3-Node Replica Set** in **`ap-southeast-1` (Singapore)** to colocate with Render (`render.yaml:10`) for low single-digit ms latency. **Sharding is NOT supported on M0 and NOT justified** at single-center scale. *(Upgrade trigger to Atlas M10: storage > 350 MB / 70% of M0's 512 MB cap, sustained CPU throttling, or multi-center SaaS expansion where `{ centerId: 1, createdAt: 1 }` would serve as shard key).*
- **M0 Resource Guardrails**:
  - Set `maxPoolSize=10, minPoolSize=1, maxIdleTimeMS=60000` in `MongoClient` to respect M0's **500-connection ceiling** across Render instances.
  - Use batched `$facet` aggregations (Section C.2) to stay well within M0's shared vCPU / 100 ops/sec burst profile.
  - Keep `activity_log` docs compact (~150 bytes); do **not** apply auto-TTL deletion so financial audit history (`AUD-003`) stays intact, and monitor storage at 70% (350 MB).
- **Backups & Restore (Critical for M0)**:
  - **Atlas M0 does NOT include automated Cloud Backups.** Replace `scripts/backup_database.py` (`shutil.copy2`) with an automated `mongodump --uri="$MONGODB_URI" --archive=database/backups/vce_<ts>.gz --gzip` script triggered daily via GitHub Actions (encrypted artifact/private storage) or local Windows Task Scheduler, plus monthly `mongorestore` restore drills.
- **Monitoring & Alerts**:
  - Atlas M0 alerts: Connections > 400 (80%), Storage > 350 MB (70%), Slow Queries > 200 ms.
  - App health: `GET /api/health` executes `db.command("ping")` with latency reporting.
- **Security Hardening**:
  - **CRITICAL**: Rotate the committed `SECRET_KEY`, `DEFAULT_OPERATOR_PASS`, and Supabase password currently exposed in `.env:7-16`, `render.yaml:25,44`, and `backend/core/config.py:22,29`.
  - Enforce SCRAM-SHA-256 auth with least-privilege Atlas role (`readWrite` on `vce` DB only) and TLS 1.2+ (`tls=true`).
  - **Render Free + M0 Network Note**: Render Free Tier does not provide static outbound IPs and Atlas M0 does not support VPC peering/PrivateLink. Configure Atlas Network Access with strong 32-char credentials + TLS (`0.0.0.0/0` only if Render dynamic IPs require it; upgrade to Render paid static outbound IPs + Atlas IP allowlist or M10 VPC peering if strict IP isolation is required).
  - Enforce `Depends(get_current_user)` globally on all 10 business routers (keeping `/api/auth/login`, `/api/health`, `/download/apk`, `/api/download/apk`, `/api/apk/info` public).

---

## J. Delivery Milestones, Risk Register & Locked Decisions

### Milestones (Estimated 3–4 Weeks, 1–2 Engineers)

| Milestone | Scope | Estimate |
| :--- | :--- | :---: |
| **M1: Foundation & Schemas** | `connection.py` (PyMongo, `maxPoolSize=10`), `migrations.py` (indexes, `$jsonSchema`, `counters`), `queries.py` (`next_seq_id`), global `get_current_user` wiring | 3 days |
| **M2: Core Services** | `auth`, `person` (batch agg), `work` (atomic wallet), `payment`, `expense`, `savings`, `settings` | 5 days |
| **M3: Analytics, Search & VCE** | `dashboard_service`, `report_service` (11 reports), `search_service`, `vce_service` (Rojmel) | 6 days |
| **M4: ETL, Parity & Testing** | `etl_sql_to_mongo.py` (preserving `id` + seeding `counters`), `validate_mongo_migration.py`, pytest suite + load benchmark | 4 days |
| **M5: Staging Drill & Cutover** | Shadow dry-run, credential rotation, off-hours cutover, daily `mongodump` automation, 7-day watch | 2 days |

### Risk Register

| Risk | Prob. | Impact | Mitigation |
| :--- | :---: | :---: | :--- |
| Floating-point or rounding drift in paise aggregations | Low | High | Enforce `int64` / `bsonType: ["int", "long"]` in `$jsonSchema` and `0`-paise parity check in `validate_mongo_migration.py`. |
| Denormalized snapshots (`personSnapshot`, `work.receivedAmount`) go stale | Med | High | Wrap all parent updates & payment mutations in MongoDB ACID transactions + add consistency audit check. |
| Atlas M0 limits (512 MB, 500 connections, no automated cloud backups) | Med | High | Set `maxPoolSize=10`, alert at 350 MB storage, and run mandatory daily `mongodump --gzip` backups. |
| `counters` write-conflict if incremented inside concurrent transactions | Low | Med | Pre-seed `counters` docs in `init_mongo()` and fetch `next_seq_id()` right before starting multi-doc transactions (or retry on `TransientTransactionError`). |
| Unauthenticated API routes or exposed secrets at cutover | High | High | Enforce `Depends(get_current_user)` on all 10 business routers and rotate `SECRET_KEY` + operator password before go-live. |

### Locked-In Decisions Summary
1. **ID Format**: **Preserved integer `id: int` via pre-seeded `counters` collection** + internal `_id: ObjectId` (zero frontend/APK/schema breakage).
2. **Driver**: **`PyMongo 4.x` (sync) + existing Pydantic v2 schemas**.
3. **MongoDB Tier & Region**: **Atlas M0 Free Tier (`ap-southeast-1` Singapore)** with mandatory external `mongodump --gzip` backups and `maxPoolSize=10`.
4. **Auth Hardening**: **Enforce `Depends(get_current_user)` across all 10 business routers** at cutover (`tests/conftest.py` overrides auth dependency for unit tests).

---

## Prioritized Action Checklist

1. [ ] Rotate exposed credentials (`SECRET_KEY`, operator password, Supabase password) and purge secrets from `render.yaml` / `config.py`.
2. [ ] Provision MongoDB Atlas M0 cluster in `ap-southeast-1` (Singapore), configure TLS + SCRAM-SHA-256 user, and set `MONGODB_URI` in Render/local `.env`.
3. [ ] Implement `backend/database/connection.py` (PyMongo `maxPoolSize=10` + transactions) and `migrations.py` (unique `{ id: 1 }` & query indexes + `$jsonSchema` + `counters`).
4. [ ] Enforce `Depends(get_current_user)` on all 10 business API routers and update `tests/conftest.py` auth override/fixture.
5. [ ] Migrate core CRUD services (`auth`, `settings`, `people`, `work`, `payments`, `expenses`, `savings`) using shared `session` objects.
6. [ ] Migrate complex aggregation services (`dashboard_service`, `report_service`, `search_service`, and extract `vce_service` from `api/vce.py`).
7. [ ] Build `scripts/etl_sql_to_mongo.py` (preserving SQL `id`s + setting `counters.seq = MAX(id)`) and `scripts/validate_mongo_migration.py`.
8. [ ] Configure daily `mongodump --gzip` backup automation (replacing `scripts/backup_database.py`) since Atlas M0 has no continuous backups.
9. [ ] Update `tests/conftest.py` to ephemeral MongoDB and pass all 9 pytest suites + concurrency + M0 load benchmarks.
10. [ ] Execute staging dry-run, production cutover window (Section H), and 7-day post-cutover watch before decommissioning Supabase PostgreSQL.
