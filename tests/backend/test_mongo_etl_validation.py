"""Milestone 4 tests: SQL->MongoDB ETL, validation parity, quarantine, backups, concurrency, and benchmark."""
import gzip
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from bson import json_util

from backend.core.config import settings
from backend.database.mongo_schema import SEQUENCE_COLLECTIONS
from backend.schemas.expense import ExpenseCreate
from backend.schemas.payment import PaymentCreate
from backend.schemas.person import PersonCreate
from backend.schemas.savings import SavingsCreate
from backend.schemas.vce import (
    DeptWorkOrderCreate,
    DeptWorkOrderUpdate,
    PanchayatProfileUpdate,
    PanchayatRemittanceCreate,
    RojmelDayCloseCreate,
    WalletTopupRequest,
)
from backend.schemas.work import WorkCreate
from backend.services.expense_service import ExpenseService
from backend.services.payment_service import PaymentService
from backend.services.person_service import PersonService
from backend.services.savings_service import SavingsService
from backend.services.settings_service import SettingsService
from backend.services.vce_service import VceService
from backend.services.work_service import WorkService
from backend.utils.dates import today_date_str
from scripts.backup_database import backup, backup_mongo_json_snapshot, prune_old_backups
from scripts.benchmark_mongo_vs_sql import run_benchmark
from scripts.etl_sql_to_mongo import EtlQuarantineError, SqlSourceReader, deterministic_object_id, run_etl
from scripts.reset_database import reset_mongo
from scripts.validate_mongo_migration import run_validation
from scripts.verify_project import verify_architecture_structure, verify_mongo_schema_definitions
from tests.mongo_double import InMemoryMongoClient


def _populate_rich_sqlite(db_path: str) -> str:
    today = today_date_str()
    p_svc = PersonService(db_path)
    w_svc = WorkService(db_path)
    pay_svc = PaymentService(db_path)
    exp_svc = ExpenseService(db_path)
    sav_svc = SavingsService(db_path)
    set_svc = SettingsService(db_path)
    vce_svc = VceService(db_path)

    vce_svc.update_profile(
        PanchayatProfileUpdate(
            district="Banaskantha",
            taluka="Palanpur",
            gram_panchayat="Pali",
            center_id="GJ-BK-001",
            vce_name="Akshay Rajput",
            talati_name="R. Patel",
        )
    )
    wallets = vce_svc.get_wallets()
    vce_svc.topup_wallet(wallets[0]["id"], WalletTopupRequest(amount=250000, payment_method="Cash", reference_no="TOP-1"))
    vce_svc.topup_wallet(wallets[1]["id"], WalletTopupRequest(amount=150000, payment_method="UPI", reference_no="TOP-2"))

    p1 = p_svc.create(PersonCreate(name="Ramesh Patel", phone="9898001122", village="Pali"))
    p2 = p_svc.create(PersonCreate(name="Kiran Solanki", phone="9876543210", village="Virpur"))

    w1 = w_svc.create(
        WorkCreate(
            person_id=p1["id"],
            title="7/12 Land Extract",
            category="AnyRoR Land Records (7/12 & 8-A)",
            service_category="AnyRoR Land Records (7/12 & 8-A)",
            portal_name="AnyRoR Land Records",
            agreed_amount=10000,
            portal_cost=2000,
            panchayat_share=1500,
            vce_commission=6500,
            status="Completed / Delivered",
            start_date=today,
            deadline=today,
        )
    )
    w2 = w_svc.create(
        WorkCreate(
            person_id=p2["id"],
            title="Caste Certificate",
            category="Digital Gujarat Certificates",
            portal_name="Digital Gujarat Portal",
            agreed_amount=8000,
            portal_cost=1000,
            panchayat_share=1000,
            vce_commission=6000,
            status="In Progress",
            start_date=today,
            deadline=today,
        )
    )

    pay_svc.create(
        PaymentCreate(
            person_id=p1["id"],
            work_id=w1["id"],
            amount=10000,
            payment_method="Cash",
            payment_status="received",
            payment_date=today,
            payment_time="10:30:00",
        )
    )
    pay_svc.create(
        PaymentCreate(
            person_id=p2["id"],
            work_id=w2["id"],
            amount=3000,
            payment_method="Udhar",
            payment_status="received",
            payment_date=today,
            payment_time="11:00:00",
        )
    )

    cats = set_svc.list_expense_categories()
    exp_svc.create(
        ExpenseCreate(
            title="A4 Paper Rim",
            category_id=cats[0]["id"],
            amount=2200,
            payment_method="Cash",
            expense_date=today,
            expense_time="12:15:00",
            work_id=w1["id"],
        )
    )
    sav_svc.create(SavingsCreate(title="Printer Fund", target_amount=150000, saved_amount=40000))

    order = vce_svc.create_dept_order(
        DeptWorkOrderCreate(
            dept_name="Agriculture",
            scheme_name="iKhedut Entry",
            order_ref="ORD-99",
            target_units=100,
            completed_units=40,
            unit_rate=2000,
            claim_status="Submitted",
            order_date=today,
        )
    )
    vce_svc.update_dept_order(order["id"], DeptWorkOrderUpdate(amount_received=30000, tds_deducted=2000, disbursement_date=today))
    vce_svc.create_remittance(
        PanchayatRemittanceCreate(
            amount=1500,
            payment_method="Cash",
            remittance_date=today,
            talati_receipt_no="TAL-101",
        )
    )
    vce_svc.close_rojmel_day(
        RojmelDayCloseCreate(
            close_date=today,
            physical_cash_total=6300,
            denominations_json='{"500": 12, "100": 3}',
            closed_by="Akshay Rajput",
        )
    )

    # Legacy tuple password formatting
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            "UPDATE users SET password_hash = '(legacyhash,legacysalt)', salt = '(legacyhash,legacysalt)' WHERE id = 1"
        )
        conn.commit()
    return today


