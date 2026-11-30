"""Automated SQL-to-MongoDB migration reconciliation, invariant, and query-parity validator."""
import argparse
import json
import sqlite3
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_db
from backend.database.mongo_schema import SEQUENCE_COLLECTIONS
from backend.services.dashboard_service import DashboardService
from backend.services.person_service import PersonService
from backend.services.report_service import ReportService
from backend.services.search_service import SearchService
from backend.services.vce_service import VceService
from backend.utils.dates import today_date_str
from scripts.etl_sql_to_mongo import SqlSourceReader


ALL_COLLECTIONS = (
    "users",
    "people",
    "work_categories",
    "work_statuses",
    "payment_methods",
    "expense_categories",
    "work",
    "payments",
    "expenses",
    "savings",
    "activity_log",
    "settings",
    "portal_wallets",
    "wallet_transactions",
    "dept_work_orders",
    "panchayat_remittances",
    "rojmel_day_closes",
    "panchayat_profile",
)


def _sql_scalar(conn, query: str, params: tuple = ()) -> int:
    cur = conn.cursor()
    cur.execute(query, params)
    row = cur.fetchone()
    if row is None:
        return 0
    val = list(row.values())[0] if isinstance(row, dict) else row[0]
    return int(val or 0)


def _mongo_sum(col, match_filter: Dict[str, Any], fields: List[str]) -> Dict[str, int]:
    group_spec: Dict[str, Any] = {"_id": None}
    for f in fields:
        group_spec[f] = {"$sum": f"${f}"}
    res = list(col.aggregate([{"$match": match_filter}, {"$group": group_spec}]))
    if not res:
        return {f: 0 for f in fields}
    return {f: int(res[0].get(f) or 0) for f in fields}


@contextmanager
def _sqlite_context(sqlite_path: str):
    """Temporarily forces SQL services to read the specified SQLite file even if .env has DATABASE_URL."""
    old_backend = settings.DB_BACKEND
    old_url = settings.DATABASE_URL
    old_mongo = settings.MONGODB_URI
    old_path = settings.DB_PATH

    settings.DB_BACKEND = "sqlite"
    settings.DATABASE_URL = None
    settings.MONGODB_URI = None
    settings.DB_PATH = sqlite_path
    try:
        yield
    finally:
        settings.DB_BACKEND = old_backend
        settings.DATABASE_URL = old_url
        settings.MONGODB_URI = old_mongo
        settings.DB_PATH = old_path


@contextmanager
def _mongo_context(mongo_db, mongo_client=None):
    """Temporarily routes backend services to the target MongoDB handle."""
    import backend.database.connection as conn_mod

    old_backend = settings.DB_BACKEND
    old_uri = settings.MONGODB_URI
    old_db_name = settings.MONGODB_DB_NAME
    old_client = conn_mod._mongo_client

    settings.DB_BACKEND = "mongodb"
    if not settings.MONGODB_URI:
        settings.MONGODB_URI = "mongodb://validation-session"
    settings.MONGODB_DB_NAME = getattr(mongo_db, "name", old_db_name)
    if mongo_client is not None:
        conn_mod._mongo_client = mongo_client
    try:
        yield
    finally:
        conn_mod._mongo_client = old_client
        settings.DB_BACKEND = old_backend
        settings.MONGODB_URI = old_uri
        settings.MONGODB_DB_NAME = old_db_name


