"""Service for VCE Pali e-Gram operations, wallets, dept claims, remittances, and Daily Rojmel."""
import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from backend.database.connection import get_db, get_mongo_db, is_mongodb, mongo_transaction
from backend.database.models import format_utc_iso
from backend.database.queries import log_activity, mongo_log_activity, next_seq_id
from backend.schemas.vce import (
    DeptWorkOrderCreate,
    DeptWorkOrderUpdate,
    PanchayatProfileUpdate,
    PanchayatRemittanceCreate,
    PortalWalletCreate,
    RojmelDayCloseCreate,
    RojmelDayCloseResponse,
    RojmelDayRow,
    RojmelSummary,
    WalletTopupRequest,
)
from backend.utils.dates import now_utc_iso, today_date_str


class VceService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _is_wallet_cash_tx(tx: Dict[str, Any]) -> bool:
        pm = (tx.get("paymentMethod") or "").lower()
        notes = (tx.get("notes") or "").lower()
        return pm == "cash" or "[cash]" in notes or "cash" in notes

    @staticmethod
    def _format_wallet_mongo(w: Dict[str, Any]) -> Dict[str, Any]:
        bal = int(w.get("currentBalance", 0))
        min_bal = int(w.get("minAlertBalance", 10000))
        return {
            "id": w["id"],
            "portal_name": w["portalName"],
            "current_balance": bal,
            "min_alert_balance": min_bal,
            "last_recharge_date": w.get("lastRechargeDate"),
            "updated_at": format_utc_iso(w.get("updatedAt")),
            "is_low_balance": bal <= min_bal,
        }

    @staticmethod
    def _format_dept_order_mongo(d: Dict[str, Any]) -> Dict[str, Any]:
        completed = int(d.get("completedUnits", 0))
        rate = int(d.get("unitRate", 2000))
        total_claim = completed * rate
        amt_rec = int(d.get("amountReceived", 0))
        tds = int(d.get("tdsDeducted", 0))
        disallowed = int(d.get("disallowedAmount", 0))
        return {
            "id": d["id"],
            "dept_name": d["deptName"],
            "scheme_name": d["schemeName"],
            "order_ref": d.get("orderRef"),
            "target_units": int(d.get("targetUnits", 0)),
            "completed_units": completed,
            "unit_rate": rate,
            "total_claim_amount": total_claim,
            "amount_received": amt_rec,
            "tds_deducted": tds,
            "disallowed_amount": disallowed,
            "claim_status": d.get("claimStatus", "In Progress"),
            "order_date": d.get("orderDate"),
            "submission_date": d.get("submissionDate"),
            "disbursement_date": d.get("disbursementDate"),
            "notes": d.get("notes"),
            "pending_claim_amount": max(0, total_claim - amt_rec - tds - disallowed),
            "created_at": format_utc_iso(d.get("createdAt")),
            "updated_at": format_utc_iso(d.get("updatedAt")),
        }

    @staticmethod
    def _format_day_close_mongo(d: Dict[str, Any]) -> Dict[str, Any]:
        denoms = d.get("denominations")
        denom_json = json.dumps(denoms) if isinstance(denoms, dict) else (d.get("denominationsJson") or "{}")
        return {
            "id": d["id"],
            "close_date": d["closeDate"],
            "system_closing_cash": int(d["systemClosingCash"]),
            "physical_cash_total": int(d["physicalCashTotal"]),
            "cash_variance": int(d.get("cashVariance", 0)),
            "denominations_json": denom_json,
            "is_locked": bool(d.get("isLocked", True)),
            "closed_by": d.get("closedBy", "VCE Operator"),
            "notes": d.get("notes"),
            "created_at": format_utc_iso(d.get("createdAt")),
        }

    # -----------------------------------------------------------------------
    # Gram Panchayat Center Profile
    # -----------------------------------------------------------------------
    def get_profile(self) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            doc = db.panchayat_profile.find_one({"_id": "default"})
            if not doc:
                doc = {
                    "_id": "default",
                    "id": 1,
                    "district": "",
                    "taluka": "",
                    "gramPanchayat": "",
                    "centerId": "",
                    "vceName": "",
                    "vcePhone": "",
                    "talatiName": "",
                    "updatedAt": now,
                }
                db.panchayat_profile.insert_one(doc)
            return {
                "id": doc.get("id", 1),
                "district": doc.get("district", ""),
                "taluka": doc.get("taluka", ""),
                "gram_panchayat": doc.get("gramPanchayat", ""),
                "center_id": doc.get("centerId", ""),
                "vce_name": doc.get("vceName", ""),
                "vce_phone": doc.get("vcePhone", ""),
                "talati_name": doc.get("talatiName", ""),
                "updated_at": format_utc_iso(doc.get("updatedAt")),
            }

        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM panchayat_profile WHERE id = 1").fetchone()
            if not row:
                now = now_utc_iso()
                conn.execute(
                    """INSERT INTO panchayat_profile 
                       (id, district, taluka, gram_panchayat, center_id, vce_name, vce_phone, talati_name, updated_at)
                       VALUES (1, '', '', '', '', '', '', '', ?)""",
                    (now,),
                )
                row = conn.execute("SELECT * FROM panchayat_profile WHERE id = 1").fetchone()
            return dict(row)

    def update_profile(self, payload: PanchayatProfileUpdate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            doc = db.panchayat_profile.find_one({"_id": "default"})
            if not doc:
                raise HTTPException(status_code=404, detail="Panchayat profile not found")
            field_map = {
                "district": "district",
                "taluka": "taluka",
                "gram_panchayat": "gramPanchayat",
                "center_id": "centerId",
                "vce_name": "vceName",
                "vce_phone": "vcePhone",
                "talati_name": "talatiName",
            }
            data = payload.model_dump(exclude_unset=True)
            set_fields = {field_map[k]: v for k, v in data.items() if k in field_map}
            if set_fields:
                set_fields["updatedAt"] = datetime.now(timezone.utc)
                with mongo_transaction() as session:
                    db.panchayat_profile.update_one({"_id": "default"}, {"$set": set_fields}, session=session)
                    mongo_log_activity(
                        db, "panchayat_profile", 1, "updated", "Updated Gram Panchayat center profile", session=session
                    )
            return self.get_profile()

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM panchayat_profile WHERE id = 1").fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Panchayat profile not found")
            updates = []
            params = []
            for field, value in payload.model_dump(exclude_unset=True).items():
                updates.append(f"{field} = ?")
                params.append(value)
            if updates:
                updates.append("updated_at = ?")
                params.extend([now, 1])
                conn.execute(f"UPDATE panchayat_profile SET {', '.join(updates)} WHERE id = ?", params)
                log_activity(conn, "panchayat_profile", 1, "updated", "Updated Gram Panchayat center profile")
            updated_row = conn.execute("SELECT * FROM panchayat_profile WHERE id = 1").fetchone()
            return dict(updated_row)

    # -----------------------------------------------------------------------
    # Portal Wallets
    # -----------------------------------------------------------------------
    def get_wallets(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            docs = get_mongo_db().portal_wallets.find({}).sort("id", 1)
            return [self._format_wallet_mongo(w) for w in docs]

        with get_db(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM portal_wallets ORDER BY id ASC").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["is_low_balance"] = d["current_balance"] <= d["min_alert_balance"]
                result.append(d)
            return result

    def create_wallet(self, payload: PortalWalletCreate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            if db.portal_wallets.find_one({"portalNameLower": payload.portal_name.lower()}):
                raise HTTPException(status_code=400, detail="Wallet with this name already exists")
            now = datetime.now(timezone.utc)
            wallet_id = next_seq_id(db, "portal_wallets")
            try:
                with mongo_transaction() as session:
                    doc = {
                        "id": wallet_id,
                        "portalName": payload.portal_name,
                        "portalNameLower": payload.portal_name.lower(),
                        "currentBalance": payload.current_balance,
                        "minAlertBalance": payload.min_alert_balance,
                        "lastRechargeDate": None,
                        "updatedAt": now,
                    }
                    db.portal_wallets.insert_one(doc, session=session)
                    mongo_log_activity(
                        db, "portal_wallet", wallet_id, "created", f"Created portal wallet '{payload.portal_name}'", session=session
                    )
                return self._format_wallet_mongo(doc)
            except DuplicateKeyError:
                raise HTTPException(status_code=400, detail="Wallet with this name already exists")

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            try:
                cur = conn.execute(
                    """INSERT INTO portal_wallets (portal_name, current_balance, min_alert_balance, updated_at)
                       VALUES (?, ?, ?, ?)""",
                    (payload.portal_name, payload.current_balance, payload.min_alert_balance, now),
                )
                wallet_id = cur.lastrowid
                log_activity(conn, "portal_wallet", wallet_id, "created", f"Created portal wallet '{payload.portal_name}'")
                row = conn.execute("SELECT * FROM portal_wallets WHERE id = ?", (wallet_id,)).fetchone()
                d = dict(row)
                d["is_low_balance"] = d["current_balance"] <= d["min_alert_balance"]
                return d
            except Exception as e:
                err_msg = str(e).lower()
                if "unique" in err_msg or "duplicate" in err_msg or "integrity" in err_msg or "already exists" in err_msg:
                    raise HTTPException(status_code=400, detail="Wallet with this name already exists")
                raise e

    def topup_wallet(self, wallet_id: int, payload: WalletTopupRequest) -> Dict[str, Any]:
        today = today_date_str()
        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            tx_notes = f"[{payload.payment_method}] {payload.notes or ''}".strip()
            with mongo_transaction() as session:
                updated_wallet = db.portal_wallets.find_one_and_update(
                    {"id": wallet_id},
                    {
                        "$inc": {"currentBalance": payload.amount},
                        "$set": {"lastRechargeDate": today, "updatedAt": now},
                    },
                    return_document=ReturnDocument.AFTER,
                    session=session,
                )
                if not updated_wallet:
                    raise HTTPException(status_code=404, detail="Portal wallet not found")
                new_balance = int(updated_wallet["currentBalance"])
                tx_id = next_seq_id(db, "wallet_transactions", session=session)
                db.wallet_transactions.insert_one(
                    {
                        "id": tx_id,
                        "walletId": wallet_id,
                        "portalName": updated_wallet["portalName"],
                        "transactionType": "topup",
                        "paymentMethod": payload.payment_method,
                        "amount": payload.amount,
                        "balanceAfter": new_balance,
                        "referenceNo": payload.reference_no,
                        "workId": None,
                        "transactionDate": today,
                        "notes": tx_notes,
                        "createdAt": now,
                    },
                    session=session,
                )
                mongo_log_activity(
                    db,
                    "portal_wallet",
                    wallet_id,
                    "topup",
                    f"Top-up of ₹{payload.amount/100:.2f} for {updated_wallet['portalName']}",
                    session=session,
                )
            return self._format_wallet_mongo(updated_wallet)

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            wallet = conn.execute("SELECT * FROM portal_wallets WHERE id = ?", (wallet_id,)).fetchone()
            if not wallet:
                raise HTTPException(status_code=404, detail="Portal wallet not found")

            new_balance = wallet["current_balance"] + payload.amount
            conn.execute(
                """UPDATE portal_wallets 
                   SET current_balance = ?, last_recharge_date = ?, updated_at = ?
                   WHERE id = ?""",
                (new_balance, today, now, wallet_id),
            )
            tx_notes = f"[{payload.payment_method}] {payload.notes or ''}".strip()
            conn.execute(
                """INSERT INTO wallet_transactions 
                   (wallet_id, transaction_type, amount, balance_after, reference_no, transaction_date, notes, created_at)
                   VALUES (?, 'topup', ?, ?, ?, ?, ?, ?)""",
                (wallet_id, payload.amount, new_balance, payload.reference_no, today, tx_notes, now),
            )
            log_activity(conn, "portal_wallet", wallet_id, "topup", f"Top-up of ₹{payload.amount/100:.2f} for {wallet['portal_name']}")
            updated = conn.execute("SELECT * FROM portal_wallets WHERE id = ?", (wallet_id,)).fetchone()
            d = dict(updated)
            d["is_low_balance"] = d["current_balance"] <= d["min_alert_balance"]
            return d

    def get_wallet_transactions(self, wallet_id: int, limit: int = 50) -> List[Dict[str, Any]]:
        if self._use_mongo():
            docs = get_mongo_db().wallet_transactions.find({"walletId": wallet_id}).sort("id", -1).limit(limit)
            return [
                {
                    "id": t["id"],
                    "wallet_id": t["walletId"],
                    "transaction_type": t["transactionType"],
                    "amount": int(t["amount"]),
                    "balance_after": int(t.get("balanceAfter", 0)),
                    "reference_no": t.get("referenceNo"),
                    "transaction_date": t["transactionDate"],
                    "notes": t.get("notes"),
                    "created_at": format_utc_iso(t.get("createdAt")),
                }
                for t in docs
            ]

        with get_db(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM wallet_transactions WHERE wallet_id = ? ORDER BY id DESC LIMIT ?",
                (wallet_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # -----------------------------------------------------------------------
    # Department Work Orders
    # -----------------------------------------------------------------------
    def get_dept_orders(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            docs = get_mongo_db().dept_work_orders.find({}).sort("id", -1)
            return [self._format_dept_order_mongo(d) for d in docs]

        with get_db(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM dept_work_orders ORDER BY id DESC").fetchall()
            result = []
            for r in rows:
                d = dict(r)
                d["total_claim_amount"] = d["completed_units"] * d["unit_rate"]
                tds = d.get("tds_deducted") or 0
                disallowed = d.get("disallowed_amount") or 0
                d["pending_claim_amount"] = max(0, d["total_claim_amount"] - d["amount_received"] - tds - disallowed)
                result.append(d)
            return result

    def create_dept_order(self, payload: DeptWorkOrderCreate) -> Dict[str, Any]:
        total_claim = payload.completed_units * payload.unit_rate
        tds = getattr(payload, "tds_deducted", 0) or 0
        disallowed = getattr(payload, "disallowed_amount", 0) or 0
        order_date = payload.order_date or today_date_str()

        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            order_id = next_seq_id(db, "dept_work_orders")
            doc = {
                "id": order_id,
                "deptName": payload.dept_name,
                "schemeName": payload.scheme_name,
                "orderRef": payload.order_ref,
                "targetUnits": payload.target_units,
                "completedUnits": payload.completed_units,
                "unitRate": payload.unit_rate,
                "totalClaimAmount": total_claim,
                "amountReceived": 0,
                "tdsDeducted": tds,
                "disallowedAmount": disallowed,
                "claimStatus": payload.claim_status,
                "orderDate": order_date,
                "submissionDate": payload.submission_date,
                "disbursementDate": payload.disbursement_date,
                "notes": payload.notes,
                "createdAt": now,
                "updatedAt": now,
            }
            with mongo_transaction() as session:
                db.dept_work_orders.insert_one(doc, session=session)
                mongo_log_activity(
                    db,
                    "dept_work_order",
                    order_id,
                    "created",
                    f"Created dept order '{payload.scheme_name}' ({payload.completed_units} units @ ₹{payload.unit_rate/100:.2f})",
                    session=session,
                )
            return self._format_dept_order_mongo(doc)

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                """INSERT INTO dept_work_orders 
                   (dept_name, scheme_name, order_ref, target_units, completed_units, unit_rate, total_claim_amount, amount_received, tds_deducted, disallowed_amount, claim_status, order_date, submission_date, disbursement_date, notes, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    payload.dept_name,
                    payload.scheme_name,
                    payload.order_ref,
                    payload.target_units,
                    payload.completed_units,
                    payload.unit_rate,
                    total_claim,
                    tds,
                    disallowed,
                    payload.claim_status,
                    order_date,
                    payload.submission_date,
                    payload.disbursement_date,
                    payload.notes,
                    now,
                    now,
                ),
            )
            order_id = cur.lastrowid
            log_activity(
                conn,
                "dept_work_order",
                order_id,
                "created",
                f"Created dept order '{payload.scheme_name}' ({payload.completed_units} units @ ₹{payload.unit_rate/100:.2f})",
            )
            row = conn.execute("SELECT * FROM dept_work_orders WHERE id = ?", (order_id,)).fetchone()
            d = dict(row)
            d["total_claim_amount"] = d["completed_units"] * d["unit_rate"]
            d["pending_claim_amount"] = max(0, d["total_claim_amount"] - d["amount_received"] - tds - disallowed)
            return d

    def update_dept_order(self, order_id: int, payload: DeptWorkOrderUpdate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            existing = db.dept_work_orders.find_one({"id": order_id})
            if not existing:
                raise HTTPException(status_code=404, detail="Department work order not found")
            field_map = {
                "dept_name": "deptName",
                "scheme_name": "schemeName",
                "order_ref": "orderRef",
                "target_units": "targetUnits",
                "completed_units": "completedUnits",
                "unit_rate": "unitRate",
                "tds_deducted": "tdsDeducted",
                "disallowed_amount": "disallowedAmount",
                "claim_status": "claimStatus",
                "amount_received": "amountReceived",
                "order_date": "orderDate",
                "submission_date": "submissionDate",
                "disbursement_date": "disbursementDate",
                "notes": "notes",
            }
            data = payload.model_dump(exclude_unset=True)
            set_fields = {field_map[k]: v for k, v in data.items() if k in field_map}
            if set_fields:
                new_units = data.get("completed_units", existing["completedUnits"])
                new_rate = data.get("unit_rate", existing["unitRate"])
                set_fields["totalClaimAmount"] = new_units * new_rate
                set_fields["updatedAt"] = datetime.now(timezone.utc)
                with mongo_transaction() as session:
                    db.dept_work_orders.update_one({"id": order_id}, {"$set": set_fields}, session=session)
                    mongo_log_activity(
                        db, "dept_work_order", order_id, "updated", f"Updated dept order #{order_id}", session=session
                    )
            return self._format_dept_order_mongo(db.dept_work_orders.find_one({"id": order_id}))

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            existing = conn.execute("SELECT * FROM dept_work_orders WHERE id = ?", (order_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Department work order not found")
            data = payload.model_dump(exclude_unset=True)
            updates = []
            params = []
            for k, v in data.items():
                updates.append(f"{k} = ?")
                params.append(v)
            if updates:
                new_units = data.get("completed_units", existing["completed_units"])
                new_rate = data.get("unit_rate", existing["unit_rate"])
                updates.append("total_claim_amount = ?")
                params.append(new_units * new_rate)
                updates.append("updated_at = ?")
                params.extend([now, order_id])
                conn.execute(f"UPDATE dept_work_orders SET {', '.join(updates)} WHERE id = ?", params)
                log_activity(conn, "dept_work_order", order_id, "updated", f"Updated dept order #{order_id}")

            row = conn.execute("SELECT * FROM dept_work_orders WHERE id = ?", (order_id,)).fetchone()
            d = dict(row)
            d["total_claim_amount"] = d["completed_units"] * d["unit_rate"]
            tds = d.get("tds_deducted") or 0
            disallowed = d.get("disallowed_amount") or 0
            d["pending_claim_amount"] = max(0, d["total_claim_amount"] - d["amount_received"] - tds - disallowed)
            return d

    def delete_dept_order(self, order_id: int) -> None:
        if self._use_mongo():
            db = get_mongo_db()
            if not db.dept_work_orders.find_one({"id": order_id}, {"id": 1}):
                raise HTTPException(status_code=404, detail="Department work order not found")
            with mongo_transaction() as session:
                db.dept_work_orders.delete_one({"id": order_id}, session=session)
                mongo_log_activity(
                    db, "dept_work_order", order_id, "deleted", f"Deleted dept order #{order_id}", session=session
                )
            return

        with get_db(self.db_path) as conn:
            existing = conn.execute("SELECT * FROM dept_work_orders WHERE id = ?", (order_id,)).fetchone()
            if not existing:
                raise HTTPException(status_code=404, detail="Department work order not found")
            conn.execute("DELETE FROM dept_work_orders WHERE id = ?", (order_id,))
            log_activity(conn, "dept_work_order", order_id, "deleted", f"Deleted dept order #{order_id}")

    # -----------------------------------------------------------------------
    # Gram Panchayat Remittances
    # -----------------------------------------------------------------------
    def get_remittances(self, limit: int = 50) -> List[Dict[str, Any]]:
        if self._use_mongo():
            docs = get_mongo_db().panchayat_remittances.find({}).sort([("remittanceDate", -1), ("id", -1)]).limit(limit)
            return [
                {
                    "id": r["id"],
                    "amount": int(r["amount"]),
                    "payment_method": r.get("paymentMethod", "Cash"),
                    "remittance_date": r["remittanceDate"],
                    "talati_receipt_no": r["talatiReceiptNo"],
                    "period_from": r.get("periodFrom"),
                    "period_to": r.get("periodTo"),
                    "notes": r.get("notes"),
                    "created_at": format_utc_iso(r.get("createdAt")),
                }
                for r in docs
            ]

        with get_db(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM panchayat_remittances ORDER BY remittance_date DESC, id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def create_remittance(self, payload: PanchayatRemittanceCreate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            remit_id = next_seq_id(db, "panchayat_remittances")
            doc = {
                "id": remit_id,
                "amount": payload.amount,
                "paymentMethod": payload.payment_method,
                "paymentMethodLower": payload.payment_method.lower(),
                "remittanceDate": payload.remittance_date,
                "talatiReceiptNo": payload.talati_receipt_no,
                "periodFrom": payload.period_from,
                "periodTo": payload.period_to,
                "notes": payload.notes,
                "createdAt": now,
            }
            with mongo_transaction() as session:
                db.panchayat_remittances.insert_one(doc, session=session)
                mongo_log_activity(
                    db,
                    "panchayat_remittance",
                    remit_id,
                    "created",
                    f"Remitted ₹{payload.amount/100:.2f} to Gram Panchayat (Receipt: {payload.talati_receipt_no})",
                    session=session,
                )
            return {
                "id": remit_id,
                "amount": payload.amount,
                "payment_method": payload.payment_method,
                "remittance_date": payload.remittance_date,
                "talati_receipt_no": payload.talati_receipt_no,
                "period_from": payload.period_from,
                "period_to": payload.period_to,
                "notes": payload.notes,
                "created_at": format_utc_iso(now),
            }

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                """INSERT INTO panchayat_remittances 
                   (amount, payment_method, remittance_date, talati_receipt_no, period_from, period_to, notes, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    payload.amount,
                    payload.payment_method,
                    payload.remittance_date,
                    payload.talati_receipt_no,
                    payload.period_from,
                    payload.period_to,
                    payload.notes,
                    now,
                ),
            )
            remit_id = cur.lastrowid
            log_activity(
                conn,
                "panchayat_remittance",
                remit_id,
                "created",
                f"Remitted ₹{payload.amount/100:.2f} to Gram Panchayat (Receipt: {payload.talati_receipt_no})",
            )
            row = conn.execute("SELECT * FROM panchayat_remittances WHERE id = ?", (remit_id,)).fetchone()
            return dict(row)

    # -----------------------------------------------------------------------
    # Rojmel Day Closing & Daily Rojmel
    # -----------------------------------------------------------------------
    def get_rojmel_day_close(self, date_str: str) -> Optional[Dict[str, Any]]:
        if self._use_mongo():
            doc = get_mongo_db().rojmel_day_closes.find_one({"closeDate": date_str})
            return self._format_day_close_mongo(doc) if doc else None

        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM rojmel_day_closes WHERE close_date = ?", (date_str,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["is_locked"] = bool(d["is_locked"])
            return d

    def close_rojmel_day(self, payload: RojmelDayCloseCreate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            summary = self._compute_daily_rojmel_mongo(db, payload.close_date)
            system_cash = summary.closing_cash
            variance = payload.physical_cash_total - system_cash
            now = datetime.now(timezone.utc)
            try:
                denoms = json.loads(payload.denominations_json or "{}")
                if not isinstance(denoms, dict):
                    denoms = {}
            except (ValueError, TypeError):
                denoms = {}

            existing = db.rojmel_day_closes.find_one({"closeDate": payload.close_date})
            close_id = existing["id"] if existing else next_seq_id(db, "rojmel_day_closes")
            with mongo_transaction() as session:
                db.rojmel_day_closes.update_one(
                    {"closeDate": payload.close_date},
                    {
                        "$set": {
                            "id": close_id,
                            "closeDate": payload.close_date,
                            "systemClosingCash": system_cash,
                            "physicalCashTotal": payload.physical_cash_total,
                            "cashVariance": variance,
                            "denominations": denoms,
                            "isLocked": True,
                            "closedBy": payload.closed_by,
                            "notes": payload.notes,
                            "createdAt": now,
                        }
                    },
                    upsert=True,
                    session=session,
                )
                mongo_log_activity(
                    db,
                    "rojmel",
                    close_id,
                    "day_close",
                    f"Closed Rojmel for {payload.close_date}: System ₹{system_cash/100:.2f}, Physical ₹{payload.physical_cash_total/100:.2f} (Variance: ₹{variance/100:.2f})",
                    session=session,
                )
            return self.get_rojmel_day_close(payload.close_date)

        now = now_utc_iso()
        summary = self.get_daily_rojmel(payload.close_date)
        system_cash = summary.closing_cash
        variance = payload.physical_cash_total - system_cash
        with get_db(self.db_path) as conn:
            conn.execute(
                """INSERT INTO rojmel_day_closes 
                   (close_date, system_closing_cash, physical_cash_total, cash_variance, denominations_json, is_locked, closed_by, notes, created_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?)
                   ON CONFLICT(close_date) DO UPDATE SET
                   system_closing_cash = excluded.system_closing_cash,
                   physical_cash_total = excluded.physical_cash_total,
                   cash_variance = excluded.cash_variance,
                   denominations_json = excluded.denominations_json,
                   closed_by = excluded.closed_by,
                   notes = excluded.notes,
                   created_at = excluded.created_at""",
                (
                    payload.close_date,
                    system_cash,
                    payload.physical_cash_total,
                    variance,
                    payload.denominations_json,
                    payload.closed_by,
                    payload.notes,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM rojmel_day_closes WHERE close_date = ?", (payload.close_date,)).fetchone()
            log_activity(
                conn,
                "rojmel",
                row["id"],
                "day_close",
                f"Closed Rojmel for {payload.close_date}: System ₹{system_cash/100:.2f}, Physical ₹{payload.physical_cash_total/100:.2f} (Variance: ₹{variance/100:.2f})",
            )
            d = dict(row)
            d["is_locked"] = bool(d["is_locked"])
            return d

    def _compute_daily_rojmel_mongo(self, db: Any, date_str: str) -> RojmelSummary:
        # 1. Payments up to date_str
        all_pays = list(db.payments.find({"paymentDate": {"$lte": date_str}}))
        prior_cash_in = 0
        prior_online_in = 0
        today_cash_in = 0
        today_upi_in = 0
        direct_udhar = 0
        today_udhar_recovered = 0
        today_direct_fees = 0
        work_ids_paid_non_udhar_today = set()
        today_pay_rows = []

        for p in all_pays:
            pdate = p["paymentDate"]
            pm = p.get("paymentMethodLower", "")
            status = p.get("paymentStatus", "received")
            amt = int(p["amount"])
            wid = p.get("workId")

            if pdate < date_str and status == "received":
                if pm == "cash":
                    prior_cash_in += amt
                elif pm != "udhar":
                    prior_online_in += amt
            elif pdate == date_str:
                if status == "received":
                    today_pay_rows.append(p)
                    if pm == "cash":
                        today_cash_in += amt
                    elif pm in ("online", "upi", "bank transfer"):
                        today_upi_in += amt
                    if pm != "udhar":
                        if wid is None:
                            today_direct_fees += amt
                        is_udhar_note = "udhar" in (p.get("notes") or "").lower()
                        prior_work = wid is not None and (p.get("workStartDate") or "") < date_str
                        if is_udhar_note or prior_work:
                            today_udhar_recovered += amt
                if wid is not None and pm != "udhar":
                    work_ids_paid_non_udhar_today.add(wid)
                if wid is None and pm == "udhar":
                    direct_udhar += amt

        # 2. Dept work orders
        dept_docs = list(db.dept_work_orders.find({"disbursementDate": {"$lte": date_str}}))
        prior_dept_in = sum(int(d.get("amountReceived", 0)) for d in dept_docs if (d.get("disbursementDate") or "") < date_str)
        today_dept_docs = [d for d in dept_docs if d.get("disbursementDate") == date_str]
        today_dept_in = sum(int(d.get("amountReceived", 0)) for d in today_dept_docs)

        # 3. Expenses
        exp_docs = list(db.expenses.find({"isArchived": False, "expenseDate": {"$lte": date_str}}))
        prior_exp_cash = sum(int(e["amount"]) for e in exp_docs if e["expenseDate"] < date_str and e.get("paymentMethodLower") == "cash")
        prior_exp_online = sum(int(e["amount"]) for e in exp_docs if e["expenseDate"] < date_str and e.get("paymentMethodLower") != "cash")
        today_exp_docs = sorted([e for e in exp_docs if e["expenseDate"] == date_str], key=lambda x: x.get("expenseTime") or "")
        today_exp_cash = sum(int(e["amount"]) for e in today_exp_docs if e.get("paymentMethodLower") == "cash")
        today_exp_online = sum(int(e["amount"]) for e in today_exp_docs if e.get("paymentMethodLower") != "cash")

        # 4. Wallet topups
        wtx_docs = list(db.wallet_transactions.find({"transactionType": "topup", "transactionDate": {"$lte": date_str}}))
        prior_wallet_cash = sum(int(t["amount"]) for t in wtx_docs if t["transactionDate"] < date_str and self._is_wallet_cash_tx(t))
        prior_wallet_online = sum(int(t["amount"]) for t in wtx_docs if t["transactionDate"] < date_str and not self._is_wallet_cash_tx(t))
        today_wallet_docs = [t for t in wtx_docs if t["transactionDate"] == date_str]
        today_wallet_cash = sum(int(t["amount"]) for t in today_wallet_docs if self._is_wallet_cash_tx(t))
        today_wallet_online = sum(int(t["amount"]) for t in today_wallet_docs if not self._is_wallet_cash_tx(t))

        # 5. Panchayat remittances
        remit_docs = list(db.panchayat_remittances.find({"remittanceDate": {"$lte": date_str}}))
        prior_remit_cash = sum(int(r["amount"]) for r in remit_docs if r["remittanceDate"] < date_str and r.get("paymentMethodLower") == "cash")
        prior_remit_online = sum(int(r["amount"]) for r in remit_docs if r["remittanceDate"] < date_str and r.get("paymentMethodLower") != "cash")
        today_remit_docs = [r for r in remit_docs if r["remittanceDate"] == date_str]
        today_remit_cash = sum(int(r["amount"]) for r in today_remit_docs if r.get("paymentMethodLower") == "cash")
        today_remit_online = sum(int(r["amount"]) for r in today_remit_docs if r.get("paymentMethodLower") != "cash")

        opening_cash = prior_cash_in - (prior_exp_cash + prior_wallet_cash + prior_remit_cash)
        opening_bank = (prior_online_in + prior_dept_in) - (prior_exp_online + prior_wallet_online + prior_remit_online)

        today_wallet_topups = today_wallet_cash + today_wallet_online
        today_panchayat_remitted = today_remit_cash + today_remit_online

        # 6. Work Udhar & Net Commission
        work_udhar = sum(
            int(w.get("agreedAmount", 0))
            for w in db.work.find({"startDate": date_str, "isArchived": False})
            if w["id"] not in work_ids_paid_non_udhar_today
        )
        today_udhar_given = work_udhar + direct_udhar

        comm_today = sum(
            int(w.get("vceCommission", 0))
            for w in db.work.find(
                {
                    "isArchived": False,
                    "status": {"$in": ["Completed", "Completed / Delivered"]},
                    "$or": [{"startDate": date_str}, {"completedDate": date_str}],
                }
            )
        )
        net_commission_earned = comm_today + today_direct_fees + today_dept_in

        total_aavak = today_cash_in + today_upi_in + today_dept_in
        total_javak = today_exp_cash + today_exp_online + today_wallet_topups + today_panchayat_remitted
        closing_cash = opening_cash + today_cash_in - (today_exp_cash + today_wallet_cash + today_remit_cash)
        closing_bank = opening_bank + today_upi_in + today_dept_in - (today_exp_online + today_wallet_online + today_remit_online)
        today_cash_surplus = today_cash_in - (today_exp_cash + today_wallet_cash + today_remit_cash)

        # 7. Entries
        entries: List[RojmelDayRow] = []
        today_pay_rows.sort(key=lambda r: r.get("paymentTime") or "")
        for r in today_pay_rows:
            is_udhar_item = (r.get("paymentMethodLower") or "") == "udhar"
            entries.append(
                RojmelDayRow(
                    type="aavak",
                    category="Citizen Credit (બાકી ખાતું)" if is_udhar_item else "Citizen Collection",
                    title=f"{r.get('personName') or 'Citizen'} — {r.get('workTitle') or 'Service Fee'}",
                    method=r["paymentMethod"],
                    payment_method=r["paymentMethod"],
                    payment_mode=r["paymentMethod"],
                    amount=int(r["amount"]),
                    time=r.get("paymentTime") or "10:00",
                    created_at=f"{date_str}T{r.get('paymentTime') or '10:00:00'}",
                    reference=r.get("transactionReference"),
                )
            )
        for d in today_dept_docs:
            entries.append(
                RojmelDayRow(
                    type="aavak",
                    category="State Dept Disbursal",
                    title=f"{d['deptName']} — {d['schemeName']}",
                    method="Bank Transfer",
                    payment_method="Bank Transfer",
                    payment_mode="Bank Transfer",
                    amount=int(d.get("amountReceived", 0)),
                    time="11:30",
                    created_at=f"{date_str}T11:30:00",
                    reference=d.get("orderRef"),
                )
            )
        for r in today_exp_docs:
            entries.append(
                RojmelDayRow(
                    type="javak",
                    category=r.get("categoryName") or "Center Expense",
                    title=r["title"],
                    method=r["paymentMethod"],
                    payment_method=r["paymentMethod"],
                    payment_mode=r["paymentMethod"],
                    amount=int(r["amount"]),
                    time=r.get("expenseTime") or "12:00",
                    created_at=f"{date_str}T{r.get('expenseTime') or '12:00:00'}",
                    reference=None,
                )
            )
        for w in today_wallet_docs:
            method = "Cash" if self._is_wallet_cash_tx(w) else "UPI / Bank"
            entries.append(
                RojmelDayRow(
                    type="javak",
                    category="Portal Float Recharge",
                    title=f"Recharge: {w.get('portalName') or 'Portal'}",
                    method=method,
                    payment_method=method,
                    payment_mode=method,
                    amount=int(w["amount"]),
                    time="14:00",
                    created_at=f"{date_str}T14:00:00",
                    reference=w.get("referenceNo"),
                )
            )
        for rm in today_remit_docs:
            entries.append(
                RojmelDayRow(
                    type="javak",
                    category="Panchayat Royalty Remittance",
                    title=f"Remitted to Gram Panchayat (Talati Rcpt: {rm['talatiReceiptNo']})",
                    method=rm["paymentMethod"],
                    payment_method=rm["paymentMethod"],
                    payment_mode=rm["paymentMethod"],
                    amount=int(rm["amount"]),
                    time="16:00",
                    created_at=f"{date_str}T16:00:00",
                    reference=rm["talatiReceiptNo"],
                )
            )

        day_close_doc = db.rojmel_day_closes.find_one({"closeDate": date_str})
        day_close_info = RojmelDayCloseResponse(**self._format_day_close_mongo(day_close_doc)) if day_close_doc else None
        aavak_entries = [e for e in entries if e.type == "aavak"]
        javak_entries = [e for e in entries if e.type == "javak"]

        return RojmelSummary(
            date=date_str,
            target_date=date_str,
            opening_cash=opening_cash,
            opening_bank=opening_bank,
            opening_drawer_cash=opening_cash,
            opening_bank_balance=opening_bank,
            today_citizen_cash=today_cash_in,
            today_citizen_upi=today_upi_in,
            aavak_cash=today_cash_in,
            aavak_upi=today_upi_in,
            today_dept_received=today_dept_in,
            total_aavak=total_aavak,
            today_expenses_cash=today_exp_cash,
            today_expenses_online=today_exp_online,
            javak_cash=today_exp_cash,
            javak_upi=today_exp_online,
            today_wallet_topups=today_wallet_topups,
            today_wallet_recharges_cash=today_wallet_cash,
            today_wallet_recharges_online=today_wallet_online,
            today_panchayat_remitted=today_panchayat_remitted,
            total_javak=total_javak,
            closing_cash=closing_cash,
            closing_bank=closing_bank,
            closing_drawer_cash=closing_cash,
            closing_bank_balance=closing_bank,
            is_cash_deficit=closing_cash < 0,
            today_net_earnings=today_cash_surplus,
            net_commission_earned=net_commission_earned,
            today_udhar_given=today_udhar_given,
            today_udhar_recovered=today_udhar_recovered,
            day_close_info=day_close_info,
            is_day_closed=bool(day_close_info and day_close_info.is_locked),
            entries=entries,
            aavak_entries=aavak_entries,
            javak_entries=javak_entries,
            inflows=aavak_entries,
            outflows=javak_entries,
        )

    def get_daily_rojmel(self, target_date: Optional[str] = None) -> RojmelSummary:
        date_str = target_date or today_date_str()
        if self._use_mongo():
            return self._compute_daily_rojmel_mongo(get_mongo_db(), date_str)

        with get_db(self.db_path) as conn:
            prior_pay_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS cash_in,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) NOT IN ('cash', 'udhar') THEN amount ELSE 0 END), 0) AS online_in
                   FROM payments 
                   WHERE payment_date < ? AND payment_status = 'received'""",
                (date_str,),
            ).fetchone()
            prior_cash_in = prior_pay_row["cash_in"] if prior_pay_row else 0
            prior_online_in = prior_pay_row["online_in"] if prior_pay_row else 0

            prior_dept_in = conn.execute(
                "SELECT COALESCE(SUM(amount_received), 0) AS total FROM dept_work_orders WHERE disbursement_date < ?",
                (date_str,),
            ).fetchone()["total"]

            prior_exp_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS cash_out,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) != 'cash' THEN amount ELSE 0 END), 0) AS online_out
                   FROM expenses 
                   WHERE expense_date < ? AND is_archived = 0""",
                (date_str,),
            ).fetchone()
            prior_cash_out = prior_exp_row["cash_out"] if prior_exp_row else 0
            prior_online_out = prior_exp_row["online_out"] if prior_exp_row else 0

            prior_wallet_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN (LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%') THEN amount ELSE 0 END), 0) AS w_cash,
                    COALESCE(SUM(CASE WHEN NOT (LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%') THEN amount ELSE 0 END), 0) AS w_online
                   FROM wallet_transactions 
                   WHERE transaction_date < ? AND transaction_type = 'topup'""",
                (date_str,),
            ).fetchone()
            prior_wallet_cash = prior_wallet_row["w_cash"] if prior_wallet_row else 0
            prior_wallet_online = prior_wallet_row["w_online"] if prior_wallet_row else 0

            prior_remit_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS r_cash,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) != 'cash' THEN amount ELSE 0 END), 0) AS r_online
                   FROM panchayat_remittances 
                   WHERE remittance_date < ?""",
                (date_str,),
            ).fetchone()
            prior_remit_cash = prior_remit_row["r_cash"] if prior_remit_row else 0
            prior_remit_online = prior_remit_row["r_online"] if prior_remit_row else 0

            opening_cash = prior_cash_in - (prior_cash_out + prior_wallet_cash + prior_remit_cash)
            opening_bank = (prior_online_in + prior_dept_in) - (prior_online_out + prior_wallet_online + prior_remit_online)

            today_pay_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS cash_in,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) IN ('online', 'upi', 'bank transfer') THEN amount ELSE 0 END), 0) AS upi_in
                   FROM payments 
                   WHERE payment_date = ? AND payment_status = 'received'""",
                (date_str,),
            ).fetchone()
            today_cash_in = today_pay_row["cash_in"] if today_pay_row else 0
            today_upi_in = today_pay_row["upi_in"] if today_pay_row else 0

            today_dept_in = conn.execute(
                "SELECT COALESCE(SUM(amount_received), 0) AS total FROM dept_work_orders WHERE disbursement_date = ?",
                (date_str,),
            ).fetchone()["total"]

            today_exp_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS cash_out,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) != 'cash' THEN amount ELSE 0 END), 0) AS online_out
                   FROM expenses 
                   WHERE expense_date = ? AND is_archived = 0""",
                (date_str,),
            ).fetchone()
            today_exp_cash = today_exp_row["cash_out"] if today_exp_row else 0
            today_exp_online = today_exp_row["online_out"] if today_exp_row else 0

            today_wallet_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN (LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%') THEN amount ELSE 0 END), 0) AS w_cash,
                    COALESCE(SUM(CASE WHEN NOT (LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%') THEN amount ELSE 0 END), 0) AS w_online
                   FROM wallet_transactions 
                   WHERE transaction_date = ? AND transaction_type = 'topup'""",
                (date_str,),
            ).fetchone()
            today_wallet_recharges_cash = today_wallet_row["w_cash"] if today_wallet_row else 0
            today_wallet_recharges_online = today_wallet_row["w_online"] if today_wallet_row else 0

            today_remit_row = conn.execute(
                """SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS r_cash,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) != 'cash' THEN amount ELSE 0 END), 0) AS r_online
                   FROM panchayat_remittances 
                   WHERE remittance_date = ?""",
                (date_str,),
            ).fetchone()
            today_remit_cash = today_remit_row["r_cash"] if today_remit_row else 0
            today_remit_online = today_remit_row["r_online"] if today_remit_row else 0

            today_wallet_topups = today_wallet_recharges_cash + today_wallet_recharges_online
            today_panchayat_remitted = today_remit_cash + today_remit_online

            work_udhar = conn.execute(
                """SELECT COALESCE(SUM(agreed_amount), 0) AS total FROM work 
                   WHERE start_date = ? AND is_archived = 0 
                     AND id NOT IN (SELECT work_id FROM payments WHERE payment_date = ? AND work_id IS NOT NULL AND LOWER(payment_method) != 'udhar')""",
                (date_str, date_str),
            ).fetchone()["total"]

            direct_udhar = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) AS total FROM payments 
                   WHERE payment_date = ? AND LOWER(payment_method) = 'udhar' AND work_id IS NULL""",
                (date_str,),
            ).fetchone()["total"]

            today_udhar_given = work_udhar + direct_udhar

            today_udhar_recovered = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) AS total FROM payments 
                   WHERE payment_date = ? AND payment_status = 'received' AND LOWER(payment_method) != 'udhar'
                     AND (LOWER(notes) LIKE '%udhar%' OR (work_id IS NOT NULL AND work_id IN (SELECT id FROM work WHERE start_date < ?)))""",
                (date_str, date_str),
            ).fetchone()["total"]

            total_aavak = today_cash_in + today_upi_in + today_dept_in
            total_javak = today_exp_cash + today_exp_online + today_wallet_topups + today_panchayat_remitted
            closing_cash = opening_cash + today_cash_in - (today_exp_cash + today_wallet_recharges_cash + today_remit_cash)
            closing_bank = opening_bank + today_upi_in + today_dept_in - (today_exp_online + today_wallet_recharges_online + today_remit_online)
            is_cash_deficit = closing_cash < 0

            comm_today_row = conn.execute(
                """SELECT COALESCE(SUM(vce_commission), 0) AS comm FROM work 
                   WHERE (start_date = ? OR completed_date = ?) AND status IN ('Completed', 'Completed / Delivered') AND is_archived = 0""",
                (date_str, date_str),
            ).fetchone()

            direct_fees_row = conn.execute(
                """SELECT COALESCE(SUM(amount), 0) AS direct_comm FROM payments 
                   WHERE payment_date = ? AND payment_status = 'received' AND work_id IS NULL AND LOWER(payment_method) != 'udhar'""",
                (date_str,),
            ).fetchone()

            net_commission_earned = (
                (comm_today_row["comm"] if comm_today_row else 0)
                + (direct_fees_row["direct_comm"] if direct_fees_row else 0)
                + today_dept_in
            )
            today_cash_surplus = today_cash_in - (today_exp_cash + today_wallet_recharges_cash + today_remit_cash)

            entries = []
            pay_rows = conn.execute(
                """SELECT p.amount, p.payment_method, p.payment_time, p.transaction_reference, per.name AS person_name, w.title AS work_title
                   FROM payments p
                   JOIN people per ON p.person_id = per.id
                   LEFT JOIN work w ON p.work_id = w.id
                   WHERE p.payment_date = ? AND p.payment_status = 'received'
                   ORDER BY p.payment_time ASC""",
                (date_str,),
            ).fetchall()
            for r in pay_rows:
                is_udhar_item = (r["payment_method"] or "").lower() == "udhar"
                entries.append(
                    RojmelDayRow(
                        type="aavak",
                        category="Citizen Credit (બાકી ખાતું)" if is_udhar_item else "Citizen Collection",
                        title=f"{r['person_name']} — {r['work_title'] or 'Service Fee'}",
                        method=r["payment_method"],
                        payment_method=r["payment_method"],
                        payment_mode=r["payment_method"],
                        amount=r["amount"],
                        time=r["payment_time"] or "10:00",
                        created_at=f"{date_str}T{r['payment_time'] or '10:00:00'}",
                        reference=r["transaction_reference"],
                    )
                )

            dept_rows = conn.execute(
                "SELECT scheme_name, dept_name, amount_received, order_ref FROM dept_work_orders WHERE disbursement_date = ?",
                (date_str,),
            ).fetchall()
            for d in dept_rows:
                entries.append(
                    RojmelDayRow(
                        type="aavak",
                        category="State Dept Disbursal",
                        title=f"{d['dept_name']} — {d['scheme_name']}",
                        method="Bank Transfer",
                        payment_method="Bank Transfer",
                        payment_mode="Bank Transfer",
                        amount=d["amount_received"],
                        time="11:30",
                        created_at=f"{date_str}T11:30:00",
                        reference=d["order_ref"],
                    )
                )

            exp_rows = conn.execute(
                """SELECT e.amount, e.payment_method, e.expense_time, e.title, ec.name AS cat_name
                   FROM expenses e
                   LEFT JOIN expense_categories ec ON e.category_id = ec.id
                   WHERE e.expense_date = ? AND e.is_archived = 0
                   ORDER BY e.expense_time ASC""",
                (date_str,),
            ).fetchall()
            for r in exp_rows:
                entries.append(
                    RojmelDayRow(
                        type="javak",
                        category=r["cat_name"] or "Center Expense",
                        title=r["title"],
                        method=r["payment_method"],
                        payment_method=r["payment_method"],
                        payment_mode=r["payment_method"],
                        amount=r["amount"],
                        time=r["expense_time"] or "12:00",
                        created_at=f"{date_str}T{r['expense_time'] or '12:00:00'}",
                        reference=None,
                    )
                )

            wallet_txs = conn.execute(
                """SELECT wt.amount, wt.reference_no, wt.notes, pw.portal_name 
                   FROM wallet_transactions wt
                   JOIN portal_wallets pw ON wt.wallet_id = pw.id
                   WHERE wt.transaction_date = ? AND wt.transaction_type = 'topup'""",
                (date_str,),
            ).fetchall()
            for w in wallet_txs:
                method = "Cash" if "[cash]" in (w["notes"] or "").lower() else "UPI / Bank"
                entries.append(
                    RojmelDayRow(
                        type="javak",
                        category="Portal Float Recharge",
                        title=f"Recharge: {w['portal_name']}",
                        method=method,
                        payment_method=method,
                        payment_mode=method,
                        amount=w["amount"],
                        time="14:00",
                        created_at=f"{date_str}T14:00:00",
                        reference=w["reference_no"],
                    )
                )

            remit_rows = conn.execute(
                "SELECT amount, payment_method, talati_receipt_no, notes FROM panchayat_remittances WHERE remittance_date = ?",
                (date_str,),
            ).fetchall()
            for rm in remit_rows:
                entries.append(
                    RojmelDayRow(
                        type="javak",
                        category="Panchayat Royalty Remittance",
                        title=f"Remitted to Gram Panchayat (Talati Rcpt: {rm['talati_receipt_no']})",
                        method=rm["payment_method"],
                        payment_method=rm["payment_method"],
                        payment_mode=rm["payment_method"],
                        amount=rm["amount"],
                        time="16:00",
                        created_at=f"{date_str}T16:00:00",
                        reference=rm["talati_receipt_no"],
                    )
                )

            day_close_row = conn.execute("SELECT * FROM rojmel_day_closes WHERE close_date = ?", (date_str,)).fetchone()
            day_close_info = None
            if day_close_row:
                d_close = dict(day_close_row)
                d_close["is_locked"] = bool(d_close["is_locked"])
                day_close_info = RojmelDayCloseResponse(**d_close)

            aavak_entries = [e for e in entries if e.type == "aavak"]
            javak_entries = [e for e in entries if e.type == "javak"]
            return RojmelSummary(
                date=date_str,
                target_date=date_str,
                opening_cash=opening_cash,
                opening_bank=opening_bank,
                opening_drawer_cash=opening_cash,
                opening_bank_balance=opening_bank,
                today_citizen_cash=today_cash_in,
                today_citizen_upi=today_upi_in,
                aavak_cash=today_cash_in,
                aavak_upi=today_upi_in,
                today_dept_received=today_dept_in,
                total_aavak=total_aavak,
                today_expenses_cash=today_exp_cash,
                today_expenses_online=today_exp_online,
                javak_cash=today_exp_cash,
                javak_upi=today_exp_online,
                today_wallet_topups=today_wallet_topups,
                today_wallet_recharges_cash=today_wallet_recharges_cash,
                today_wallet_recharges_online=today_wallet_recharges_online,
                today_panchayat_remitted=today_panchayat_remitted,
                total_javak=total_javak,
                closing_cash=closing_cash,
                closing_bank=closing_bank,
                closing_drawer_cash=closing_cash,
                closing_bank_balance=closing_bank,
                is_cash_deficit=is_cash_deficit,
                today_net_earnings=today_cash_surplus,
                net_commission_earned=net_commission_earned,
                today_udhar_given=today_udhar_given,
                today_udhar_recovered=today_udhar_recovered,
                day_close_info=day_close_info,
                is_day_closed=bool(day_close_info and day_close_info.is_locked),
                entries=entries,
                aavak_entries=aavak_entries,
                javak_entries=javak_entries,
                inflows=aavak_entries,
                outflows=javak_entries,
            )
