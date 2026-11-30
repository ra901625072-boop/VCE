"""Milestone 3 tests: MongoDB Dashboard, Reports (11 types + exports), Search, VCE ops, and SQL-vs-MongoDB parity."""
from datetime import date
import pytest
from fastapi.testclient import TestClient

from backend.core.config import settings
from backend.database import connection as db_conn
from backend.database.mongo_schema import init_mongo
from backend.main import app
from backend.schemas.expense import ExpenseCreate
from backend.schemas.payment import PaymentCreate
from backend.schemas.person import PersonCreate
from backend.schemas.vce import (
    DeptWorkOrderCreate,
    DeptWorkOrderUpdate,
    PanchayatProfileUpdate,
    PanchayatRemittanceCreate,
    RojmelDayCloseCreate,
    WalletTopupRequest,
)
from backend.schemas.work import WorkCreate
from backend.services.dashboard_service import DashboardService
from backend.services.expense_service import ExpenseService
from backend.services.payment_service import PaymentService
from backend.services.person_service import PersonService
from backend.services.report_service import ReportService
from backend.services.search_service import SearchService
from backend.services.vce_service import VceService
from backend.services.work_service import WorkService
from tests.mongo_double import InMemoryMongoClient


@pytest.fixture
def mongo_client_env():
    """Provides a TestClient wired to the in-memory MongoDB backend."""
    client = InMemoryMongoClient()
    old_client = db_conn._mongo_client
    old_uri = settings.MONGODB_URI
    old_backend = settings.DB_BACKEND
    old_db_name = settings.MONGODB_DB_NAME
    old_req_auth = settings.REQUIRE_AUTH

    db_conn._mongo_client = client
    settings.MONGODB_URI = "mongodb://localhost:27017/vce_m3_test"
    settings.DB_BACKEND = "mongodb"
    settings.MONGODB_DB_NAME = "vce_m3_test"
    settings.REQUIRE_AUTH = False

    init_mongo(client["vce_m3_test"])
    with TestClient(app) as tc:
        yield tc, client["vce_m3_test"]

    db_conn._mongo_client = old_client
    settings.MONGODB_URI = old_uri
    settings.DB_BACKEND = old_backend
    settings.MONGODB_DB_NAME = old_db_name
    settings.REQUIRE_AUTH = old_req_auth


def _seed_sample_ledger(db_path=None):
    """Seeds an identical multi-entity scenario using active services (SQLite or MongoDB)."""
    today_str = date.today().strftime("%Y-%m-%d")
    p_svc = PersonService(db_path)
    w_svc = WorkService(db_path)
    pay_svc = PaymentService(db_path)
    exp_svc = ExpenseService(db_path)
    vce_svc = VceService(db_path)

    vce_svc.update_profile(
        PanchayatProfileUpdate(
            district="Mehsana",
            taluka="Kadi",
            gram_panchayat="Pali",
            center_id="EGRAM-001",
            vce_name="Akshay Rajput",
            vce_phone="9876543210",
            talati_name="D. Patel",
        )
    )

    wallets = vce_svc.get_wallets()
    anyror_id = next(w["id"] for w in wallets if "AnyRoR" in w["portal_name"])
    vce_svc.topup_wallet(
        anyror_id,
        WalletTopupRequest(amount=20000, payment_method="Cash", reference_no="CASH-01", notes="Drawer cash"),
    )

    c1 = p_svc.create(PersonCreate(name="Kishan Patel", phone="9898012345", village="Pali", citizen_type="Farmer"))
    c2 = p_svc.create(PersonCreate(name="Meena Parmar", phone="9898054321", village="Pali"))

    w1 = w_svc.create(
        WorkCreate(
            person_id=c1["id"],
            title="7/12 RoR Extract",
            category="AnyRoR Land Records (7/12 & 8-A)",
            service_category="AnyRoR Land Records (7/12 & 8-A)",
            portal_name="AnyRoR",
            agreed_amount=2500,
            portal_cost=500,
            panchayat_share=500,
            vce_commission=1500,
            status="Completed",
            start_date=today_str,
            deadline=today_str,
        )
    )
    w2 = w_svc.create(
        WorkCreate(
            person_id=c2["id"],
            title="Income Certificate",
            category="Digital Gujarat Certificates",
            agreed_amount=5000,
            status="In Progress",
            start_date=today_str,
            deadline=today_str,
        )
    )

    pay_svc.create(
        PaymentCreate(
            person_id=c1["id"],
            work_id=w1["id"],
            amount=2500,
            payment_method="Cash",
            payment_date=today_str,
            payment_time="10:30:00",
        )
    )
    pay_svc.create(
        PaymentCreate(
            person_id=c2["id"],
            work_id=w2["id"],
            amount=2000,
            payment_method="UPI",
            payment_date=today_str,
            payment_time="11:00:00",
            transaction_reference="UPI-999",
        )
    )
    pay_svc.create(
        PaymentCreate(
            person_id=c2["id"],
            work_id=None,
            amount=1000,
            payment_method="Udhar",
            payment_date=today_str,
            payment_time="11:30:00",
            notes="Pending copy fee",
        )
    )

    exp_svc.create(
        ExpenseCreate(
            title="A4 Paper Ream",
            amount=3000,
            payment_method="Cash",
            expense_date=today_str,
            expense_time="12:00:00",
            vendor="Ambica",
        )
    )

    order = vce_svc.create_dept_order(
        DeptWorkOrderCreate(
            dept_name="Health Department",
            scheme_name="PM-JAY Drive",
            target_units=100,
            completed_units=100,
            unit_rate=2000,
            claim_status="Partial Disbursed",
            order_date=today_str,
        )
    )
    vce_svc.update_dept_order(
        order["id"],
        DeptWorkOrderUpdate(amount_received=150000, tds_deducted=4000, disallowed_amount=6000, disbursement_date=today_str),
    )

    vce_svc.create_remittance(
        PanchayatRemittanceCreate(
            amount=500,
            payment_method="Cash",
            remittance_date=today_str,
            talati_receipt_no="TR-2026-01",
        )
    )
    vce_svc.close_rojmel_day(
        RojmelDayCloseCreate(
            close_date=today_str,
            physical_cash_total=10000,
            denominations_json='{"500": 20}',
            closed_by="Akshay",
        )
    )