def _normalize_for_diff(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return _normalize_for_diff(obj.model_dump())
    if isinstance(obj, dict):
        return {k: _normalize_for_diff(v) for k, v in obj.items() if k != "_id"}
    if isinstance(obj, list):
        return [_normalize_for_diff(v) for v in obj]
    return obj


def _collect_diff(a: Any, b: Any, path: str, diffs: List[str], *, limit: int = 20) -> None:
    if len(diffs) >= limit:
        return
    if type(a) is not type(b):
        if isinstance(a, (int, float)) and isinstance(b, (int, float)) and a == b:
            return
        diffs.append(f"{path}: type mismatch SQL={type(a).__name__}({a!r}) vs Mongo={type(b).__name__}({b!r})")
        return
    if isinstance(a, dict):
        keys_a, keys_b = set(a.keys()), set(b.keys())
        for k in sorted(keys_a - keys_b):
            diffs.append(f"{path}.{k}: missing in Mongo")
        for k in sorted(keys_b - keys_a):
            diffs.append(f"{path}.{k}: extra in Mongo")
        for k in sorted(keys_a & keys_b):
            _collect_diff(a[k], b[k], f"{path}.{k}", diffs, limit=limit)
    elif isinstance(a, list):
        if len(a) != len(b):
            diffs.append(f"{path}: list length SQL={len(a)} vs Mongo={len(b)}")
            return
        for idx, (ia, ib) in enumerate(zip(a, b)):
            _collect_diff(ia, ib, f"{path}[{idx}]", diffs, limit=limit)
    elif a != b:
        diffs.append(f"{path}: SQL={a!r} != Mongo={b!r}")


def _check_counts(sql_conn, mongo_db, errors: List[str]) -> Dict[str, Dict[str, int]]:
    counts: Dict[str, Dict[str, int]] = {}
    for col in ALL_COLLECTIONS:
        sql_count = _sql_scalar(sql_conn, f"SELECT COUNT(*) AS cnt FROM {col}")
        mongo_count = int(mongo_db[col].count_documents({}))
        counts[col] = {"sql": sql_count, "mongo": mongo_count}
        if sql_count != mongo_count:
            errors.append(f"Count mismatch for {col}: SQL={sql_count}, Mongo={mongo_count}")
    return counts


def _check_financial_checksums(sql_conn, mongo_db, errors: List[str]) -> Dict[str, Any]:
    report: Dict[str, Any] = {}

    # 1. Work totals
    cur = sql_conn.cursor()
    cur.execute(
        """SELECT
            COALESCE(SUM(agreed_amount), 0) AS agreedAmount,
            COALESCE(SUM(portal_cost), 0) AS portalCost,
            COALESCE(SUM(panchayat_share), 0) AS panchayatShare,
            COALESCE(SUM(vce_commission), 0) AS vceCommission
           FROM work"""
    )
    sql_work = {k: int(v or 0) for k, v in dict(cur.fetchone()).items()}
    mongo_work = _mongo_sum(mongo_db.work, {}, ["agreedAmount", "portalCost", "panchayatShare", "vceCommission"])
    report["work_totals"] = {"sql": sql_work, "mongo": mongo_work}
    for k, s_val in sql_work.items():
        if s_val != mongo_work[k]:
            errors.append(f"work.{k} checksum mismatch: SQL={s_val}, Mongo={mongo_work[k]}")

    # 2. Payments grouped by (payment_status, LOWER(payment_method))
    cur.execute(
        """SELECT LOWER(payment_status) AS st, LOWER(payment_method) AS pm, COALESCE(SUM(amount), 0) AS total
           FROM payments
           GROUP BY LOWER(payment_status), LOWER(payment_method)"""
    )
    sql_pay_groups = {(r["st"], r["pm"]): int(r["total"] or 0) for r in (dict(x) for x in cur.fetchall())}
    mongo_pay_groups = {
        (r["_id"]["status"], r["_id"]["method"]): int(r["total"] or 0)
        for r in mongo_db.payments.aggregate(
            [
                {
                    "$group": {
                        "_id": {"status": "$paymentStatus", "method": "$paymentMethodLower"},
                        "total": {"$sum": "$amount"},
                    }
                }
            ]
        )
    }
    report["payment_groups"] = {
        "sql": {f"{k[0]}:{k[1]}": v for k, v in sorted(sql_pay_groups.items())},
        "mongo": {f"{k[0]}:{k[1]}": v for k, v in sorted(mongo_pay_groups.items())},
    }
    for grp in set(sql_pay_groups) | set(mongo_pay_groups):
        s_v = sql_pay_groups.get(grp, 0)
        m_v = mongo_pay_groups.get(grp, 0)
        if s_v != m_v:
            errors.append(f"payments[{grp}] checksum mismatch: SQL={s_v}, Mongo={m_v}")

    # 3. Active expenses sum
    sql_exp = _sql_scalar(sql_conn, "SELECT COALESCE(SUM(amount), 0) FROM expenses WHERE is_archived = 0")
    mongo_exp = _mongo_sum(mongo_db.expenses, {"isArchived": False}, ["amount"])["amount"]
    report["active_expenses"] = {"sql": sql_exp, "mongo": mongo_exp}
    if sql_exp != mongo_exp:
        errors.append(f"expenses(isArchived=False) sum mismatch: SQL={sql_exp}, Mongo={mongo_exp}")

    # 4. Portal wallets total and per-wallet balance
    cur.execute("SELECT id, current_balance FROM portal_wallets ORDER BY id ASC")
    sql_wallets = {int(r["id"]): int(r["current_balance"] or 0) for r in (dict(x) for x in cur.fetchall())}
    mongo_wallets = {int(d["id"]): int(d.get("currentBalance") or 0) for d in mongo_db.portal_wallets.find({})}
    report["wallets"] = {"sql": sql_wallets, "mongo": mongo_wallets}
    if sum(sql_wallets.values()) != sum(mongo_wallets.values()):
        errors.append(
            f"portal_wallets total balance mismatch: SQL={sum(sql_wallets.values())}, Mongo={sum(mongo_wallets.values())}"
        )
    for wid in set(sql_wallets) | set(mongo_wallets):
        if sql_wallets.get(wid) != mongo_wallets.get(wid):
            errors.append(
                f"portal_wallets[id={wid}] balance mismatch: SQL={sql_wallets.get(wid)}, Mongo={mongo_wallets.get(wid)}"
            )

    # 5. Dept work orders
    cur.execute(
        """SELECT
            COALESCE(SUM(total_claim_amount), 0) AS totalClaimAmount,
            COALESCE(SUM(amount_received), 0) AS amountReceived,
            COALESCE(SUM(tds_deducted), 0) AS tdsDeducted,
            COALESCE(SUM(disallowed_amount), 0) AS disallowedAmount
           FROM dept_work_orders"""
    )
    sql_dept = {k: int(v or 0) for k, v in dict(cur.fetchone()).items()}
    mongo_dept = _mongo_sum(
        mongo_db.dept_work_orders, {}, ["totalClaimAmount", "amountReceived", "tdsDeducted", "disallowedAmount"]
    )
    report["dept_work_orders"] = {"sql": sql_dept, "mongo": mongo_dept}
    for k, s_val in sql_dept.items():
        if s_val != mongo_dept[k]:
            errors.append(f"dept_work_orders.{k} checksum mismatch: SQL={s_val}, Mongo={mongo_dept[k]}")

    # 6. Panchayat remittances
    sql_remit = _sql_scalar(sql_conn, "SELECT COALESCE(SUM(amount), 0) FROM panchayat_remittances")
    mongo_remit = _mongo_sum(mongo_db.panchayat_remittances, {}, ["amount"])["amount"]
    report["panchayat_remittances"] = {"sql": sql_remit, "mongo": mongo_remit}
    if sql_remit != mongo_remit:
        errors.append(f"panchayat_remittances sum mismatch: SQL={sql_remit}, Mongo={mongo_remit}")

    # 7. Denormalized work.receivedAmount invariant
    rec_by_work = {
        int(r["_id"]): int(r["total"] or 0)
        for r in mongo_db.payments.aggregate(
            [
                {
                    "$match": {
                        "workId": {"$ne": None},
                        "paymentStatus": "received",
                        "paymentMethodLower": {"$ne": "udhar"},
                    }
                },
                {"$group": {"_id": "$workId", "total": {"$sum": "$amount"}}},
            ]
        )
    }
    stale_works = 0
    for w in mongo_db.work.find({}):
        expected = rec_by_work.get(int(w["id"]), 0)
        actual = int(w.get("receivedAmount", 0))
        if expected != actual:
            stale_works += 1
            errors.append(f"work[id={w['id']}].receivedAmount drift: stored={actual}, payments_sum={expected}")
    report["work_received_amount_drift_count"] = stale_works

    return report


def _check_referential_and_counter_integrity(mongo_db, errors: List[str]) -> Dict[str, Any]:
    people_ids = {int(d["id"]) for d in mongo_db.people.find({}, {"id": 1})}
    work_ids = {int(d["id"]) for d in mongo_db.work.find({}, {"id": 1})}
    exp_cat_ids = {int(d["id"]) for d in mongo_db.expense_categories.find({}, {"id": 1})}
    wallet_ids = {int(d["id"]) for d in mongo_db.portal_wallets.find({}, {"id": 1})}

    dangling: Dict[str, int] = {
        "work.personId": 0,
        "payments.personId": 0,
        "payments.workId": 0,
        "expenses.categoryId": 0,
        "expenses.workId": 0,
        "wallet_transactions.walletId": 0,
    }

    for w in mongo_db.work.find({}, {"id": 1, "personId": 1}):
        if int(w["personId"]) not in people_ids:
            dangling["work.personId"] += 1
            errors.append(f"Dangling work.personId: work id={w['id']} -> personId={w['personId']}")

    for p in mongo_db.payments.find({}, {"id": 1, "personId": 1, "workId": 1}):
        if int(p["personId"]) not in people_ids:
            dangling["payments.personId"] += 1
            errors.append(f"Dangling payments.personId: payment id={p['id']} -> personId={p['personId']}")
        if p.get("workId") is not None and int(p["workId"]) not in work_ids:
            dangling["payments.workId"] += 1
            errors.append(f"Dangling payments.workId: payment id={p['id']} -> workId={p['workId']}")

    for e in mongo_db.expenses.find({}, {"id": 1, "categoryId": 1, "workId": 1}):
        if e.get("categoryId") is not None and int(e["categoryId"]) not in exp_cat_ids:
            dangling["expenses.categoryId"] += 1
            errors.append(f"Dangling expenses.categoryId: expense id={e['id']} -> categoryId={e['categoryId']}")
        if e.get("workId") is not None and int(e["workId"]) not in work_ids:
            dangling["expenses.workId"] += 1
            errors.append(f"Dangling expenses.workId: expense id={e['id']} -> workId={e['workId']}")

    for tx in mongo_db.wallet_transactions.find({}, {"id": 1, "walletId": 1}):
        if int(tx["walletId"]) not in wallet_ids:
            dangling["wallet_transactions.walletId"] += 1
            errors.append(f"Dangling wallet_transactions.walletId: tx id={tx['id']} -> walletId={tx['walletId']}")

    counter_status: Dict[str, Dict[str, int]] = {}
    for col in SEQUENCE_COLLECTIONS:
        docs = list(mongo_db[col].find({}, {"id": 1}))
        max_id = max((int(d["id"]) for d in docs), default=0)
        c_doc = mongo_db.counters.find_one({"_id": col})
        seq = int(c_doc.get("seq", 0)) if c_doc else -1
        counter_status[col] = {"max_id": max_id, "counter_seq": seq}
        if seq < max_id:
            errors.append(f"Counter lag for {col}: counter.seq={seq} < MAX(id)={max_id}")

    return {"dangling": dangling, "counters": counter_status}


def _check_top_query_parity(
    sqlite_path: str,
    mongo_db,
    mongo_client,
    errors: List[str],
) -> List[str]:
    checked_queries: List[str] = []
    today_str = today_date_str()

    # Collect up to 3 historical payment/expense dates for Rojmel parity
    with sqlite3.connect(f"file:{sqlite_path}?mode=ro", uri=True) as conn:
        rows = conn.execute(
            """SELECT DISTINCT dt FROM (
                SELECT payment_date AS dt FROM payments
                UNION
                SELECT expense_date AS dt FROM expenses
                UNION
                SELECT close_date AS dt FROM rojmel_day_closes
            ) ORDER BY dt DESC LIMIT 3"""
        ).fetchall()
    rojmel_dates = [today_str] + [r[0] for r in rows if r[0] and r[0] != today_str]

    def run_suite(dash_svc, vce_svc, rep_svc, ppl_svc, srch_svc) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "dashboard_all": _normalize_for_diff(dash_svc.get_dashboard_data(preset="all")),
            "dashboard_this_month": _normalize_for_diff(dash_svc.get_dashboard_data(preset="this_month")),
            "people": _normalize_for_diff(ppl_svc.list_all()),
            "search_min_1000": _normalize_for_diff(srch_svc.unified_search(min_amount=1000)),
        }
        for rtype in ("balance_sheet", "accrual_pnl", "person_wise", "outstanding"):
            out[f"report_{rtype}"] = _normalize_for_diff(rep_svc.get_financial_report(rtype, preset="all"))
        for dt in rojmel_dates:
            out[f"rojmel_{dt}"] = _normalize_for_diff(vce_svc.get_daily_rojmel(dt))
        return out

    with _sqlite_context(sqlite_path):
        sql_results = run_suite(
            DashboardService(sqlite_path),
            VceService(sqlite_path),
            ReportService(sqlite_path),
            PersonService(sqlite_path),
            SearchService(sqlite_path),
        )

    with _mongo_context(mongo_db, mongo_client=mongo_client):
        mongo_results = run_suite(
            DashboardService(),
            VceService(),
            ReportService(),
            PersonService(),
            SearchService(),
        )

    for key in sql_results:
        checked_queries.append(key)
        diffs: List[str] = []
        _collect_diff(sql_results[key], mongo_results[key], key, diffs)
        errors.extend(diffs)

    return checked_queries


