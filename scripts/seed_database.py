"""Script to seed the active VCE database (MongoDB or SQLite) with demo data."""
import json
import sys
from datetime import date, datetime, timedelta, timezone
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
from backend.database.connection import close_mongo_client, get_db, get_mongo_db, is_mongodb
from backend.database.migrations import init_db
from backend.schemas.expense import ExpenseCreate
from backend.schemas.payment import PaymentCreate
from backend.schemas.person import PersonCreate
from backend.schemas.vce import DeptWorkOrderCreate, PanchayatProfileUpdate, PanchayatRemittanceCreate
from backend.schemas.work import WorkCreate
from backend.services.expense_service import ExpenseService
from backend.services.payment_service import PaymentService
from backend.services.person_service import PersonService
from backend.services.settings_service import SettingsService
from backend.services.vce_service import VceService
from backend.services.work_service import WorkService
from backend.utils.dates import current_time_str, now_utc_iso
from backend.utils.money import rupees_to_paise


RESETTABLE_TX_COLLECTIONS = (
    "payments",
    "expenses",
    "work",
    "people",
    "dept_work_orders",
    "panchayat_remittances",
    "rojmel_day_closes",
    "wallet_transactions",
    "activity_log",
)


def seed():
    mongo_mode = is_mongodb()
    print(f"Initializing {'MongoDB' if mongo_mode else f'SQLite at: {settings.DB_PATH}'}")
    init_db(None if mongo_mode else settings.DB_PATH)

    seed_file = ROOT_DIR / "database" / "seeds" / "demo_data.json"
    if not seed_file.exists():
        print(f"Seed file not found: {seed_file}")
        return

    with open(seed_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    total_demo_records = sum(
        len(data.get(k, [])) for k in ["people", "work", "payments", "expenses", "dept_orders", "panchayat_remittances"]
    )
    if total_demo_records == 0:
        print("Demo dataset is empty. Database initialized with clean production schema and system lookup categories.")
        return

    db_arg = None if mongo_mode else settings.DB_PATH
    if mongo_mode:
        mdb = get_mongo_db()
        for col in RESETTABLE_TX_COLLECTIONS:
            mdb[col].delete_many({})
            mdb.counters.update_one({"_id": col}, {"$set": {"seq": 0}}, upsert=True)
    else:
        with get_db(settings.DB_PATH) as conn:
            for col in RESETTABLE_TX_COLLECTIONS:
                conn.execute(f"DELETE FROM {col}")
            conn.execute(
                "DELETE FROM sqlite_sequence WHERE name IN ('people', 'work', 'payments', 'expenses', 'dept_work_orders', 'panchayat_remittances', 'rojmel_day_closes', 'wallet_transactions', 'activity_log')"
            )

    person_service = PersonService(db_arg)
    work_service = WorkService(db_arg)
    payment_service = PaymentService(db_arg)
    expense_service = ExpenseService(db_arg)
    settings_service = SettingsService(db_arg)
    vce_service = VceService(db_arg)

    today = date.today()

    if "panchayat_profile" in data:
        prof = data["panchayat_profile"]
        vce_service.update_profile(
            PanchayatProfileUpdate(
                district=prof.get("district", ""),
                taluka=prof.get("taluka", ""),
                gram_panchayat=prof.get("gram_panchayat", ""),
                center_id=prof.get("center_id", ""),
                vce_name=prof.get("vce_name", ""),
                vce_phone=prof.get("vce_phone", ""),
                talati_name=prof.get("talati_name", ""),
            )
        )
        print(f"  + Configured Gram Panchayat Profile: {prof.get('gram_panchayat')}")

    if "portal_wallets" in data:
        print("\nSeeding Portal Wallets...")
        if mongo_mode:
            mdb = get_mongo_db()
            now_dt = datetime.now(timezone.utc)
            for w in data["portal_wallets"]:
                bal_paise = rupees_to_paise(w.get("current_balance_rupees", 0))
                alert_paise = rupees_to_paise(w.get("min_alert_rupees", 100))
                mdb.portal_wallets.update_one(
                    {"portalNameLower": w["portal_name"].lower()},
                    {
                        "$set": {
                            "currentBalance": bal_paise,
                            "minAlertBalance": alert_paise,
                            "lastRechargeDate": today.strftime("%Y-%m-%d"),
                            "updatedAt": now_dt,
                        }
                    },
                )
                print(f"  + Seeded portal wallet: {w['portal_name']} (Rs.{w.get('current_balance_rupees', 0):.2f})")
        else:
            with get_db(settings.DB_PATH) as conn:
                for w in data["portal_wallets"]:
                    bal_paise = rupees_to_paise(w.get("current_balance_rupees", 0))
                    alert_paise = rupees_to_paise(w.get("min_alert_rupees", 100))
                    conn.execute(
                        """INSERT INTO portal_wallets (portal_name, current_balance, min_alert_balance, last_recharge_date, updated_at)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(portal_name) DO UPDATE SET 
                               current_balance = excluded.current_balance,
                               min_alert_balance = excluded.min_alert_balance,
                               last_recharge_date = excluded.last_recharge_date,
                               updated_at = excluded.updated_at""",
                        (w["portal_name"], bal_paise, alert_paise, today.strftime("%Y-%m-%d"), now_utc_iso()),
                    )
                    print(f"  + Seeded portal wallet: {w['portal_name']} (Rs.{w.get('current_balance_rupees', 0):.2f})")

    people_map = {}
    print("\nSeeding Gujarat e-Gram Citizens & Farmers...")
    for p_data in data.get("people", []):
        created = person_service.create(PersonCreate(**p_data))
        people_map[created["name"]] = created["id"]
        print(f"  + Created citizen: {created['name']} (ID: {created['id']})")

    work_map = {}
    print("\nSeeding Service Applications (AnyRoR, Digital Gujarat, iKhedut)...")
    for w_data in data.get("work", []):
        w_copy = dict(w_data)
        p_name = w_copy.pop("person_name")
        p_id = people_map.get(p_name)
        if not p_id:
            continue
        rupees = w_copy.pop("agreed_amount_rupees")
        days_ahead = w_copy.pop("deadline_days_ahead", 0)
        deadline = (today + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
        start_days_ago = w_copy.pop("days_ago", 0)
        start_date = (today - timedelta(days=start_days_ago)).strftime("%Y-%m-%d")
        completed_days_ago = w_copy.pop("completed_days_ago", None)
        completed_date = (
            (today - timedelta(days=completed_days_ago)).strftime("%Y-%m-%d")
            if completed_days_ago is not None
            else None
        )

        work_payload = WorkCreate(
            person_id=p_id,
            title=w_copy["title"],
            description=w_copy.get("description"),
            category=w_copy.get("service_category", "General"),
            service_category=w_copy.get("service_category", "General"),
            service_name=w_copy.get("service_name", w_copy["title"]),
            portal_name=w_copy.get("portal_name", ""),
            token_no=w_copy.get("token_no", ""),
            ack_no=w_copy.get("ack_no", ""),
            agreed_amount=rupees_to_paise(rupees),
            portal_cost=rupees_to_paise(w_copy.get("portal_cost_rupees", 0)),
            panchayat_share=rupees_to_paise(w_copy.get("panchayat_share_rupees", 0)),
            vce_commission=rupees_to_paise(w_copy.get("vce_commission_rupees", 0)),
            status=w_copy.get("status", "New"),
            priority=w_copy.get("priority", "Medium"),
            start_date=start_date,
            deadline=deadline,
            completed_date=completed_date,
        )
        created_work = work_service.create(work_payload)
        work_map[created_work["title"]] = (created_work["id"], p_id)
        print(f"  + Created application: {created_work['title']} (Token: {created_work['token_no']})")

    print("\nSeeding Payments & Citizen Receipts...")
    for pay_data in data.get("payments", []):
        pay_copy = dict(pay_data)
        p_name = pay_copy.pop("person_name")
        w_title = pay_copy.pop("work_title", None)
        p_id = people_map.get(p_name)
        w_id = work_map[w_title][0] if w_title in work_map else None
        rupees = pay_copy.pop("amount_rupees")
        days_ago = pay_copy.pop("days_ago", 0)
        pay_date = (today - timedelta(days=days_ago)).strftime("%Y-%m-%d")

        pay_payload = PaymentCreate(
            person_id=p_id,
            work_id=w_id,
            amount=rupees_to_paise(rupees),
            payment_method=pay_copy.get("payment_method", "Cash"),
            payment_status="received",
            transaction_reference=pay_copy.get("transaction_reference"),
            payment_date=pay_date,
            payment_time=current_time_str(),
            notes=pay_copy.get("notes"),
        )
        payment_service.create(pay_payload)
        print(f"  + Recorded payment: Rs.{rupees} from {p_name} ({pay_payload.payment_method})")

    print("\nSeeding Center Expenses (Paper, Toner, Internet)...")
    exp_cat_map = {cat["name"]: cat["id"] for cat in settings_service.list_expense_categories()}
    for exp_data in data.get("expenses", []):
        exp_copy = dict(exp_data)
        rupees = exp_copy.pop("amount_rupees")
        days_ago = exp_copy.pop("days_ago", 0)
        exp_date = (today - timedelta(days=days_ago)).strftime("%Y-%m-%d")
        cat_name = exp_copy.get("category")
        cat_id = exp_cat_map.get(cat_name)

        exp_payload = ExpenseCreate(
            title=exp_copy["title"],
            category_id=cat_id,
            amount=rupees_to_paise(rupees),
            payment_method=exp_copy.get("payment_method", "Cash"),
            expense_date=exp_date,
            expense_time=current_time_str(),
            vendor=exp_copy.get("vendor"),
            notes=exp_copy.get("notes"),
        )
        expense_service.create(exp_payload)
        print(f"  + Recorded expense: Rs.{rupees} - {exp_payload.title} (Cat: {cat_name})")

    print("\nSeeding State Dept Work Orders (Mandated Rs.20/unit)...")
    for d in data.get("dept_orders", []):
        rate = rupees_to_paise(d.get("unit_rate_rupees", 20.0))
        completed = d.get("completed_units", 0)
        order_date = (today - timedelta(days=d.get("order_days_ago", 30))).strftime("%Y-%m-%d")
        disb_days_ago = d.get("disbursement_days_ago")
        disb_date = (today - timedelta(days=disb_days_ago)).strftime("%Y-%m-%d") if disb_days_ago is not None else None
        sub_days_ago = d.get("submission_days_ago")
        sub_date = (today - timedelta(days=sub_days_ago)).strftime("%Y-%m-%d") if sub_days_ago is not None else None

        vce_service.create_dept_order(
            DeptWorkOrderCreate(
                dept_name=d["dept_name"],
                scheme_name=d["scheme_name"],
                order_ref=d.get("order_ref"),
                target_units=d.get("target_units", 0),
                completed_units=completed,
                unit_rate=rate,
                claim_status=d.get("claim_status", "In Progress"),
                order_date=order_date,
                submission_date=sub_date,
                disbursement_date=disb_date,
                notes=d.get("notes"),
            )
        )
        print(f"  + Created dept order: {d['scheme_name']} ({completed} units @ Rs.{rate/100:.2f})")

    if "panchayat_remittances" in data:
        print("\nSeeding Gram Panchayat Remittances...")
        for r in data["panchayat_remittances"]:
            amt = rupees_to_paise(r.get("amount_rupees", 0))
            rem_date = (today - timedelta(days=r.get("days_ago", 4))).strftime("%Y-%m-%d")
            vce_service.create_remittance(
                PanchayatRemittanceCreate(
                    amount=amt,
                    payment_method=r.get("payment_method", "Cash"),
                    remittance_date=rem_date,
                    talati_receipt_no=r.get("talati_receipt_no") or "RCPT-SEED",
                    period_from=r.get("period_from", ""),
                    period_to=r.get("period_to", ""),
                    notes=r.get("notes", ""),
                )
            )
            print(f"  + Recorded panchayat remittance: Rs.{r.get('amount_rupees', 0)} (Receipt: {r.get('talati_receipt_no')})")

    print("\nVCE Pali Database Seeding Completed Successfully!")
    if mongo_mode:
        close_mongo_client()


if __name__ == "__main__":
    seed()
