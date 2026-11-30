"""Milestone 2 tests: Core services running end-to-end against MongoDB backend."""
import pytest
from fastapi.testclient import TestClient

from backend.core.config import settings
from backend.database import connection as db_conn
from backend.database.mongo_schema import init_mongo
from backend.main import app
from backend.schemas.auth import LoginRequest
from backend.schemas.expense import ExpenseCreate, ExpenseUpdate
from backend.schemas.payment import PaymentCreate, PaymentUpdate
from backend.schemas.person import PersonCreate, PersonUpdate
from backend.schemas.savings import SavingsCreate, SavingsUpdate
from backend.schemas.work import WorkCreate, WorkUpdate
from backend.services.auth_service import AuthService
from backend.services.expense_service import ExpenseService
from backend.services.payment_service import PaymentService
from backend.services.person_service import PersonService
from backend.services.savings_service import SavingsService
from backend.services.settings_service import SettingsService
from backend.services.work_service import WorkService
from tests.mongo_double import InMemoryMongoClient


@pytest.fixture
def mongo_env():
    """Configures an isolated in-memory MongoDB client and activates the MongoDB backend."""
    client = InMemoryMongoClient()
    old_client = db_conn._mongo_client
    old_uri = settings.MONGODB_URI
    old_backend = settings.DB_BACKEND
    old_db_name = settings.MONGODB_DB_NAME

    db_conn._mongo_client = client
    settings.MONGODB_URI = "mongodb://localhost:27017/vce_test"
    settings.DB_BACKEND = "mongodb"
    settings.MONGODB_DB_NAME = "vce_test"

    db = client["vce_test"]
    init_mongo(db)
    yield db

    db_conn._mongo_client = old_client
    settings.MONGODB_URI = old_uri
    settings.DB_BACKEND = old_backend
    settings.MONGODB_DB_NAME = old_db_name


def test_mongo_auth_and_health(mongo_env):
    auth = AuthService()
    resp = auth.authenticate(
        LoginRequest(username=settings.DEFAULT_OPERATOR_ID, password=settings.DEFAULT_OPERATOR_PASS)
    )
    assert resp.user.username == settings.DEFAULT_OPERATOR_ID
    assert resp.expires_in == 28800

    with TestClient(app) as tc:
        health = tc.get("/api/health")
        assert health.status_code == 200
        assert health.json()["database"] == "mongodb"
        assert health.json()["db_connected"] is True


def test_mongo_settings_and_savings(mongo_env):
    s_svc = SettingsService()
    cats = s_svc.list_work_categories()
    assert len(cats) == 9
    created_cat = s_svc.add_work_category("Custom Solar Subsidy")
    assert created_cat["id"] == 10
    s_svc.delete_work_category(created_cat["id"])
    assert len(s_svc.list_work_categories()) == 9

    s_svc.update_setting("theme", "carbon")
    assert s_svc.get_all_settings()["theme"] == "carbon"

    sav_svc = SavingsService()
    goal = sav_svc.create(SavingsCreate(title="New Printer", target_amount=200000, saved_amount=50000))
    assert goal["progress_percentage"] == 25.0
    updated_goal = sav_svc.update(goal["id"], SavingsUpdate(saved_amount=150000))
    assert updated_goal["progress_percentage"] == 75.0
    sav_svc.delete(goal["id"])
    assert sav_svc.list_all() == []


