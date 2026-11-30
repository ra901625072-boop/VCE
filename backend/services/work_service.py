"""Service for Work / Application management and timeline tracking."""
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pymongo import ReturnDocument
from backend.core.exceptions import NotFoundException
from backend.database.connection import get_db, get_mongo_db, is_mongodb, mongo_transaction
from backend.database.models import format_utc_iso
from backend.database.queries import (
    get_work_with_balances,
    log_activity,
    mongo_get_work_with_balances,
    mongo_log_activity,
    next_seq_id,
)
from backend.schemas.work import WorkCreate, WorkUpdate
from backend.utils.dates import current_date_str, now_utc_iso


class WorkService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    def _deduct_portal_wallet(self, conn, portal_name: str, cost: int, token_no: str, work_id: int) -> None:
        """Automatically debits portal wallet float upon completion of an e-Gram service application."""
        if not portal_name or cost <= 0:
            return

        ref = f"WORK-{work_id}"
        existing = conn.execute(
            "SELECT id FROM wallet_transactions WHERE reference_no = ? AND transaction_type = 'service_debit'",
            (ref,),
        ).fetchone()
        if existing:
            return

        wallet = conn.execute(
            """SELECT * FROM portal_wallets 
               WHERE LOWER(portal_name) = LOWER(?) 
                  OR LOWER(portal_name) LIKE '%' || LOWER(?) || '%' 
                  OR LOWER(?) LIKE '%' || LOWER(portal_name) || '%' 
               LIMIT 1""",
            (portal_name, portal_name, portal_name),
        ).fetchone()

        if wallet:
            wallet_id = wallet["id"]
            new_bal = wallet["current_balance"] - cost
            today = current_date_str()
            now = now_utc_iso()
            conn.execute(
                "UPDATE portal_wallets SET current_balance = ?, updated_at = ? WHERE id = ?",
                (new_bal, now, wallet_id),
            )
            conn.execute(
                """INSERT INTO wallet_transactions 
                   (wallet_id, transaction_type, amount, balance_after, reference_no, transaction_date, notes, created_at)
                   VALUES (?, 'service_debit', ?, ?, ?, ?, ?, ?)""",
                (wallet_id, cost, new_bal, ref, today, f"Service debit for token {token_no}", now),
            )
            log_activity(
                conn,
                "portal_wallet",
                wallet_id,
                "service_debit",
                f"Deducted ₹{cost/100:.2f} for token {token_no} ({portal_name})",
            )

    @staticmethod
    def _find_matching_wallet_mongo(db: Any, portal_name: str, session: Optional[Any] = None) -> Optional[Dict[str, Any]]:
        pname_lower = portal_name.strip().lower()
        exact = db.portal_wallets.find_one({"portalNameLower": pname_lower}, session=session)
        if exact:
            return exact
        for w in db.portal_wallets.find({}, session=session):
            w_lower = w.get("portalNameLower", "")
            if pname_lower in w_lower or w_lower in pname_lower:
                return w
        return None

    def _deduct_portal_wallet_mongo(
        self, db: Any, portal_name: str, cost: int, token_no: str, work_id: int, session: Optional[Any]
    ) -> None:
        if not portal_name or cost <= 0:
            return
        ref = f"WORK-{work_id}"
        existing = db.wallet_transactions.find_one(
            {"referenceNo": ref, "transactionType": "service_debit"},
            session=session,
        )
        if existing:
            return

        wallet = self._find_matching_wallet_mongo(db, portal_name, session=session)
        if not wallet:
            return

        now = datetime.now(timezone.utc)
        today = current_date_str()
        updated_wallet = db.portal_wallets.find_one_and_update(
            {"id": wallet["id"]},
            {"$inc": {"currentBalance": -cost}, "$set": {"updatedAt": now}},
            return_document=ReturnDocument.AFTER,
            session=session,
        )
        new_bal = int(updated_wallet["currentBalance"])
        tx_id = next_seq_id(db, "wallet_transactions", session=session)
        db.wallet_transactions.insert_one(
            {
                "id": tx_id,
                "walletId": wallet["id"],
                "portalName": wallet["portalName"],
                "transactionType": "service_debit",
                "paymentMethod": "Wallet",
                "amount": cost,
                "balanceAfter": new_bal,
                "referenceNo": ref,
                "workId": work_id,
                "transactionDate": today,
                "notes": f"Service debit for token {token_no}",
                "createdAt": now,
            },
            session=session,
        )
        mongo_log_activity(
            db,
            "portal_wallet",
            wallet["id"],
            "service_debit",
            f"Deducted ₹{cost/100:.2f} for token {token_no} ({portal_name})",
            work_id=work_id,
            session=session,
        )

    def create(self, data: WorkCreate) -> Dict[str, Any]:
        token_no = (getattr(data, "token_no", "") or "").strip()
        if not token_no:
            date_part = (data.start_date or current_date_str()).replace("-", "")
            ms_suffix = str(int(time.time() * 1000))[-4:]
            token_no = f"TK-{date_part}-{ms_suffix}"

        portal_cost = getattr(data, "portal_cost", 0) or 0
        portal_name = getattr(data, "portal_name", "") or ""
        today_str = current_date_str()
        start_date = data.start_date or today_str
        completed_date = data.completed_date
        if data.status in ("Completed", "Completed / Delivered") and not completed_date:
            completed_date = today_str

        if self._use_mongo():
            db = get_mongo_db()
            person = db.people.find_one({"id": data.person_id})
            if not person:
                raise NotFoundException(f"Person with ID {data.person_id} does not exist.")

            now = datetime.now(timezone.utc)
            work_id = next_seq_id(db, "work")
            with mongo_transaction() as session:
                db.work.insert_one(
                    {
                        "id": work_id,
                        "personId": data.person_id,
                        "personSnapshot": {
                            "name": person["name"],
                            "phone": person.get("phone"),
                            "village": person.get("village", ""),
                        },
                        "title": data.title.strip(),
                        "description": data.description,
                        "category": data.category,
                        "agreedAmount": data.agreed_amount,
                        "receivedAmount": 0,
                        "status": data.status,
                        "priority": data.priority,
                        "startDate": start_date,
                        "deadline": data.deadline,
                        "completedDate": completed_date,
                        "notes": data.notes,
                        "serviceCategory": getattr(data, "service_category", "General") or "General",
                        "serviceName": getattr(data, "service_name", "") or "",
                        "portalName": portal_name,
                        "tokenNo": token_no,
                        "ackNo": getattr(data, "ack_no", "") or "",
                        "portalCost": portal_cost,
                        "panchayatShare": getattr(data, "panchayat_share", 0) or 0,
                        "vceCommission": getattr(data, "vce_commission", 0) or 0,
                        "isArchived": False,
                        "createdAt": now,
                        "updatedAt": now,
                    },
                    session=session,
                )
                mongo_log_activity(
                    db,
                    "work",
                    work_id,
                    "created",
                    f"Created application '{data.title}' (Token: {token_no}) for {person['name']}",
                    work_id=work_id,
                    session=session,
                )
                if data.status in ("Completed", "Completed / Delivered") and portal_cost > 0:
                    self._deduct_portal_wallet_mongo(db, portal_name, portal_cost, token_no, work_id, session)
            return self.get_by_id(work_id)

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            person = conn.execute("SELECT id, name FROM people WHERE id = ?", (data.person_id,)).fetchone()
            if not person:
                raise NotFoundException(f"Person with ID {data.person_id} does not exist.")

            cur = conn.execute(
                """
                INSERT INTO work (
                    person_id, title, description, category, agreed_amount,
                    status, priority, start_date, deadline, completed_date,
                    notes, service_category, service_name, portal_name,
                    token_no, ack_no, portal_cost, panchayat_share, vce_commission,
                    is_archived, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    data.person_id,
                    data.title.strip(),
                    data.description,
                    data.category,
                    data.agreed_amount,
                    data.status,
                    data.priority,
                    start_date,
                    data.deadline,
                    completed_date,
                    data.notes,
                    getattr(data, "service_category", "General") or "General",
                    getattr(data, "service_name", "") or "",
                    portal_name,
                    token_no,
                    getattr(data, "ack_no", "") or "",
                    portal_cost,
                    getattr(data, "panchayat_share", 0) or 0,
                    getattr(data, "vce_commission", 0) or 0,
                    now,
                    now,
                ),
            )
            work_id = cur.lastrowid
            log_activity(
                conn,
                "work",
                work_id,
                "created",
                f"Created application '{data.title}' (Token: {token_no}) for {person['name']}",
            )

            if data.status in ("Completed", "Completed / Delivered") and portal_cost > 0:
                self._deduct_portal_wallet(conn, portal_name, portal_cost, token_no, work_id)

        return self.get_by_id(work_id)

    def get_by_id(self, work_id: int) -> Dict[str, Any]:
        if self._use_mongo():
            row = mongo_get_work_with_balances(get_mongo_db(), work_id)
            if not row:
                raise NotFoundException(f"Work with ID {work_id} not found")
            return row

        with get_db(self.db_path) as conn:
            row = get_work_with_balances(conn, work_id)
            if not row:
                raise NotFoundException(f"Work with ID {work_id} not found")
            row["is_archived"] = bool(row["is_archived"])
            return row

    def list_all(
        self,
        person_id: Optional[int] = None,
        status: Optional[str] = None,
        category: Optional[str] = None,
        priority: Optional[str] = None,
        deadline_from: Optional[str] = None,
        deadline_to: Optional[str] = None,
        query: Optional[str] = None,
        include_archived: bool = False,
    ) -> List[Dict[str, Any]]:
        if self._use_mongo():
            db = get_mongo_db()
            flt: Dict[str, Any] = {}
            if not include_archived:
                flt["isArchived"] = False
            if person_id:
                flt["personId"] = person_id
            if status:
                flt["status"] = status
            if category:
                flt["$or"] = [{"category": category}, {"serviceCategory": category}]
            if priority:
                flt["priority"] = priority
            if deadline_from or deadline_to:
                dl_rng: Dict[str, Any] = {}
                if deadline_from:
                    dl_rng["$gte"] = deadline_from
                if deadline_to:
                    dl_rng["$lte"] = deadline_to
                flt["deadline"] = dl_rng
            if query:
                pat = {"$regex": re.escape(query.strip()), "$options": "i"}
                q_or = [
                    {"title": pat},
                    {"description": pat},
                    {"personSnapshot.name": pat},
                    {"tokenNo": pat},
                    {"ackNo": pat},
                ]
                if "$or" in flt:
                    flt = {"$and": [flt, {"$or": q_or}]}
                else:
                    flt["$or"] = q_or

            work_docs = list(db.work.find(flt).sort("createdAt", -1))
            if not work_docs:
                return []

            work_ids = [w["id"] for w in work_docs]
            rec_map = {
                r["_id"]: int(r["received_amount"])
                for r in db.payments.aggregate(
                    [
                        {
                            "$match": {
                                "workId": {"$in": work_ids},
                                "paymentStatus": "received",
                                "paymentMethodLower": {"$ne": "udhar"},
                            }
                        },
                        {"$group": {"_id": "$workId", "received_amount": {"$sum": "$amount"}}},
                    ]
                )
            }

            results = []
            for w in work_docs:
                agreed = int(w.get("agreedAmount", 0))
                rec = rec_map.get(w["id"], 0)
                snap = w.get("personSnapshot") or {}
                results.append(
                    {
                        "id": w["id"],
                        "person_id": w["personId"],
                        "title": w["title"],
                        "description": w.get("description"),
                        "category": w.get("category", "General"),
                        "agreed_amount": agreed,
                        "status": w.get("status", "New"),
                        "priority": w.get("priority", "Medium"),
                        "start_date": w.get("startDate"),
                        "deadline": w.get("deadline"),
                        "completed_date": w.get("completedDate"),
                        "notes": w.get("notes"),
                        "service_category": w.get("serviceCategory", "General"),
                        "service_name": w.get("serviceName", ""),
                        "portal_name": w.get("portalName", ""),
                        "token_no": w.get("tokenNo", ""),
                        "ack_no": w.get("ackNo", ""),
                        "portal_cost": int(w.get("portalCost", 0)),
                        "panchayat_share": int(w.get("panchayatShare", 0)),
                        "vce_commission": int(w.get("vceCommission", 0)),
                        "is_archived": bool(w.get("isArchived", False)),
                        "created_at": format_utc_iso(w.get("createdAt")),
                        "updated_at": format_utc_iso(w.get("updatedAt")),
                        "person_name": snap.get("name"),
                        "person_phone": snap.get("phone"),
                        "person_village": snap.get("village"),
                        "received_amount": rec,
                        "pending_amount": max(0, agreed - rec),
                    }
                )
            return results

        with get_db(self.db_path) as conn:
            sql = """
            SELECT 
                w.*,
                p.name AS person_name,
                p.phone AS person_phone,
                p.village AS person_village,
                COALESCE(SUM(CASE WHEN pay.payment_status = 'received' AND LOWER(pay.payment_method) != 'udhar' THEN pay.amount ELSE 0 END), 0) AS received_amount
            FROM work w
            JOIN people p ON w.person_id = p.id
            LEFT JOIN payments pay ON pay.work_id = w.id
            WHERE 1=1
            """
            params: List[Any] = []

            if not include_archived:
                sql += " AND w.is_archived = 0"
            if person_id:
                sql += " AND w.person_id = ?"
                params.append(person_id)
            if status:
                sql += " AND w.status = ?"
                params.append(status)
            if category:
                sql += " AND (w.category = ? OR w.service_category = ?)"
                params.extend([category, category])
            if priority:
                sql += " AND w.priority = ?"
                params.append(priority)
            if deadline_from:
                sql += " AND w.deadline >= ?"
                params.append(deadline_from)
            if deadline_to:
                sql += " AND w.deadline <= ?"
                params.append(deadline_to)
            if query:
                sql += " AND (w.title LIKE ? OR w.description LIKE ? OR p.name LIKE ? OR w.token_no LIKE ? OR w.ack_no LIKE ?)"
                like_term = f"%{query.strip()}%"
                params.extend([like_term, like_term, like_term, like_term, like_term])

            sql += " GROUP BY w.id, p.id ORDER BY w.created_at DESC"

            rows = conn.execute(sql, params).fetchall()
            for r in rows:
                r["pending_amount"] = max(0, r["agreed_amount"] - r["received_amount"])
                r["is_archived"] = bool(r["is_archived"])
            return rows

    def update(self, work_id: int, data: WorkUpdate) -> Dict[str, Any]:
        existing = self.get_by_id(work_id)
        update_dict = data.model_dump(exclude_unset=True)
        if "status" in update_dict and update_dict["status"] in ("Completed", "Completed / Delivered") and not existing.get("completed_date"):
            update_dict["completed_date"] = current_date_str()
        if not update_dict:
            return existing

        if self._use_mongo():
            field_map = {
                "person_id": "personId",
                "title": "title",
                "description": "description",
                "category": "category",
                "agreed_amount": "agreedAmount",
                "status": "status",
                "priority": "priority",
                "start_date": "startDate",
                "deadline": "deadline",
                "completed_date": "completedDate",
                "notes": "notes",
                "service_category": "serviceCategory",
                "service_name": "serviceName",
                "portal_name": "portalName",
                "token_no": "tokenNo",
                "ack_no": "ackNo",
                "portal_cost": "portalCost",
                "panchayat_share": "panchayatShare",
                "vce_commission": "vceCommission",
                "is_archived": "isArchived",
            }
            db = get_mongo_db()
            set_fields = {
                field_map[k]: (bool(v) if k == "is_archived" else v)
                for k, v in update_dict.items()
                if k in field_map
            }
            if "person_id" in update_dict:
                person = db.people.find_one({"id": update_dict["person_id"]})
                if not person:
                    raise NotFoundException(f"Person with ID {update_dict['person_id']} does not exist.")
                set_fields["personSnapshot"] = {
                    "name": person["name"],
                    "phone": person.get("phone"),
                    "village": person.get("village", ""),
                }
            set_fields["updatedAt"] = datetime.now(timezone.utc)

            with mongo_transaction() as session:
                db.work.update_one({"id": work_id}, {"$set": set_fields}, session=session)
                if "title" in update_dict or "start_date" in update_dict:
                    pay_sync = {}
                    if "title" in update_dict:
                        pay_sync["workTitle"] = update_dict["title"]
                        db.expenses.update_many(
                            {"workId": work_id}, {"$set": {"workTitle": update_dict["title"]}}, session=session
                        )
                    if "start_date" in update_dict:
                        pay_sync["workStartDate"] = update_dict["start_date"]
                    if pay_sync:
                        db.payments.update_many({"workId": work_id}, {"$set": pay_sync}, session=session)

                mongo_log_activity(
                    db, "work", work_id, "updated", f"Updated work '{existing['title']}'", work_id=work_id, session=session
                )
                new_status = update_dict.get("status", existing.get("status"))
                portal_cost = update_dict.get("portal_cost", existing.get("portal_cost", 0))
                portal_name = update_dict.get("portal_name", existing.get("portal_name", ""))
                token_no = update_dict.get("token_no", existing.get("token_no", ""))
                if new_status in ("Completed", "Completed / Delivered") and portal_cost > 0:
                    self._deduct_portal_wallet_mongo(db, portal_name, portal_cost, token_no, work_id, session)

            return self.get_by_id(work_id)

        updates = []
        params = []
        for key, val in update_dict.items():
            updates.append(f"{key} = ?")
            params.append((1 if val else 0) if key == "is_archived" else val)
        updates.append("updated_at = ?")
        params.extend([now_utc_iso(), work_id])

        with get_db(self.db_path) as conn:
            conn.execute(f"UPDATE work SET {', '.join(updates)} WHERE id = ?", params)
            log_activity(conn, "work", work_id, "updated", f"Updated work '{existing['title']}'")

            new_status = update_dict.get("status", existing.get("status"))
            portal_cost = update_dict.get("portal_cost", existing.get("portal_cost", 0))
            portal_name = update_dict.get("portal_name", existing.get("portal_name", ""))
            token_no = update_dict.get("token_no", existing.get("token_no", ""))
            if new_status in ("Completed", "Completed / Delivered") and portal_cost > 0:
                self._deduct_portal_wallet(conn, portal_name, portal_cost, token_no, work_id)

        return self.get_by_id(work_id)

    def delete(self, work_id: int, cascade: bool = False) -> None:
        """Deletes work safely. If cascade=True, deletes linked payments as well."""
        existing = self.get_by_id(work_id)
        if self._use_mongo():
            db = get_mongo_db()
            with mongo_transaction() as session:
                p_count = db.payments.count_documents({"workId": work_id}, session=session)
                if cascade:
                    db.payments.delete_many({"workId": work_id}, session=session)
                    db.expenses.update_many(
                        {"workId": work_id}, {"$set": {"workId": None, "workTitle": None}}, session=session
                    )
                    db.work.delete_one({"id": work_id}, session=session)
                    mongo_log_activity(
                        db,
                        "work",
                        work_id,
                        "deleted",
                        f"Hard deleted work and linked payments: '{existing['title']}'",
                        work_id=work_id,
                        session=session,
                    )
                elif p_count > 0:
                    db.work.update_one(
                        {"id": work_id},
                        {"$set": {"isArchived": True, "updatedAt": datetime.now(timezone.utc)}},
                        session=session,
                    )
                    mongo_log_activity(
                        db,
                        "work",
                        work_id,
                        "archived",
                        f"Archived work '{existing['title']}' because {p_count} payments are linked.",
                        work_id=work_id,
                        session=session,
                    )
                else:
                    db.expenses.update_many(
                        {"workId": work_id}, {"$set": {"workId": None, "workTitle": None}}, session=session
                    )
                    db.work.delete_one({"id": work_id}, session=session)
                    mongo_log_activity(
                        db,
                        "work",
                        work_id,
                        "deleted",
                        f"Deleted work '{existing['title']}'",
                        work_id=work_id,
                        session=session,
                    )
            return

        with get_db(self.db_path) as conn:
            p_count = conn.execute("SELECT COUNT(*) AS c FROM payments WHERE work_id = ?", (work_id,)).fetchone()["c"]
            if cascade:
                conn.execute("DELETE FROM payments WHERE work_id = ?", (work_id,))
                conn.execute("DELETE FROM work WHERE id = ?", (work_id,))
                log_activity(conn, "work", work_id, "deleted", f"Hard deleted work and linked payments: '{existing['title']}'")
            elif p_count > 0:
                conn.execute("UPDATE work SET is_archived = 1, updated_at = ? WHERE id = ?", (now_utc_iso(), work_id))
                log_activity(conn, "work", work_id, "archived", f"Archived work '{existing['title']}' because {p_count} payments are linked.")
            else:
                conn.execute("DELETE FROM work WHERE id = ?", (work_id,))
                log_activity(conn, "work", work_id, "deleted", f"Deleted work '{existing['title']}'")

    def get_timeline(self, work_id: int) -> Dict[str, Any]:
        """Provides full timeline: Citizen -> Application -> Agreed Amount -> Payments -> Remaining Amount -> Status."""
        work = self.get_by_id(work_id)
        if self._use_mongo():
            db = get_mongo_db()
            payments = [
                {
                    "id": p["id"],
                    "person_id": p["personId"],
                    "work_id": p.get("workId"),
                    "amount": int(p["amount"]),
                    "payment_method": p["paymentMethod"],
                    "payment_status": p.get("paymentStatus", "received"),
                    "transaction_reference": p.get("transactionReference"),
                    "payment_date": p["paymentDate"],
                    "payment_time": p["paymentTime"],
                    "notes": p.get("notes"),
                    "created_at": format_utc_iso(p.get("createdAt")),
                    "updated_at": format_utc_iso(p.get("updatedAt")),
                }
                for p in db.payments.find({"workId": work_id}).sort([("paymentDate", 1), ("paymentTime", 1)])
            ]
            expenses = [
                {
                    "id": e["id"],
                    "category_id": e.get("categoryId"),
                    "title": e["title"],
                    "description": e.get("description"),
                    "amount": int(e["amount"]),
                    "payment_method": e.get("paymentMethod", "Cash"),
                    "expense_date": e["expenseDate"],
                    "expense_time": e["expenseTime"],
                    "vendor": e.get("vendor"),
                    "work_id": e.get("workId"),
                    "receipt_ref": e.get("receiptRef"),
                    "notes": e.get("notes"),
                    "is_archived": bool(e.get("isArchived", False)),
                    "created_at": format_utc_iso(e.get("createdAt")),
                    "updated_at": format_utc_iso(e.get("updatedAt")),
                }
                for e in db.expenses.find({"workId": work_id}).sort([("expenseDate", 1), ("expenseTime", 1)])
            ]
            activities = [
                {
                    "id": a["id"],
                    "timestamp": format_utc_iso(a.get("timestamp")),
                    "entity_type": a["entityType"],
                    "entity_id": a["entityId"],
                    "action": a["action"],
                    "description": a["description"],
                }
                for a in db.activity_log.find(
                    {"$or": [{"workId": work_id}, {"entityType": "work", "entityId": work_id}]}
                ).sort("timestamp", 1)
            ]
            work["payments"] = payments
            work["expenses"] = expenses
            work["activities"] = activities
            return work

        with get_db(self.db_path) as conn:
            payments = conn.execute(
                """
                SELECT * FROM payments 
                WHERE work_id = ? 
                ORDER BY payment_date ASC, payment_time ASC
                """,
                (work_id,),
            ).fetchall()

            expenses = conn.execute(
                """
                SELECT * FROM expenses 
                WHERE work_id = ? 
                ORDER BY expense_date ASC, expense_time ASC
                """,
                (work_id,),
            ).fetchall()

            activities = conn.execute(
                """
                SELECT * FROM activity_log 
                WHERE (entity_type = 'work' AND entity_id = ?) 
                   OR (entity_type = 'payment' AND entity_id IN (SELECT id FROM payments WHERE work_id = ?))
                ORDER BY timestamp ASC
                """,
                (work_id, work_id),
            ).fetchall()

            work["payments"] = payments
            work["expenses"] = expenses
            work["activities"] = activities
            return work