def test_etl_idempotency_and_full_validation_parity(temp_db, tmp_path):
    _populate_rich_sqlite(temp_db)
    client = InMemoryMongoClient()
    mongo_db = client["vce_etl_test"]

    with SqlSourceReader(source_type="sqlite", sqlite_path=temp_db) as reader:
        res1 = run_etl(reader, mongo_db, quarantine_path=tmp_path / "q.jsonl")
        # Idempotent second run must not create duplicates or change _id values
        first_ids = {d["id"]: d["_id"] for d in mongo_db.work.find({})}
        res2 = run_etl(reader, mongo_db, quarantine_path=tmp_path / "q.jsonl")

    assert res1["quarantined_count"] == 0
    assert res2["counts"] == res1["counts"]
    assert {d["id"]: d["_id"] for d in mongo_db.work.find({})} == first_ids

    # Clean tuple format on migrated user
    u = mongo_db.users.find_one({"id": 1})
    assert u["passwordHash"] == "legacyhash"
    assert u["salt"] == "legacysalt"

    # Counters synced >= MAX(id)
    for col in SEQUENCE_COLLECTIONS:
        c_doc = mongo_db.counters.find_one({"_id": col})
        assert c_doc is not None
        max_col = max((d["id"] for d in mongo_db[col].find({})), default=0)
        assert c_doc["seq"] >= max_col

    # Validation & top query parity
    with SqlSourceReader(source_type="sqlite", sqlite_path=temp_db) as reader:
        val = run_validation(reader, mongo_db, sqlite_path=temp_db, mongo_client=client, verify_parity=True)
    assert val["passed"] is True, f"Unexpected validation errors: {val['errors']}"
    assert len(val["parity_queries_checked"]) >= 8

    # Ensure deterministic_object_id helper is stable across invocations
    assert deterministic_object_id("work", 42) == deterministic_object_id("work", 42)
    assert deterministic_object_id("work", 42) != deterministic_object_id("payments", 42)