def test_mongo_people_work_payments_expenses_flow(mongo_env):
    p_svc = PersonService()
    w_svc = WorkService()
    pay_svc = PaymentService()
    exp_svc = ExpenseService()

    # 1. Create person & work
    person = p_svc.create(PersonCreate(name="Rameshbhai Patel", phone="9825011111", village="Pali"))
    work = w_svc.create(
        WorkCreate(
            person_id=person["id"],
            title="7/12 RoR Extract",
            portal_name="AnyRoR",
            agreed_amount=2500,
            portal_cost=500,
            panchayat_share=500,
            vce_commission=1500,
            status="Completed",
        )
    )
    assert work["token_no"].startswith("TK-")
    assert work["pending_amount"] == 2500

    # Verify AnyRoR portal wallet was atomically debited once
    anyror = mongo_env.portal_wallets.find_one({"portalName": "AnyRoR Land Records"})
    assert anyror["currentBalance"] == -500
    assert mongo_env.wallet_transactions.count_documents({"referenceNo": f"WORK-{work['id']}"}) == 1

    # Re-updating work as Completed must remain idempotent on wallet deduction
    w_svc.update(work["id"], WorkUpdate(notes="Verified printout"))
    assert mongo_env.wallet_transactions.count_documents({"referenceNo": f"WORK-{work['id']}"}) == 1

    # 2. Partial payment -> updates work.receivedAmount atomically
    pay1 = pay_svc.create(
        PaymentCreate(
            person_id=person["id"],
            work_id=work["id"],
            amount=1500,
            payment_method="Cash",
            payment_date="2026-09-20",
            payment_time="10:00:00",
        )
    )
    w_after_pay = w_svc.get_by_id(work["id"])
    assert w_after_pay["received_amount"] == 1500
    assert w_after_pay["pending_amount"] == 1000
    assert mongo_env.work.find_one({"id": work["id"]})["receivedAmount"] == 1500

    # Update payment amount & verify receivedAmount delta
    pay_svc.update(pay1["id"], PaymentUpdate(amount=2500))
    assert mongo_env.work.find_one({"id": work["id"]})["receivedAmount"] == 2500
    assert w_svc.get_by_id(work["id"])["pending_amount"] == 0

    # 3. Direct walk-in payment auto-creates Walk-in Citizen inside shared session
    walkin_pay = pay_svc.create(PaymentCreate(amount=2000, payment_method="UPI", person_name="CSC Counter"))
    assert walkin_pay["person_id"] is not None
    assert "Walk-in" in walkin_pay["person_name"]

    # 4. Expense linked to work + category
    exp_cats = SettingsService().list_expense_categories()
    exp = exp_svc.create(
        ExpenseCreate(
            category_id=exp_cats[0]["id"],
            work_id=work["id"],
            title="A4 Paper Pack",
            amount=30000,
            payment_method="Cash",
            expense_date="2026-09-20",
            expense_time="12:00:00",
        )
    )
    assert exp["category_name"] == exp_cats[0]["name"]
    assert exp["work_title"] == "7/12 RoR Extract"
    exp_svc.update(exp["id"], ExpenseUpdate(amount=32000))
    assert exp_svc.get_by_id(exp["id"])["amount"] == 32000

    # 5. Snapshot propagation on person rename & work rename
    p_svc.update(person["id"], PersonUpdate(name="Rameshbhai S. Patel"))
    assert w_svc.get_by_id(work["id"])["person_name"] == "Rameshbhai S. Patel"
    assert pay_svc.get_by_id(pay1["id"])["person_name"] == "Rameshbhai S. Patel"

    w_svc.update(work["id"], WorkUpdate(title="7/12 & 8-A Extract"))
    assert pay_svc.get_by_id(pay1["id"])["work_title"] == "7/12 & 8-A Extract"
    assert exp_svc.get_by_id(exp["id"])["work_title"] == "7/12 & 8-A Extract"

    # 6. Timeline & batch person list_all
    timeline = w_svc.get_timeline(work["id"])
    assert len(timeline["payments"]) == 1
    assert len(timeline["expenses"]) == 1
    assert len(timeline["activities"]) >= 3

    people_list = p_svc.list_all()
    ramesh = next(p for p in people_list if p["id"] == person["id"])
    assert ramesh["total_agreed"] == 2500
    assert ramesh["total_received"] == 2500
    assert ramesh["total_pending"] == 0

    detail = p_svc.get_full_detail(person["id"])
    assert len(detail["work_history"]) == 1
    assert len(detail["payment_history"]) == 1

    # 7. Delete payment restores pending_amount; soft archive & cascade delete
    pay_svc.delete(pay1["id"])
    assert mongo_env.work.find_one({"id": work["id"]})["receivedAmount"] == 0

    p_svc.delete(person["id"], cascade=False)
    assert p_svc.get_by_id(person["id"])["is_archived"] is True

    p_svc.delete(person["id"], cascade=True)
    assert len(p_svc.list_all(query="Rameshbhai", include_archived=True)) == 0
    assert exp_svc.get_by_id(exp["id"])["work_id"] is None


def test_mongo_transaction_rollback_on_failure(mongo_env, monkeypatch):
    p_svc = PersonService()
    w_svc = WorkService()
    person = p_svc.create(PersonCreate(name="Rollback Citizen"))
    initial_balance = mongo_env.portal_wallets.find_one({"portalName": "AnyRoR Land Records"})["currentBalance"]

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated mid-transaction crash")

    monkeypatch.setattr("backend.services.work_service.mongo_log_activity", _boom)
    with pytest.raises(RuntimeError, match="Simulated mid-transaction crash"):
        w_svc.create(
            WorkCreate(
                person_id=person["id"],
                title="Should Rollback",
                portal_name="AnyRoR",
                agreed_amount=2500,
                portal_cost=500,
                status="Completed",
            )
        )

    # Verify work doc and wallet debit rolled back atomically
    assert mongo_env.work.count_documents({"personId": person["id"]}) == 0
    assert mongo_env.portal_wallets.find_one({"portalName": "AnyRoR Land Records"})["currentBalance"] == initial_balance
