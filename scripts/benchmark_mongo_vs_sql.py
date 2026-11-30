"""SQL vs MongoDB latency benchmark for VCE Pali's top read/aggregation workloads."""
import argparse
import json
import os
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_db
from backend.database.migrations import init_db
from backend.services.dashboard_service import DashboardService
from backend.services.person_service import PersonService
from backend.services.report_service import ReportService
from backend.services.vce_service import VceService
from backend.utils.dates import now_utc_iso, today_date_str
from scripts.etl_sql_to_mongo import SqlSourceReader, run_etl
from scripts.validate_mongo_migration import _mongo_context


SCALE_PRESETS: Dict[str, Tuple[int, int, int, int]] = {
    "small": (100, 250, 350, 50),
    "medium": (1000, 2500, 3500, 500),
    "staging": (10000, 25000, 35000, 5000),
}


def seed_benchmark_sqlite(
    db_path: str,
    *,
    num_people: int,
    num_work: int,
    num_payments: int,
    num_expenses: int,
) -> None:
    """Populates a fresh SQLite DB with realistic synthetic ledger rows using batch inserts."""
    init_db(db_path)
    now = now_utc_iso()
    today = date.today()
    conn = sqlite3.connect(db_path)
    try:
        people_rows = [
            (
                f"Citizen {i}",
                f"98{i % 100000000:08d}",
                "Pali",
                f"{i % 10000:04d}",
                "General",
                0,
                now,
                now,
            )
            for i in range(1, num_people + 1)
        ]
        conn.executemany(
            """INSERT INTO people (name, phone, village, aadhaar_last4, citizen_type, is_archived, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            people_rows,
        )

        statuses = ("New", "In Progress", "Completed / Delivered")
        portals = ("Digital Gujarat Portal", "AnyRoR Land Records", "CSC Digital Seva")
        work_rows = [
            (
                ((i - 1) % num_people) + 1,
                f"Application {i}",
                "Digital Gujarat Certificates",
                5000 + (i % 5) * 1000,
                statuses[i % len(statuses)],
                (today - timedelta(days=i % 45)).strftime("%Y-%m-%d"),
                (today + timedelta(days=7)).strftime("%Y-%m-%d"),
                today.strftime("%Y-%m-%d") if i % 3 == 2 else None,
                portals[i % len(portals)],
                f"TK-BM-{i:06d}",
                500,
                1000,
                1500,
                0,
                now,
                now,
            )
            for i in range(1, num_work + 1)
        ]
        conn.executemany(
            """INSERT INTO work (person_id, title, category, agreed_amount, status, start_date, deadline, completed_date,
                                 portal_name, token_no, portal_cost, panchayat_share, vce_commission, is_archived, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            work_rows,
        )

        methods = ("Cash", "UPI", "Online", "Udhar")
        pay_rows = [
            (
                ((i - 1) % num_people) + 1,
                ((i - 1) % num_work) + 1 if num_work else None,
                2500 + (i % 4) * 500,
                methods[i % len(methods)],
                "received",
                (today - timedelta(days=i % 30)).strftime("%Y-%m-%d"),
                "11:00:00",
                now,
                now,
            )
            for i in range(1, num_payments + 1)
        ]
        conn.executemany(
            """INSERT INTO payments (person_id, work_id, amount, payment_method, payment_status,
                                     payment_date, payment_time, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            pay_rows,
        )

        exp_rows = [
            (
                ((i - 1) % 5) + 1,
                f"Center Expense {i}",
                1500 + (i % 6) * 500,
                "Cash" if i % 2 == 0 else "UPI",
                (today - timedelta(days=i % 30)).strftime("%Y-%m-%d"),
                "13:00:00",
                0,
                now,
                now,
            )
            for i in range(1, num_expenses + 1)
        ]
        conn.executemany(
            """INSERT INTO expenses (category_id, title, amount, payment_method, expense_date, expense_time, is_archived, created_at, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            exp_rows,
        )
        conn.commit()
    finally:
        conn.close()


def _measure_iterations(fn: Callable[[], Any], iterations: int) -> Dict[str, float]:
    fn()  # warmup
    timings_ms: List[float] = []
    for _ in range(iterations):
        t0 = time.perf_counter()
        fn()
        timings_ms.append((time.perf_counter() - t0) * 1000.0)
    timings_ms.sort()
    p95_idx = min(len(timings_ms) - 1, max(0, int(0.95 * len(timings_ms)) - 1))
    return {
        "p50_ms": round(statistics.median(timings_ms), 2),
        "p95_ms": round(timings_ms[p95_idx], 2),
        "max_ms": round(max(timings_ms), 2),
    }


def run_benchmark(
    *,
    scale: str = "small",
    iterations: int = 5,
    in_memory: bool = False,
    target_db: str = "vce_benchmark",
) -> Dict[str, Any]:
    num_people, num_work, num_payments, num_expenses = SCALE_PRESETS[scale]
    fd, tmp_sqlite = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    today_str = today_date_str()
    client = None

    try:
        seed_benchmark_sqlite(
            tmp_sqlite,
            num_people=num_people,
            num_work=num_work,
            num_payments=num_payments,
            num_expenses=num_expenses,
        )

        if in_memory:
            from tests.mongo_double import InMemoryMongoClient

            client = InMemoryMongoClient()
            mongo_db = client[target_db]
        else:
            mongo_db = get_mongo_db(target_db)
            mongo_db.client.drop_database(target_db)

        with SqlSourceReader(source_type="sqlite", sqlite_path=tmp_sqlite) as reader:
            etl_summary = run_etl(reader, mongo_db, batch_size=500)

        old_db_path = settings.DB_PATH
        settings.DB_PATH = tmp_sqlite
        try:
            sql_dash = DashboardService(tmp_sqlite)
            sql_vce = VceService(tmp_sqlite)
            sql_people = PersonService(tmp_sqlite)
            sql_report = ReportService(tmp_sqlite)

            sql_metrics = {
                "dashboard_all": _measure_iterations(lambda: sql_dash.get_dashboard_data("all"), iterations),
                "rojmel_today": _measure_iterations(lambda: sql_vce.get_daily_rojmel(today_str), iterations),
                "people_list_all": _measure_iterations(sql_people.list_all, iterations),
                "balance_sheet": _measure_iterations(
                    lambda: sql_report.get_financial_report("balance_sheet", "all"), iterations
                ),
            }
        finally:
            settings.DB_PATH = old_db_path

        with _mongo_context(mongo_db, mongo_client=client):
            m_dash = DashboardService()
            m_vce = VceService()
            m_people = PersonService()
            m_report = ReportService()

            mongo_metrics = {
                "dashboard_all": _measure_iterations(lambda: m_dash.get_dashboard_data("all"), iterations),
                "rojmel_today": _measure_iterations(lambda: m_vce.get_daily_rojmel(today_str), iterations),
                "people_list_all": _measure_iterations(m_people.list_all, iterations),
                "balance_sheet": _measure_iterations(
                    lambda: m_report.get_financial_report("balance_sheet", "all"), iterations
                ),
            }

        return {
            "scale": scale,
            "mode": "in_memory" if in_memory else "mongodb",
            "rows": {
                "people": num_people,
                "work": num_work,
                "payments": num_payments,
                "expenses": num_expenses,
            },
            "etl_counts": etl_summary["counts"],
            "sql": sql_metrics,
            "mongo": mongo_metrics,
        }
    finally:
        if not in_memory:
            close_mongo_client()
        try:
            os.remove(tmp_sqlite)
        except OSError:
            pass


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark VCE top queries: SQLite vs MongoDB.")
    parser.add_argument("--scale", choices=list(SCALE_PRESETS.keys()), default="small")
    parser.add_argument("--iterations", type=int, default=5)
    parser.add_argument("--in-memory", action="store_true", help="Benchmark against InMemoryMongoClient when mongod/Atlas is unavailable")
    parser.add_argument("--target-db", default="vce_benchmark")
    args = parser.parse_args(argv)

    if not args.in_memory and not settings.MONGODB_URI:
        print("MONGODB_URI not set; falling back to --in-memory mode.", file=sys.stderr)
        args.in_memory = True

    result = run_benchmark(
        scale=args.scale,
        iterations=args.iterations,
        in_memory=args.in_memory,
        target_db=args.target_db,
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
