"""Dependency-ordered, idempotent ETL pipeline from SQLite/PostgreSQL to MongoDB."""
import argparse
import hashlib
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from bson import ObjectId
from pymongo import ReplaceOne, UpdateOne

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_db
from backend.database.models import to_utc_datetime
from backend.database.mongo_schema import SEQUENCE_COLLECTIONS, init_mongo


BATCH_SIZE = 500
CHUNK_SIZE = 1000


class EtlQuarantineError(RuntimeError):
    """Raised when strict foreign-key orphans are detected during ETL."""


def deterministic_object_id(table_code: str, sql_id: int) -> ObjectId:
    """Derives a deterministic 24-hex ObjectId from (table_code, sql_id) for idempotent re-runs."""
    digest = hashlib.sha256(f"vce:{table_code}:{sql_id}".encode("utf-8")).digest()
    return ObjectId(digest[:12])


def _clean_credential_part(raw_value: Optional[str], *, pick_first: bool) -> str:
    text = (raw_value or "").strip()
    if text.startswith("(") or "," in text:
        parts = [p.strip("()\"' ") for p in text.split(",") if p.strip("()\"' ")]
        if parts:
            return parts[0] if pick_first else parts[-1]
    return text


def _parse_utc_timestamp(
    value: Any,
    table: str,
    row_id: Any,
    field: str,
    warnings: List[str],
) -> datetime:
    """Parses SQL timestamp text into UTC datetime, recording a warning if null/malformed."""
    if value is None or (isinstance(value, str) and not value.strip()):
        warnings.append(f"{table}[id={row_id}].{field}: null/empty timestamp, defaulted to current UTC")
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    cleaned = str(value).strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    try:
        parsed = datetime.fromisoformat(cleaned)
        return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        warnings.append(f"{table}[id={row_id}].{field}: malformed timestamp {value!r}, defaulted to current UTC")
        return to_utc_datetime(None)


def _norm_str(value: Any, default: str = "") -> str:
    return default if value is None else str(value)


class SqlSourceReader:
    """Read-only chunked SQL extractor supporting SQLite and PostgreSQL."""

    def __init__(
        self,
        *,
        source_type: str = "sqlite",
        sqlite_path: Optional[str] = None,
        pg_url: Optional[str] = None,
        sqlite_conn: Optional[sqlite3.Connection] = None,
    ):
        self.source_type = source_type
        self.sqlite_path = sqlite_path
        self.pg_url = pg_url
        self._external_conn = sqlite_conn
        self._conn = None

    def __enter__(self) -> "SqlSourceReader":
        if self._external_conn is not None:
            self._conn = self._external_conn
            self._conn.row_factory = sqlite3.Row
            return self
        if self.source_type == "postgres":
            import psycopg2
            import psycopg2.extras

            if not self.pg_url:
                raise ValueError("pg_url / DATABASE_URL is required when source_type='postgres'")
            self._conn = psycopg2.connect(self.pg_url, cursor_factory=psycopg2.extras.RealDictCursor)
            self._conn.set_session(readonly=True, autocommit=True)
        else:
            path = self.sqlite_path or settings.DB_PATH
            self._conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            self._conn.row_factory = sqlite3.Row
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._conn is not None and self._external_conn is None:
            self._conn.close()
        self._conn = None

    def iter_table(self, table: str, order_col: str = "id", chunk_size: int = CHUNK_SIZE) -> Iterable[Dict[str, Any]]:
        if self._conn is None:
            raise RuntimeError("SqlSourceReader must be entered via context manager")
        offset = 0
        while True:
            sql = f"SELECT * FROM {table} ORDER BY {order_col} ASC LIMIT {int(chunk_size)} OFFSET {int(offset)}"
            cur = self._conn.cursor()
            cur.execute(sql)
            rows = cur.fetchall()
            if not rows:
                break
            for row in rows:
                yield dict(row)
            if len(rows) < chunk_size:
                break
            offset += chunk_size

    def compute_received_by_work(self) -> Dict[int, int]:
        """Precomputes sum of received non-Udhar payments grouped by work_id."""
        sql = """
            SELECT work_id, COALESCE(SUM(amount), 0) AS received_sum
            FROM payments
            WHERE work_id IS NOT NULL
              AND LOWER(payment_status) = 'received'
              AND LOWER(payment_method) != 'udhar'
            GROUP BY work_id
        """
        cur = self._conn.cursor()
        cur.execute(sql)
        return {int(row["work_id"]): int(row["received_sum"] or 0) for row in cur.fetchall()}