def test_sql_vs_mongo_full_parity(temp_db):
    """Runs identical operations on SQLite and MongoDB and verifies zero-paise parity across Dashboard, Rojmel, Reports & Search."""
    today_str = date.today().strftime("%Y-%m-%d")

    # 1. Seed & query SQLite
    _seed_sample_ledger(temp_db)
    sql_dash = DashboardService(temp_db).get_dashboard_data(preset="all").model_dump()
    sql_rojmel = VceService(temp_db).get_daily_rojmel(today_str).model_dump()
    sql_reports = {
        rt: ReportService(temp_db).get_financial_report(rt, preset="all")
        for rt in (
            "revenue",
            "expense",
            "person_wise",
            "work_wise",
            "outstanding",
            "dept_claims",
            "panchayat_share",
            "payment_method",
            "balance_sheet",
            "accrual_pnl",
            "profit",
        )
    }
    sql_search = SearchService(temp_db).unified_search(query="Pali", min_amount=1000)

    # 2. Seed & query MongoDB
    client = InMemoryMongoClient()
    old_client = db_conn._mongo_client
    old_uri = settings.MONGODB_URI
    old_backend = settings.DB_BACKEND
    old_db_name = settings.MONGODB_DB_NAME
    try:
        db_conn._mongo_client = client
        settings.MONGODB_URI = "mongodb://localhost:27017/vce_parity"
        settings.DB_BACKEND = "mongodb"
        settings.MONGODB_DB_NAME = "vce_parity"
        init_mongo(client["vce_parity"])

        _seed_sample_ledger(None)
        mongo_dash = DashboardService().get_dashboard_data(preset="all").model_dump()
        mongo_rojmel = VceService().get_daily_rojmel(today_str).model_dump()
        mongo_reports = {
            rt: ReportService().get_financial_report(rt, preset="all")
            for rt in sql_reports
        }
        mongo_search = SearchService().unified_search(query="Pali", min_amount=1000)
    finally:
        db_conn._mongo_client = old_client
        settings.MONGODB_URI = old_uri
        settings.DB_BACKEND = old_backend
        settings.MONGODB_DB_NAME = old_db_name

    # 3. Verify Dashboard Metrics Parity
    assert mongo_dash["metrics"] == sql_dash["metrics"]
    assert len(mongo_dash["portal_wallets"]) == len(sql_dash["portal_wallets"])
    assert mongo_dash["panchayat_profile"]["gram_panchayat"] == "Pali"

    # 4. Verify Rojmel Parity
    for key in (
        "opening_cash",
        "opening_bank",
        "today_citizen_cash",
        "today_citizen_upi",
        "today_dept_received",
        "total_aavak",
        "today_expenses_cash",
        "today_expenses_online",
        "today_wallet_topups",
        "today_wallet_recharges_cash",
        "today_panchayat_remitted",
        "total_javak",
        "closing_cash",
        "closing_bank",
        "is_cash_deficit",
        "net_commission_earned",
        "today_udhar_given",
        "today_udhar_recovered",
        "is_day_closed",
    ):
        assert mongo_rojmel[key] == sql_rojmel[key], f"Rojmel mismatch on {key}"
    assert mongo_rojmel["day_close_info"]["cash_variance"] == sql_rojmel["day_close_info"]["cash_variance"]

    # 5. Verify all 11 Report Types Parity
    for rt, s_rep in sql_reports.items():
        m_rep = mongo_reports[rt]
        if "count" in s_rep:
            assert m_rep["count"] == s_rep["count"], f"Count mismatch on {rt}"
        for field in ("total_amount", "total_assets", "total_liabilities", "equity", "total_revenue", "total_expenses", "net_profit", "revenue", "expenses", "profit"):
            if field in s_rep:
                assert m_rep[field] == s_rep[field], f"Report {rt} mismatch on {field}"

    # 6. Verify Search Parity
    assert mongo_search["total_matches"] == sql_search["total_matches"]


def test_mongo_vce_http_endpoints_and_exports(mongo_client_env):
    tc, _ = mongo_client_env
    _seed_sample_ledger(None)

    dash_res = tc.get("/api/dashboard?preset=all")
    assert dash_res.status_code == 200
    assert dash_res.json()["metrics"]["total_pending_udhar"] == 4000

    roj_res = tc.get("/api/vce/rojmel")
    assert roj_res.status_code == 200
    assert roj_res.json()["is_day_closed"] is True

    search_res = tc.get("/api/search?q=Kishan&types=person,work,payment")
    assert search_res.status_code == 200
    assert search_res.json()["total_matches"] >= 3

    for fmt, mime in (("csv", "text/csv"), ("excel", "spreadsheetml"), ("pdf", "application/pdf")):
        exp_res = tc.get(f"/api/reports/export?type=balance_sheet&format={fmt}&preset=all")
        assert exp_res.status_code == 200
        assert mime in exp_res.headers["content-type"]

    # Delete dept order endpoint
    orders = tc.get("/api/vce/dept-orders").json()
    assert len(orders) == 1
    del_res = tc.delete(f"/api/vce/dept-orders/{orders[0]['id']}")
    assert del_res.status_code == 204
    assert tc.get("/api/vce/dept-orders").json() == []