def run_validation(
    reader: SqlSourceReader,
    mongo_db,
    *,
    sqlite_path: Optional[str] = None,
    mongo_client=None,
    verify_parity: bool = True,
) -> Dict[str, Any]:
    """Runs count, financial checksum, referential integrity, counter, and query-parity checks."""
    errors: List[str] = []
    counts = _check_counts(reader._conn, mongo_db, errors)
    checksums = _check_financial_checksums(reader._conn, mongo_db, errors)
    integrity = _check_referential_and_counter_integrity(mongo_db, errors)

    parity_queries: List[str] = []
    if verify_parity and sqlite_path:
        parity_queries = _check_top_query_parity(sqlite_path, mongo_db, mongo_client, errors)

    return {
        "passed": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "counts": counts,
        "checksums": checksums,
        "integrity": integrity,
        "parity_queries_checked": parity_queries,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate VCE SQL-to-MongoDB migration parity and integrity.")
    parser.add_argument("--source", choices=["sqlite", "postgres"], default="sqlite")
    parser.add_argument("--sqlite-path", default=settings.DB_PATH)
    parser.add_argument("--pg-url", default=settings.DATABASE_URL)
    parser.add_argument("--target-db", default=settings.MONGODB_DB_NAME)
    parser.add_argument("--skip-parity", action="store_true", help="Skip service-level top query JSON parity diff")
    parser.add_argument("--json-out", default=None, help="Optional file path to write JSON validation report")
    args = parser.parse_args(argv)

    mongo_db = get_mongo_db(args.target_db)
    try:
        with SqlSourceReader(
            source_type=args.source,
            sqlite_path=args.sqlite_path,
            pg_url=args.pg_url,
        ) as reader:
            report = run_validation(
                reader,
                mongo_db,
                sqlite_path=args.sqlite_path if args.source == "sqlite" else None,
                verify_parity=(not args.skip_parity and args.source == "sqlite"),
            )
        rendered = json.dumps(report, indent=2, default=str)
        if args.json_out:
            out_path = Path(args.json_out)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(rendered, encoding="utf-8")
        print(rendered)
        return 0 if report["passed"] else 1
    finally:
        close_mongo_client()


if __name__ == "__main__":
    sys.exit(main())