def _flush_batch(col, ops: List[Any], *, dry_run: bool) -> Tuple[int, int, int]:
    if not ops or dry_run:
        return len(ops), 0, 0
    res = col.bulk_write(ops, ordered=True)
    return len(ops), getattr(res, "matched_count", 0), getattr(res, "upserted_count", 0)


def _bulk_upsert(
    db,
    collection_name: str,
    docs: Iterable[Dict[str, Any]],
    *,
    key_field: str = "id",
    dry_run: bool = False,
    batch_size: int = BATCH_SIZE,
) -> Tuple[int, int]:
    """Upserts documents in batches and returns (total_docs, max_int_id)."""
    col = db[collection_name]
    ops: List[ReplaceOne] = []
    total = 0
    max_id = 0
    for doc in docs:
        if "id" in doc and isinstance(doc["id"], int):
            max_id = max(max_id, doc["id"])
        ops.append(ReplaceOne({key_field: doc[key_field]}, doc, upsert=True))
        total += 1
        if len(ops) >= batch_size:
            _flush_batch(col, ops, dry_run=dry_run)
            ops.clear()
    if ops:
        _flush_batch(col, ops, dry_run=dry_run)
    return total, max_id


def run_etl(
    reader: SqlSourceReader,
    mongo_db,
    *,
    dry_run: bool = False,
    allow_quarantine: bool = False,
    quarantine_path: Optional[Path] = None,
    batch_size: int = BATCH_SIZE,
) -> Dict[str, Any]:
    """Executes dependency-ordered SQL -> MongoDB ETL and returns structured execution summary."""
    warnings: List[str] = []
    quarantined: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    max_ids: Dict[str, int] = {col: 0 for col in SEQUENCE_COLLECTIONS}

    if not dry_run:
        init_mongo(mongo_db)

    # 1. Independent configuration, lookup, and standalone collections
    def gen_users():
        for r in reader.iter_table("users"):
            rid = int(r["id"])
            username = _norm_str(r.get("username"), f"user_{rid}").strip() or f"user_{rid}"
            yield {
                "_id": deterministic_object_id("users", rid),
                "id": rid,
                "username": username,
                "usernameLower": username.lower(),
                "passwordHash": _clean_credential_part(r.get("password_hash"), pick_first=True),
                "salt": _clean_credential_part(r.get("salt"), pick_first=False),
                "fullName": _norm_str(r.get("full_name"), "VCE Operator"),
                "role": _norm_str(r.get("role"), "VCE Operator"),
                "isActive": bool(r.get("is_active", 1)),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "users", rid, "created_at", warnings),
            }

    counts["users"], max_ids["users"] = _bulk_upsert(mongo_db, "users", gen_users(), dry_run=dry_run, batch_size=batch_size)

    def gen_profile():
        for r in reader.iter_table("panchayat_profile"):
            rid = int(r.get("id") or 1)
            yield {
                "_id": "default",
                "id": rid,
                "district": _norm_str(r.get("district")),
                "taluka": _norm_str(r.get("taluka")),
                "gramPanchayat": _norm_str(r.get("gram_panchayat")),
                "centerId": _norm_str(r.get("center_id")),
                "vceName": _norm_str(r.get("vce_name")),
                "vcePhone": _norm_str(r.get("vce_phone")),
                "talatiName": _norm_str(r.get("talati_name")),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "panchayat_profile", rid, "updated_at", warnings),
            }

    counts["panchayat_profile"], _ = _bulk_upsert(
        mongo_db, "panchayat_profile", gen_profile(), key_field="_id", dry_run=dry_run, batch_size=batch_size
    )

    def gen_settings():
        for r in reader.iter_table("settings", order_col="key"):
            key = _norm_str(r.get("key"))
            yield {
                "_id": key,
                "key": key,
                "value": _norm_str(r.get("value")),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "settings", key, "updated_at", warnings),
            }

    counts["settings"], _ = _bulk_upsert(
        mongo_db, "settings", gen_settings(), key_field="_id", dry_run=dry_run, batch_size=batch_size
    )

    def gen_work_categories():
        for r in reader.iter_table("work_categories"):
            rid = int(r["id"])
            yield {
                "_id": deterministic_object_id("work_categories", rid),
                "id": rid,
                "name": _norm_str(r.get("name")),
                "isDefault": bool(r.get("is_default", 0)),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "work_categories", rid, "created_at", warnings),
            }

    counts["work_categories"], max_ids["work_categories"] = _bulk_upsert(
        mongo_db, "work_categories", gen_work_categories(), dry_run=dry_run, batch_size=batch_size
    )

    def gen_work_statuses():
        for r in reader.iter_table("work_statuses"):
            rid = int(r["id"])
            yield {
                "_id": deterministic_object_id("work_statuses", rid),
                "id": rid,
                "name": _norm_str(r.get("name")),
                "color": _norm_str(r.get("color"), "#64748b"),
                "sortOrder": int(r.get("sort_order") or 0),
                "isDefault": bool(r.get("is_default", 0)),
            }

    counts["work_statuses"], max_ids["work_statuses"] = _bulk_upsert(
        mongo_db, "work_statuses", gen_work_statuses(), dry_run=dry_run, batch_size=batch_size
    )

    def gen_payment_methods():
        for r in reader.iter_table("payment_methods"):
            rid = int(r["id"])
            yield {
                "_id": deterministic_object_id("payment_methods", rid),
                "id": rid,
                "name": _norm_str(r.get("name")),
                "isSystem": bool(r.get("is_system", 0)),
                "isDefault": bool(r.get("is_default", 0)),
            }

    counts["payment_methods"], max_ids["payment_methods"] = _bulk_upsert(
        mongo_db, "payment_methods", gen_payment_methods(), dry_run=dry_run, batch_size=batch_size
    )

    exp_cat_map: Dict[int, str] = {}

    def gen_expense_categories():
        for r in reader.iter_table("expense_categories"):
            rid = int(r["id"])
            name = _norm_str(r.get("name"))
            exp_cat_map[rid] = name
            yield {
                "_id": deterministic_object_id("expense_categories", rid),
                "id": rid,
                "name": name,
                "isDefault": bool(r.get("is_default", 0)),
                "createdAt": _parse_utc_timestamp(
                    r.get("created_at"), "expense_categories", rid, "created_at", warnings
                ),
            }

    counts["expense_categories"], max_ids["expense_categories"] = _bulk_upsert(
        mongo_db, "expense_categories", gen_expense_categories(), dry_run=dry_run, batch_size=batch_size
    )

    wallet_map: Dict[int, str] = {}

    def gen_portal_wallets():
        for r in reader.iter_table("portal_wallets"):
            rid = int(r["id"])
            pname = _norm_str(r.get("portal_name"), f"Portal-{rid}")
            wallet_map[rid] = pname
            yield {
                "_id": deterministic_object_id("portal_wallets", rid),
                "id": rid,
                "portalName": pname,
                "portalNameLower": pname.lower(),
                "currentBalance": int(r.get("current_balance") or 0),
                "minAlertBalance": int(r.get("min_alert_balance") if r.get("min_alert_balance") is not None else 10000),
                "lastRechargeDate": r.get("last_recharge_date"),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "portal_wallets", rid, "updated_at", warnings),
            }

    counts["portal_wallets"], max_ids["portal_wallets"] = _bulk_upsert(
        mongo_db, "portal_wallets", gen_portal_wallets(), dry_run=dry_run, batch_size=batch_size
    )

    def gen_savings():
        for r in reader.iter_table("savings"):
            rid = int(r["id"])
            yield {
                "_id": deterministic_object_id("savings", rid),
                "id": rid,
                "title": _norm_str(r.get("title")),
                "targetAmount": int(r.get("target_amount") or 0),
                "savedAmount": int(r.get("saved_amount") or 0),
                "targetDate": r.get("target_date"),
                "notes": r.get("notes"),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "savings", rid, "created_at", warnings),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "savings", rid, "updated_at", warnings),
            }

    counts["savings"], max_ids["savings"] = _bulk_upsert(
        mongo_db, "savings", gen_savings(), dry_run=dry_run, batch_size=batch_size
    )

    def gen_dept_orders():
        for r in reader.iter_table("dept_work_orders"):
            rid = int(r["id"])
            completed = int(r.get("completed_units") or 0)
            unit_rate = int(r.get("unit_rate") if r.get("unit_rate") is not None else 2000)
            total_claim = int(r.get("total_claim_amount") if r.get("total_claim_amount") is not None else completed * unit_rate)
            yield {
                "_id": deterministic_object_id("dept_work_orders", rid),
                "id": rid,
                "deptName": _norm_str(r.get("dept_name")),
                "schemeName": _norm_str(r.get("scheme_name")),
                "orderRef": r.get("order_ref"),
                "targetUnits": int(r.get("target_units") or 0),
                "completedUnits": completed,
                "unitRate": unit_rate,
                "totalClaimAmount": total_claim,
                "amountReceived": int(r.get("amount_received") or 0),
                "tdsDeducted": int(r.get("tds_deducted") or 0),
                "disallowedAmount": int(r.get("disallowed_amount") or 0),
                "claimStatus": _norm_str(r.get("claim_status"), "In Progress"),
                "orderDate": r.get("order_date"),
                "submissionDate": r.get("submission_date"),
                "disbursementDate": r.get("disbursement_date"),
                "notes": r.get("notes"),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "dept_work_orders", rid, "created_at", warnings),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "dept_work_orders", rid, "updated_at", warnings),
            }

    counts["dept_work_orders"], max_ids["dept_work_orders"] = _bulk_upsert(
        mongo_db, "dept_work_orders", gen_dept_orders(), dry_run=dry_run, batch_size=batch_size
    )

    def gen_remittances():
        for r in reader.iter_table("panchayat_remittances"):
            rid = int(r["id"])
            pm = _norm_str(r.get("payment_method"), "Cash") or "Cash"
            receipt = _norm_str(r.get("talati_receipt_no")).strip()
            if not receipt:
                receipt = f"RCPT-{rid}"
                warnings.append(f"panchayat_remittances[id={rid}].talati_receipt_no: empty value normalized to {receipt}")
            yield {
                "_id": deterministic_object_id("panchayat_remittances", rid),
                "id": rid,
                "amount": int(r.get("amount") or 0),
                "paymentMethod": pm,
                "paymentMethodLower": pm.lower(),
                "remittanceDate": _norm_str(r.get("remittance_date")),
                "talatiReceiptNo": receipt,
                "periodFrom": r.get("period_from"),
                "periodTo": r.get("period_to"),
                "notes": r.get("notes"),
                "createdAt": _parse_utc_timestamp(
                    r.get("created_at"), "panchayat_remittances", rid, "created_at", warnings
                ),
            }

    counts["panchayat_remittances"], max_ids["panchayat_remittances"] = _bulk_upsert(
        mongo_db, "panchayat_remittances", gen_remittances(), dry_run=dry_run, batch_size=batch_size
    )

    def gen_rojmel_closes():
        for r in reader.iter_table("rojmel_day_closes"):
            rid = int(r["id"])
            raw_json = r.get("denominations_json") or "{}"
            try:
                denoms = json.loads(raw_json)
                if not isinstance(denoms, dict):
                    raise ValueError("denominations_json is not a JSON object")
            except (ValueError, TypeError):
                warnings.append(f"rojmel_day_closes[id={rid}].denominations_json: invalid JSON, defaulted to {{}}")
                denoms = {}
            yield {
                "_id": deterministic_object_id("rojmel_day_closes", rid),
                "id": rid,
                "closeDate": _norm_str(r.get("close_date")),
                "systemClosingCash": int(r.get("system_closing_cash") or 0),
                "physicalCashTotal": int(r.get("physical_cash_total") or 0),
                "cashVariance": int(r.get("cash_variance") or 0),
                "denominations": denoms,
                "isLocked": bool(r.get("is_locked", 1)),
                "closedBy": _norm_str(r.get("closed_by"), "VCE Operator"),
                "notes": r.get("notes"),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "rojmel_day_closes", rid, "created_at", warnings),
            }

    counts["rojmel_day_closes"], max_ids["rojmel_day_closes"] = _bulk_upsert(
        mongo_db, "rojmel_day_closes", gen_rojmel_closes(), dry_run=dry_run, batch_size=batch_size
    )

    # 2. People
    people_map: Dict[int, Dict[str, Any]] = {}

    def gen_people():
        for r in reader.iter_table("people"):
            rid = int(r["id"])
            name = _norm_str(r.get("name"), f"Citizen {rid}").strip() or f"Citizen {rid}"
            village = _norm_str(r.get("village"))
            people_map[rid] = {"name": name, "phone": r.get("phone"), "village": village}
            yield {
                "_id": deterministic_object_id("people", rid),
                "id": rid,
                "name": name,
                "phone": r.get("phone"),
                "email": r.get("email"),
                "company": r.get("company"),
                "address": r.get("address"),
                "notes": r.get("notes"),
                "tags": r.get("tags"),
                "village": village,
                "aadhaarLast4": _norm_str(r.get("aadhaar_last4")),
                "rationCardNo": _norm_str(r.get("ration_card_no")),
                "khataNo": _norm_str(r.get("khata_no")),
                "citizenType": _norm_str(r.get("citizen_type"), "General") or "General",
                "isArchived": bool(r.get("is_archived", 0)),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "people", rid, "created_at", warnings),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "people", rid, "updated_at", warnings),
            }

    counts["people"], max_ids["people"] = _bulk_upsert(
        mongo_db, "people", gen_people(), dry_run=dry_run, batch_size=batch_size
    )

    # 3. Work
    received_by_work = reader.compute_received_by_work()
    work_map: Dict[int, Dict[str, Any]] = {}

    def gen_work():
        for r in reader.iter_table("work"):
            rid = int(r["id"])
            pid = r.get("person_id")
            if pid is None or int(pid) not in people_map:
                quarantined.append({"table": "work", "reason": f"missing person_id={pid}", "row": r})
                continue
            pid_int = int(pid)
            snap = people_map[pid_int]
            title = _norm_str(r.get("title"), f"Work #{rid}").strip() or f"Work #{rid}"
            work_map[rid] = {"title": title, "startDate": r.get("start_date")}
            yield {
                "_id": deterministic_object_id("work", rid),
                "id": rid,
                "personId": pid_int,
                "personSnapshot": {
                    "name": snap["name"],
                    "phone": snap["phone"],
                    "village": snap["village"],
                },
                "title": title,
                "description": r.get("description"),
                "category": _norm_str(r.get("category"), "General") or "General",
                "agreedAmount": int(r.get("agreed_amount") or 0),
                "receivedAmount": int(received_by_work.get(rid, 0)),
                "status": _norm_str(r.get("status"), "New") or "New",
                "priority": _norm_str(r.get("priority"), "Medium") or "Medium",
                "startDate": r.get("start_date"),
                "deadline": r.get("deadline"),
                "completedDate": r.get("completed_date"),
                "notes": r.get("notes"),
                "serviceCategory": _norm_str(r.get("service_category"), "General") or "General",
                "serviceName": _norm_str(r.get("service_name")),
                "portalName": _norm_str(r.get("portal_name")),
                "tokenNo": _norm_str(r.get("token_no")),
                "ackNo": _norm_str(r.get("ack_no")),
                "portalCost": int(r.get("portal_cost") or 0),
                "panchayatShare": int(r.get("panchayat_share") or 0),
                "vceCommission": int(r.get("vce_commission") or 0),
                "isArchived": bool(r.get("is_archived", 0)),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "work", rid, "created_at", warnings),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "work", rid, "updated_at", warnings),
            }

    counts["work"], max_ids["work"] = _bulk_upsert(
        mongo_db, "work", gen_work(), dry_run=dry_run, batch_size=batch_size
    )

    # 4. Payments
    payment_work_map: Dict[int, Optional[int]] = {}

    def gen_payments():
        for r in reader.iter_table("payments"):
            rid = int(r["id"])
            pid = r.get("person_id")
            if pid is None or int(pid) not in people_map:
                quarantined.append({"table": "payments", "reason": f"missing person_id={pid}", "row": r})
                continue
            pid_int = int(pid)
            wid = r.get("work_id")
            work_id_val: Optional[int] = int(wid) if wid is not None else None
            work_title: Optional[str] = None
            work_start: Optional[str] = None
            if work_id_val is not None:
                if work_id_val in work_map:
                    work_title = work_map[work_id_val]["title"]
                    work_start = work_map[work_id_val]["startDate"]
                else:
                    warnings.append(f"payments[id={rid}].work_id={work_id_val}: orphaned optional FK cleared to None")
                    work_id_val = None
            payment_work_map[rid] = work_id_val

            pm = _norm_str(r.get("payment_method"), "Cash") or "Cash"
            yield {
                "_id": deterministic_object_id("payments", rid),
                "id": rid,
                "personId": pid_int,
                "personName": people_map[pid_int]["name"],
                "workId": work_id_val,
                "workTitle": work_title,
                "workStartDate": work_start,
                "amount": int(r.get("amount") or 0),
                "paymentMethod": pm,
                "paymentMethodLower": pm.lower(),
                "paymentStatus": (_norm_str(r.get("payment_status"), "received") or "received").lower(),
                "transactionReference": r.get("transaction_reference"),
                "paymentDate": _norm_str(r.get("payment_date")),
                "paymentTime": _norm_str(r.get("payment_time"), "00:00:00"),
                "notes": r.get("notes"),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "payments", rid, "created_at", warnings),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "payments", rid, "updated_at", warnings),
            }

    counts["payments"], max_ids["payments"] = _bulk_upsert(
        mongo_db, "payments", gen_payments(), dry_run=dry_run, batch_size=batch_size
    )

    # 5. Expenses
    expense_work_map: Dict[int, Optional[int]] = {}

    def gen_expenses():
        for r in reader.iter_table("expenses"):
            rid = int(r["id"])
            cat_id = r.get("category_id")
            cat_val: Optional[int] = int(cat_id) if cat_id is not None else None
            cat_name: Optional[str] = None
            if cat_val is not None:
                if cat_val in exp_cat_map:
                    cat_name = exp_cat_map[cat_val]
                else:
                    warnings.append(f"expenses[id={rid}].category_id={cat_val}: orphaned optional FK cleared to None")
                    cat_val = None

            wid = r.get("work_id")
            work_val: Optional[int] = int(wid) if wid is not None else None
            work_title: Optional[str] = None
            if work_val is not None:
                if work_val in work_map:
                    work_title = work_map[work_val]["title"]
                else:
                    warnings.append(f"expenses[id={rid}].work_id={work_val}: orphaned optional FK cleared to None")
                    work_val = None
            expense_work_map[rid] = work_val

            pm = _norm_str(r.get("payment_method"), "Cash") or "Cash"
            yield {
                "_id": deterministic_object_id("expenses", rid),
                "id": rid,
                "categoryId": cat_val,
                "categoryName": cat_name,
                "workId": work_val,
                "workTitle": work_title,
                "title": _norm_str(r.get("title"), f"Expense #{rid}").strip() or f"Expense #{rid}",
                "description": r.get("description"),
                "amount": int(r.get("amount") or 0),
                "paymentMethod": pm,
                "paymentMethodLower": pm.lower(),
                "expenseDate": _norm_str(r.get("expense_date")),
                "expenseTime": _norm_str(r.get("expense_time"), "00:00:00"),
                "vendor": r.get("vendor"),
                "receiptRef": r.get("receipt_ref"),
                "notes": r.get("notes"),
                "isArchived": bool(r.get("is_archived", 0)),
                "createdAt": _parse_utc_timestamp(r.get("created_at"), "expenses", rid, "created_at", warnings),
                "updatedAt": _parse_utc_timestamp(r.get("updated_at"), "expenses", rid, "updated_at", warnings),
            }

    counts["expenses"], max_ids["expenses"] = _bulk_upsert(
        mongo_db, "expenses", gen_expenses(), dry_run=dry_run, batch_size=batch_size
    )

    # 6. Wallet Transactions
    def gen_wallet_transactions():
        for r in reader.iter_table("wallet_transactions"):
            rid = int(r["id"])
            wid = r.get("wallet_id")
            if wid is None or int(wid) not in wallet_map:
                quarantined.append({"table": "wallet_transactions", "reason": f"missing wallet_id={wid}", "row": r})
                continue
            wid_int = int(wid)
            tx_type = _norm_str(r.get("transaction_type"), "topup") or "topup"
            notes = r.get("notes")
            notes_low = (notes or "").lower()
            if tx_type == "service_debit":
                pm = "Wallet"
            elif "[cash]" in notes_low or "cash" in notes_low:
                pm = "Cash"
            else:
                pm = "UPI"

            ref_no = r.get("reference_no")
            linked_work_id: Optional[int] = None
            if tx_type == "service_debit" and isinstance(ref_no, str) and ref_no.startswith("WORK-"):
                try:
                    parsed_wid = int(ref_no.split("WORK-", 1)[1])
                    if parsed_wid in work_map:
                        linked_work_id = parsed_wid
                except ValueError:
                    pass

            yield {
                "_id": deterministic_object_id("wallet_transactions", rid),
                "id": rid,
                "walletId": wid_int,
                "portalName": wallet_map[wid_int],
                "transactionType": tx_type,
                "paymentMethod": pm,
                "amount": int(r.get("amount") or 0),
                "balanceAfter": int(r.get("balance_after") or 0),
                "referenceNo": ref_no,
                "workId": linked_work_id,
                "transactionDate": _norm_str(r.get("transaction_date")),
                "notes": notes,
                "createdAt": _parse_utc_timestamp(
                    r.get("created_at"), "wallet_transactions", rid, "created_at", warnings
                ),
            }

    counts["wallet_transactions"], max_ids["wallet_transactions"] = _bulk_upsert(
        mongo_db, "wallet_transactions", gen_wallet_transactions(), dry_run=dry_run, batch_size=batch_size
    )

    # 7. Activity Log
    def gen_activity_log():
        for r in reader.iter_table("activity_log"):
            rid = int(r["id"])
            etype = _norm_str(r.get("entity_type"), "system") or "system"
            eid = int(r.get("entity_id") or 0)
            resolved_work_id: Optional[int] = None
            if etype == "work" and eid in work_map:
                resolved_work_id = eid
            elif etype == "payment":
                resolved_work_id = payment_work_map.get(eid)
            elif etype == "expense":
                resolved_work_id = expense_work_map.get(eid)

            yield {
                "_id": deterministic_object_id("activity_log", rid),
                "id": rid,
                "timestamp": _parse_utc_timestamp(r.get("timestamp"), "activity_log", rid, "timestamp", warnings),
                "entityType": etype,
                "entityId": eid,
                "workId": resolved_work_id,
                "action": _norm_str(r.get("action"), "event") or "event",
                "description": _norm_str(r.get("description")),
            }

    counts["activity_log"], max_ids["activity_log"] = _bulk_upsert(
        mongo_db, "activity_log", gen_activity_log(), dry_run=dry_run, batch_size=batch_size
    )

    # Sync sequence counters safely above MAX(id)
    if not dry_run:
        counter_ops = [
            UpdateOne({"_id": col}, {"$max": {"seq": max_ids.get(col, 0)}}, upsert=True)
            for col in SEQUENCE_COLLECTIONS
        ]
        if counter_ops:
            mongo_db.counters.bulk_write(counter_ops, ordered=True)

    # Write quarantine log if any orphaned strict FKs were encountered
    q_file = quarantine_path or (ROOT_DIR / "database" / "backups" / "etl_quarantine.jsonl")
    if quarantined:
        q_file.parent.mkdir(parents=True, exist_ok=True)
        with open(q_file, "w", encoding="utf-8") as fh:
            for item in quarantined:
                fh.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")
        if not allow_quarantine:
            raise EtlQuarantineError(
                f"Halted ETL: {len(quarantined)} strict orphan rows quarantined to {q_file}"
            )

    return {
        "dry_run": dry_run,
        "counts": counts,
        "max_ids": max_ids,
        "warnings": warnings,
        "quarantined_count": len(quarantined),
        "quarantine_file": str(q_file) if quarantined else None,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Migrate VCE SQLite/PostgreSQL data to MongoDB.")
    parser.add_argument("--source", choices=["sqlite", "postgres"], default="sqlite")
    parser.add_argument("--sqlite-path", default=settings.DB_PATH, help="Path to SQLite DB file")
    parser.add_argument("--pg-url", default=settings.DATABASE_URL, help="PostgreSQL connection string")
    parser.add_argument("--target-db", default=settings.MONGODB_DB_NAME, help="Target MongoDB database name")
    parser.add_argument("--dry-run", action="store_true", help="Transform and inspect without writing to MongoDB")
    parser.add_argument("--allow-quarantine", action="store_true", help="Continue instead of failing on orphaned strict FKs")
    parser.add_argument("--quarantine-file", default=None, help="Output path for etl_quarantine.jsonl")
    parser.add_argument("--batch-size", type=int, default=BATCH_SIZE)
    args = parser.parse_args(argv)

    if args.dry_run and not settings.MONGODB_URI:
        from tests.mongo_double import InMemoryMongoClient

        mongo_db = InMemoryMongoClient()[args.target_db]
    else:
        mongo_db = get_mongo_db(args.target_db)

    try:
        with SqlSourceReader(
            source_type=args.source,
            sqlite_path=args.sqlite_path,
            pg_url=args.pg_url,
        ) as reader:
            summary = run_etl(
                reader,
                mongo_db,
                dry_run=args.dry_run,
                allow_quarantine=args.allow_quarantine,
                quarantine_path=Path(args.quarantine_file) if args.quarantine_file else None,
                batch_size=args.batch_size,
            )
        print(json.dumps(summary, indent=2))
        return 0
    except EtlQuarantineError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    finally:
        close_mongo_client()


if __name__ == "__main__":
    sys.exit(main())
