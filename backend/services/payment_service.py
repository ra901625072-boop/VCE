"""Service for Payments and Income transactions."""
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from backend.core.exceptions import NotFoundException
from backend.database.connection import get_db, get_mongo_db, is_mongodb, mongo_transaction
from backend.database.models import format_utc_iso
from backend.database.queries import get_work_with_balances, log_activity, mongo_log_activity, next_seq_id
from backend.schemas.payment import PaymentCreate, PaymentUpdate
from backend.schemas.person import PersonCreate
from backend.services.person_service import PersonService
from backend.utils.dates import now_utc_iso
from backend.utils.money import format_inr


class PaymentService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _is_counted_received(payment_status: str, payment_method: str) -> bool:
        return (payment_status or "").lower() == "received" and (payment_method or "").lower() != "udhar"

    @staticmethod
    def _mongo_to_api(doc: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": doc["id"],
            "person_id": doc["personId"],
            "work_id": doc.get("workId"),
            "amount": int(doc["amount"]),
            "payment_method": doc["paymentMethod"],
            "payment_status": doc.get("paymentStatus", "received"),
            "transaction_reference": doc.get("transactionReference"),
            "payment_date": doc["paymentDate"],
            "payment_time": doc["paymentTime"],
            "notes": doc.get("notes"),
            "created_at": format_utc_iso(doc.get("createdAt")),
            "updated_at": format_utc_iso(doc.get("updatedAt")),
            "person_name": doc.get("personName"),
            "work_title": doc.get("workTitle"),
        }

    def create(self, data: PaymentCreate) -> Dict[str, Any]:
        now_str = now_utc_iso()
        payment_date = data.payment_date or now_str[:10]
        payment_time = data.payment_time or now_str[11:19]

        if self._use_mongo():
            db = get_mongo_db()
            now_dt = datetime.now(timezone.utc)
            person_service = PersonService()

            with mongo_transaction() as session:
                person_id = data.person_id
                if not person_id and data.person_name and data.auto_create_person:
                    cleaned_name = data.person_name.strip()
                    existing = db.people.find_one({"name": cleaned_name}, session=session)
                    if existing:
                        person_id = existing["id"]
                    else:
                        new_p = person_service.create(
                            PersonCreate(name=cleaned_name, village="Pali", notes="Registered via direct receipt"),
                            session=session,
                        )
                        person_id = new_p["id"]

                if not person_id:
                    walkin = db.people.find_one(
                        {"$or": [{"name": {"$regex": "Walk-in", "$options": "i"}}, {"name": {"$regex": "સામાન્ય"}}]},
                        session=session,
                    )
                    if not walkin:
                        new_w = person_service.create(
                            PersonCreate(
                                name="Walk-in Citizen (સામાન્ય આવક)",
                                village="Pali",
                                notes="System walk-in citizen for direct receipts and counter services",
                            ),
                            session=session,
                        )
                        person_id = new_w["id"]
                    else:
                        person_id = walkin["id"]

                person = db.people.find_one({"id": person_id}, session=session)
                if not person:
                    raise NotFoundException(f"Person with ID {person_id} does not exist.")

                work_title = None
                work_start_date = None
                if data.work_id:
                    work = db.work.find_one({"id": data.work_id}, session=session)
                    if not work:
                        raise NotFoundException(f"Work with ID {data.work_id} does not exist.")
                    work_title = work["title"]
                    work_start_date = work.get("startDate")

                notes = data.notes or ""
                if data.person_name and data.person_name.strip() != person["name"]:
                    notes = f"Source: {data.person_name.strip()}" + (f" | {notes}" if notes else "")

                payment_id = next_seq_id(db, "payments", session=session)
                db.payments.insert_one(
                    {
                        "id": payment_id,
                        "personId": person_id,
                        "personName": person["name"],
                        "workId": data.work_id,
                        "workTitle": work_title,
                        "workStartDate": work_start_date,
                        "amount": data.amount,
                        "paymentMethod": data.payment_method,
                        "paymentMethodLower": data.payment_method.lower(),
                        "paymentStatus": data.payment_status,
                        "transactionReference": data.transaction_reference,
                        "paymentDate": payment_date,
                        "paymentTime": payment_time,
                        "notes": notes,
                        "createdAt": now_dt,
                        "updatedAt": now_dt,
                    },
                    session=session,
                )

                if data.work_id and self._is_counted_received(data.payment_status, data.payment_method):
                    db.work.update_one(
                        {"id": data.work_id},
                        {"$inc": {"receivedAmount": data.amount}, "$set": {"updatedAt": now_dt}},
                        session=session,
                    )

                amount_fmt = format_inr(data.amount)
                display_entity = data.person_name or person["name"]
                if data.payment_method and data.payment_method.lower() == "udhar":
                    desc = f"Recorded direct Udhar of {amount_fmt} to {display_entity}"
                else:
                    desc = f"Received {amount_fmt} via {data.payment_method} from {display_entity}"
                if work_title:
                    desc += f" for work '{work_title}'"
                mongo_log_activity(db, "payment", payment_id, "created", desc, work_id=data.work_id, session=session)

            return self.get_by_id(payment_id)

        with get_db(self.db_path) as conn:
            person_id = data.person_id

            if not person_id and data.person_name and data.auto_create_person:
                cleaned_name = data.person_name.strip()
                existing = conn.execute("SELECT id FROM people WHERE name = ?", (cleaned_name,)).fetchone()
                if existing:
                    person_id = existing["id"]
                else:
                    new_p = PersonService(self.db_path).create(
                        PersonCreate(name=cleaned_name, village="Pali", notes="Registered via direct receipt")
                    )
                    person_id = new_p["id"]

            if not person_id:
                walkin = conn.execute(
                    "SELECT id, name FROM people WHERE name LIKE '%Walk-in%' OR name LIKE '%સામાન્ય%'"
                ).fetchone()
                if not walkin:
                    new_w = PersonService(self.db_path).create(
                        PersonCreate(
                            name="Walk-in Citizen (સામાન્ય આવક)",
                            village="Pali",
                            notes="System walk-in citizen for direct receipts and counter services",
                        )
                    )
                    person_id = new_w["id"]
                else:
                    person_id = walkin["id"]

            person = conn.execute("SELECT id, name FROM people WHERE id = ?", (person_id,)).fetchone()
            if not person:
                raise NotFoundException(f"Person with ID {person_id} does not exist.")

            work_title = None
            if data.work_id:
                work = get_work_with_balances(conn, data.work_id)
                if not work:
                    raise NotFoundException(f"Work with ID {data.work_id} does not exist.")
                work_title = work["title"]

            notes = data.notes or ""
            if data.person_name and data.person_name.strip() != person["name"]:
                notes = f"Source: {data.person_name.strip()}" + (f" | {notes}" if notes else "")

            cur = conn.execute(
                """
                INSERT INTO payments (
                    person_id, work_id, amount, payment_method,
                    payment_status, transaction_reference, payment_date,
                    payment_time, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    person_id,
                    data.work_id,
                    data.amount,
                    data.payment_method,
                    data.payment_status,
                    data.transaction_reference,
                    payment_date,
                    payment_time,
                    notes,
                    now_str,
                    now_str,
                ),
            )
            payment_id = cur.lastrowid

            amount_fmt = format_inr(data.amount)
            display_entity = data.person_name or person["name"]
            if data.payment_method and data.payment_method.lower() == "udhar":
                desc = f"Recorded direct Udhar of {amount_fmt} to {display_entity}"
            else:
                desc = f"Received {amount_fmt} via {data.payment_method} from {display_entity}"
            if work_title:
                desc += f" for work '{work_title}'"
            log_activity(conn, "payment", payment_id, "created", desc)

        return self.get_by_id(payment_id)

    def get_by_id(self, payment_id: int) -> Dict[str, Any]:
        if self._use_mongo():
            doc = get_mongo_db().payments.find_one({"id": payment_id})
            if not doc:
                raise NotFoundException(f"Payment with ID {payment_id} not found")
            return self._mongo_to_api(doc)

        with get_db(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT p.*, per.name AS person_name, w.title AS work_title
                FROM payments p
                JOIN people per ON p.person_id = per.id
                LEFT JOIN work w ON p.work_id = w.id
                WHERE p.id = ?
                """,
                (payment_id,),
            ).fetchone()
            if not row:
                raise NotFoundException(f"Payment with ID {payment_id} not found")
            return row

    def list_all(
        self,
        person_id: Optional[int] = None,
        work_id: Optional[int] = None,
        payment_method: Optional[str] = None,
        payment_status: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        min_amount: Optional[int] = None,
        max_amount: Optional[int] = None,
        query: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if self._use_mongo():
            flt: Dict[str, Any] = {}
            if person_id:
                flt["personId"] = person_id
            if work_id:
                flt["workId"] = work_id
            if payment_method:
                flt["paymentMethodLower"] = payment_method.lower()
            if payment_status:
                flt["paymentStatus"] = payment_status.lower()
            if date_from or date_to:
                date_rng: Dict[str, Any] = {}
                if date_from:
                    date_rng["$gte"] = date_from
                if date_to:
                    date_rng["$lte"] = date_to
                flt["paymentDate"] = date_rng
            if min_amount is not None or max_amount is not None:
                amt_rng: Dict[str, Any] = {}
                if min_amount is not None:
                    amt_rng["$gte"] = min_amount
                if max_amount is not None:
                    amt_rng["$lte"] = max_amount
                flt["amount"] = amt_rng
            if query:
                pat = {"$regex": re.escape(query.strip()), "$options": "i"}
                flt["$or"] = [
                    {"personName": pat},
                    {"transactionReference": pat},
                    {"notes": pat},
                    {"workTitle": pat},
                ]
            docs = get_mongo_db().payments.find(flt).sort([("paymentDate", -1), ("paymentTime", -1)])
            return [self._mongo_to_api(d) for d in docs]

        with get_db(self.db_path) as conn:
            sql = """
            SELECT p.*, per.name AS person_name, w.title AS work_title
            FROM payments p
            JOIN people per ON p.person_id = per.id
            LEFT JOIN work w ON p.work_id = w.id
            WHERE 1=1
            """
            params: List[Any] = []

            if person_id:
                sql += " AND p.person_id = ?"
                params.append(person_id)
            if work_id:
                sql += " AND p.work_id = ?"
                params.append(work_id)
            if payment_method:
                sql += " AND LOWER(p.payment_method) = LOWER(?)"
                params.append(payment_method)
            if payment_status:
                sql += " AND LOWER(p.payment_status) = LOWER(?)"
                params.append(payment_status)
            if date_from:
                sql += " AND p.payment_date >= ?"
                params.append(date_from)
            if date_to:
                sql += " AND p.payment_date <= ?"
                params.append(date_to)
            if min_amount is not None:
                sql += " AND p.amount >= ?"
                params.append(min_amount)
            if max_amount is not None:
                sql += " AND p.amount <= ?"
                params.append(max_amount)
            if query:
                sql += " AND (per.name LIKE ? OR p.transaction_reference LIKE ? OR p.notes LIKE ? OR w.title LIKE ?)"
                like_term = f"%{query.strip()}%"
                params.extend([like_term, like_term, like_term, like_term])

            sql += " ORDER BY p.payment_date DESC, p.payment_time DESC"
            return conn.execute(sql, params).fetchall()

    def update(self, payment_id: int, data: PaymentUpdate) -> Dict[str, Any]:
        existing = self.get_by_id(payment_id)
        update_dict = data.model_dump(exclude_unset=True)
        if not update_dict:
            return existing

        if self._use_mongo():
            field_map = {
                "person_id": "personId",
                "work_id": "workId",
                "amount": "amount",
                "payment_method": "paymentMethod",
                "payment_status": "paymentStatus",
                "transaction_reference": "transactionReference",
                "payment_date": "paymentDate",
                "payment_time": "paymentTime",
                "notes": "notes",
            }
            db = get_mongo_db()
            now_dt = datetime.now(timezone.utc)
            set_fields = {field_map[k]: v for k, v in update_dict.items() if k in field_map}
            if "payment_method" in update_dict and update_dict["payment_method"]:
                set_fields["paymentMethodLower"] = update_dict["payment_method"].lower()
            if "person_id" in update_dict:
                per = db.people.find_one({"id": update_dict["person_id"]}, {"name": 1})
                if not per:
                    raise NotFoundException(f"Person with ID {update_dict['person_id']} does not exist.")
                set_fields["personName"] = per["name"]
            if "work_id" in update_dict:
                if update_dict["work_id"]:
                    w = db.work.find_one({"id": update_dict["work_id"]}, {"title": 1, "startDate": 1})
                    if not w:
                        raise NotFoundException(f"Work with ID {update_dict['work_id']} does not exist.")
                    set_fields["workTitle"] = w["title"]
                    set_fields["workStartDate"] = w.get("startDate")
                else:
                    set_fields["workTitle"] = None
                    set_fields["workStartDate"] = None
            set_fields["updatedAt"] = now_dt

            old_work_id = existing.get("work_id")
            new_work_id = update_dict.get("work_id", old_work_id)
            old_counted = existing["amount"] if (old_work_id and self._is_counted_received(existing["payment_status"], existing["payment_method"])) else 0
            new_status = update_dict.get("payment_status", existing["payment_status"])
            new_method = update_dict.get("payment_method", existing["payment_method"])
            new_amount = update_dict.get("amount", existing["amount"])
            new_counted = new_amount if (new_work_id and self._is_counted_received(new_status, new_method)) else 0

            with mongo_transaction() as session:
                db.payments.update_one({"id": payment_id}, {"$set": set_fields}, session=session)
                if old_work_id and old_work_id == new_work_id:
                    delta = new_counted - old_counted
                    if delta != 0:
                        db.work.update_one(
                            {"id": new_work_id},
                            {"$inc": {"receivedAmount": delta}, "$set": {"updatedAt": now_dt}},
                            session=session,
                        )
                else:
                    if old_work_id and old_counted:
                        db.work.update_one(
                            {"id": old_work_id},
                            {"$inc": {"receivedAmount": -old_counted}, "$set": {"updatedAt": now_dt}},
                            session=session,
                        )
                    if new_work_id and new_counted:
                        db.work.update_one(
                            {"id": new_work_id},
                            {"$inc": {"receivedAmount": new_counted}, "$set": {"updatedAt": now_dt}},
                            session=session,
                        )
                mongo_log_activity(
                    db,
                    "payment",
                    payment_id,
                    "updated",
                    f"Updated payment #{payment_id}",
                    work_id=new_work_id,
                    session=session,
                )
            return self.get_by_id(payment_id)

        updates = [f"{key} = ?" for key in update_dict]
        params = list(update_dict.values())
        updates.append("updated_at = ?")
        params.extend([now_utc_iso(), payment_id])

        with get_db(self.db_path) as conn:
            conn.execute(f"UPDATE payments SET {', '.join(updates)} WHERE id = ?", params)
            log_activity(conn, "payment", payment_id, "updated", f"Updated payment #{payment_id}")

        return self.get_by_id(payment_id)

    def delete(self, payment_id: int) -> None:
        existing = self.get_by_id(payment_id)
        if self._use_mongo():
            db = get_mongo_db()
            now_dt = datetime.now(timezone.utc)
            with mongo_transaction() as session:
                db.payments.delete_one({"id": payment_id}, session=session)
                if existing.get("work_id") and self._is_counted_received(
                    existing["payment_status"], existing["payment_method"]
                ):
                    db.work.update_one(
                        {"id": existing["work_id"]},
                        {"$inc": {"receivedAmount": -existing["amount"]}, "$set": {"updatedAt": now_dt}},
                        session=session,
                    )
                mongo_log_activity(
                    db,
                    "payment",
                    payment_id,
                    "deleted",
                    f"Deleted payment #{payment_id} for {format_inr(existing['amount'])}",
                    work_id=existing.get("work_id"),
                    session=session,
                )
            return

        with get_db(self.db_path) as conn:
            conn.execute("DELETE FROM payments WHERE id = ?", (payment_id,))
            log_activity(
                conn,
                "payment",
                payment_id,
                "deleted",
                f"Deleted payment #{payment_id} for {format_inr(existing['amount'])}",
            )