def test_etl_quarantines_strict_orphans_and_validation_catches_drift(temp_db, tmp_path):
    today = _populate_rich_sqlite(temp_db)
    client = InMemoryMongoClient()
    mongo_db = client["vce_tamper_test"]

    with SqlSourceReader(source_type="sqlite", sqlite_path=temp_db) as reader:
        run_etl(reader, mongo_db)

    # Inject 1-paise drift + stale receivedAmount in Mongo and ensure validator catches both
    mongo_db.payments.update_one({"id": 1}, {"$inc": {"amount": 1}})
    mongo_db.work.update_one({"id": 1}, {"$set": {"receivedAmount": 999}})
    with SqlSourceReader(source_type="sqlite", sqlite_path=temp_db) as reader:
        tamper_val = run_validation(reader, mongo_db, verify_parity=False)
    assert tamper_val["passed"] is False
    assert any("receivedAmount drift" in e for e in tamper_val["errors"])

    # Inject orphaned optional expense FKs -> cleaned to None with warning; strict orphaned work FK -> quarantined + halt
    q_file = tmp_path / "etl_quarantine.jsonl"
    with sqlite3.connect(temp_db) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute(
            """INSERT INTO expenses (category_id, title, amount, payment_method, expense_date, expense_time, work_id, is_archived, created_at, updated_at)
               VALUES (9999, 'Legacy Orphan Cat Expense', 500, 'UPI', ?, '13:00:00', 8888, 0, ?, ?)""",
            (today, f"{today} 13:00:00", f"{today} 13:00:00"),
        )
        conn.execute(
            """INSERT INTO work (person_id, title, agreed_amount, status, created_at, updated_at)
               VALUES (99999, 'Orphaned Application', 5000, 'New', '2026-01-01 00:00:00', '2026-01-01 00:00:00')"""
        )
        conn.commit()

    with pytest.raises(EtlQuarantineError):
        with SqlSourceReader(source_type="sqlite", sqlite_path=temp_db) as reader:
            run_etl(reader, client["vce_orphan_test"], quarantine_path=q_file)

    orphan_exp = client["vce_orphan_test"].expenses.find_one({"title": "Legacy Orphan Cat Expense"})
    assert orphan_exp is not None
    assert orphan_exp["categoryId"] is None
    assert orphan_exp["workId"] is None

    assert q_file.exists()
    records = [json.loads(line) for line in q_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(records) == 1
    assert records[0]["table"] == "work"


def test_mongo_concurrency_and_transaction_abort_rollback(monkeypatch):
    from backend.database.mongo_schema import init_mongo

    client = InMemoryMongoClient()
    mongo_db = client["vce_concurrency_test"]
    init_mongo(mongo_db)

    monkeypatch.setattr(settings, "DB_BACKEND", "mongodb")
    monkeypatch.setattr(settings, "MONGODB_URI", "mongodb://test")
    monkeypatch.setattr(settings, "MONGODB_DB_NAME", "vce_concurrency_test")
    monkeypatch.setattr("backend.database.connection._mongo_client", client)

    vce_svc = VceService()
    wallets = vce_svc.get_wallets()
    target_wallet_id = wallets[0]["id"]
    initial_bal = wallets[0]["current_balance"]

    # Concurrent topups
    def do_topup(i: int):
        vce_svc.topup_wallet(target_wallet_id, WalletTopupRequest(amount=1000, payment_method="UPI", reference_no=f"T-{i}"))

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(do_topup, range(8)))

    refreshed = {w["id"]: w for w in vce_svc.get_wallets()}[target_wallet_id]
    assert refreshed["current_balance"] == initial_bal + 8000
    assert len(vce_svc.get_wallet_transactions(target_wallet_id, limit=50)) == 8

    # Abort inside work creation wallet deduction -> must roll back balance & wallet_transactions
    w_svc = WorkService()
    person = PersonService().create(PersonCreate(name="Rollback Citizen", village="Pali"))

    def failing_log(*args, **kwargs):
        if len(args) >= 2 and args[1] == "portal_wallet":
            raise RuntimeError("Simulated mid-transaction crash")
        return 1

    with patch("backend.services.work_service.mongo_log_activity", side_effect=failing_log):
        with pytest.raises(RuntimeError, match="Simulated mid-transaction crash"):
            w_svc.create(
                WorkCreate(
                    person_id=person["id"],
                    title="Fail Rollback App",
                    portal_name=wallets[0]["portal_name"],
                    portal_cost=2500,
                    agreed_amount=5000,
                    status="Completed / Delivered",
                )
            )

    after_abort = {w["id"]: w for w in vce_svc.get_wallets()}[target_wallet_id]
    assert after_abort["current_balance"] == initial_bal + 8000
    assert mongo_db.wallet_transactions.count_documents({"transactionType": "service_debit"}) == 0


def test_backup_reset_verify_and_benchmark_scripts(temp_db, tmp_path):
    # 1. SQLite backup & pruning
    b_dir = tmp_path / "backups"
    old_f = b_dir / "vce_2020-01-01_00-00-00.db"
    b_dir.mkdir(parents=True, exist_ok=True)
    old_f.write_text("old", encoding="utf-8")
    with patch.object(settings, "DB_PATH", temp_db), patch.object(settings, "DB_BACKEND", "sqlite"):
        dest = backup(backend="sqlite", backup_dir=b_dir, keep=1)
        assert dest is not None and dest.exists()
        assert prune_old_backups(b_dir, keep=1) >= 0

    # 2. Mongo Extended-JSON snapshot + reset_mongo
    client = InMemoryMongoClient()
    mdb = client["vce_ops_test"]
    reset_mongo(mdb)
    assert "counters" in mdb.list_collection_names()
    snap = backup_mongo_json_snapshot(mdb, b_dir)
    assert snap.exists()
    with gzip.open(snap, "rt", encoding="utf-8") as gz:
        parsed = json_util.loads(gz.read())
    assert "work_categories" in parsed

    # 3. Static project & schema verification checks
    assert verify_architecture_structure() is True
    assert verify_mongo_schema_definitions() is True

    # 4. Small-scale SQL vs Mongo benchmark smoke test
    bench = run_benchmark(scale="small", iterations=2, in_memory=True, target_db="vce_bench_test")
    assert bench["rows"]["people"] == 100
    assert set(bench["sql"].keys()) == {"dashboard_all", "rojmel_today", "people_list_all", "balance_sheet"}
    assert set(bench["mongo"].keys()) == {"dashboard_all", "rojmel_today", "people_list_all", "balance_sheet"}
