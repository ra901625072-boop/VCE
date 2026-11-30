"""Comprehensive Project Verification Script for VCE (MongoDB Atlas M0 & SQLite)."""
import sqlite3
import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_db, is_mongodb
from backend.database.mongo_schema import COLLECTION_VALIDATORS, SEQUENCE_COLLECTIONS, build_collection_indexes


def verify_architecture_structure() -> bool:
    print("\n--- 1. Verifying Architecture Directory Structure ---")
    required_paths = [
        "frontend/index.html",
        "frontend/package.json",
        "frontend/vite.config.ts",
        "frontend/src/main.tsx",
        "frontend/src/App.tsx",
        "backend/main.py",
        "backend/core/config.py",
        "backend/core/security.py",
        "backend/core/validation.py",
        "backend/core/exceptions.py",
        "backend/database/connection.py",
        "backend/database/migrations.py",
        "backend/database/models.py",
        "backend/database/mongo_schema.py",
        "backend/database/queries.py",
        "backend/services/auth_service.py",
        "backend/services/person_service.py",
        "backend/services/work_service.py",
        "backend/services/payment_service.py",
        "backend/services/expense_service.py",
        "backend/services/savings_service.py",
        "backend/services/dashboard_service.py",
        "backend/services/report_service.py",
        "backend/services/search_service.py",
        "backend/services/settings_service.py",
        "backend/services/vce_service.py",
        "scripts/seed_database.py",
        "scripts/backup_database.py",
        "scripts/reset_database.py",
        "scripts/etl_sql_to_mongo.py",
        "scripts/validate_mongo_migration.py",
        "scripts/benchmark_mongo_vs_sql.py",
        "scripts/cutover_preflight.py",
        ".github/workflows/mongo-backup.yml",
        ".github/workflows/ci.yml",
        "docs/migration/03-cutover-runbook.md",
        "database/seeds/default_categories.json",
        "database/seeds/demo_data.json",
        "database/backups/.gitkeep",
        "README.md",
        "pytest.ini",
    ]

    all_ok = True
    for p in required_paths:
        if not (ROOT_DIR / p).exists():
            print(f"  [MISSING] {p}")
            all_ok = False
    if all_ok:
        print(f"  [PASS] All {len(required_paths)} required architecture files exist!")
    return all_ok


def verify_mongo_schema_definitions() -> bool:
    print("\n--- 2. Verifying MongoDB Schema, Validators, Counters & Indexes ---")
    indexes = build_collection_indexes()
    if len(SEQUENCE_COLLECTIONS) != 16:
        print(f"  [FAIL] Expected 16 sequence collections, got {len(SEQUENCE_COLLECTIONS)}")
        return False
    if len(COLLECTION_VALIDATORS) < 10:
        print(f"  [FAIL] Incomplete COLLECTION_VALIDATORS: {len(COLLECTION_VALIDATORS)}")
        return False

    if is_mongodb():
        try:
            db = get_mongo_db()
            existing_cols = set(db.list_collection_names())
            expected_cols = set(SEQUENCE_COLLECTIONS) | {"panchayat_profile", "settings", "counters"}
            missing = sorted(expected_cols - existing_cols)
            if missing:
                print(f"  [FAIL] Missing live MongoDB collections: {missing}")
                return False
            print(f"  [PASS] All {len(expected_cols)} live MongoDB collections verified.")
            for col_name, idx_models in indexes.items():
                live_idx = db[col_name].index_information()
                for model in idx_models:
                    name = model.document.get("name")
                    if name and name not in live_idx:
                        print(f"  [FAIL] Missing index {name} on MongoDB collection {col_name}")
                        return False
            print("  [PASS] All live MongoDB indexes verified.")
        finally:
            close_mongo_client()
    else:
        print(
            f"  [PASS] Static MongoDB schema contract verified "
            f"({len(SEQUENCE_COLLECTIONS)} sequence collections, {len(COLLECTION_VALIDATORS)} validators, "
            f"{sum(len(v) for v in indexes.values())} index definitions)."
        )
    return True


def verify_sqlite_schema_if_active() -> bool:
    if is_mongodb():
        return True
    print("\n--- 3. Verifying Local SQLite Fallback Database ---")
    db_file = Path(settings.DB_PATH)
    if not db_file.exists():
        print(f"  [WARN] SQLite database file not found at {db_file} (skipping live SQLite check)")
        return True

    conn = sqlite3.connect(db_file)
    cur = conn.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table';")
    tables = {r[0] for r in cur.fetchall()}
    required_tables = {
        "people",
        "work",
        "payments",
        "expenses",
        "savings",
        "work_categories",
        "work_statuses",
        "payment_methods",
        "expense_categories",
        "activity_log",
        "settings",
        "portal_wallets",
        "wallet_transactions",
        "dept_work_orders",
        "panchayat_remittances",
        "rojmel_day_closes",
        "panchayat_profile",
    }
    missing = sorted(required_tables - tables)
    conn.close()
    if missing:
        print(f"  [FAIL] Missing SQLite tables: {missing}")
        return False
    print(f"  [PASS] All {len(required_tables)} SQLite tables verified.")
    return True


def run_all_checks() -> int:
    print("====================================================")
    print("  VCE WORK & MONEY FLOW TRACKER — VERIFICATION SUITE")
    print("====================================================")
    arch_ok = verify_architecture_structure()
    mongo_ok = verify_mongo_schema_definitions()
    sqlite_ok = verify_sqlite_schema_if_active()

    if arch_ok and mongo_ok and sqlite_ok:
        print("\n====================================================")
        print("  ALL ARCHITECTURE & SCHEMA CHECKS PASSED!")
        print("====================================================")
        return 0
    print("\nSome verification checks failed. Review output above.")
    return 1


if __name__ == "__main__":
    sys.exit(run_all_checks())
