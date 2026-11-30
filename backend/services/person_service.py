"""Service for Person / Client business logic."""
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from backend.core.exceptions import NotFoundException
from backend.database.connection import get_db, get_mongo_db, is_mongodb, mongo_transaction
from backend.database.models import format_utc_iso
from backend.database.queries import (
    get_person_financial_summary,
    log_activity,
    mongo_get_person_financial_summary,
    mongo_log_activity,
    next_seq_id,
)
from backend.schemas.person import PersonCreate, PersonUpdate
from backend.utils.dates import now_utc_iso


class PersonService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _mongo_to_api(doc: Dict[str, Any], summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        tags = doc.get("tags")
        if isinstance(tags, list):
            tags = ",".join(tags)
        out = {
            "id": doc["id"],
            "name": doc["name"],
            "phone": doc.get("phone"),
            "email": doc.get("email"),
            "company": doc.get("company"),
            "address": doc.get("address"),
            "notes": doc.get("notes"),
            "tags": tags,
            "village": doc.get("village", ""),
            "aadhaar_last4": doc.get("aadhaarLast4", ""),
            "ration_card_no": doc.get("rationCardNo", ""),
            "khata_no": doc.get("khataNo", ""),
            "citizen_type": doc.get("citizenType", "General"),
            "is_archived": bool(doc.get("isArchived", False)),
            "created_at": format_utc_iso(doc.get("createdAt")),
            "updated_at": format_utc_iso(doc.get("updatedAt")),
        }
        if summary is not None:
            out.update(summary)
        return out

    def create(self, data: PersonCreate, *, session: Optional[Any] = None) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            person_id = next_seq_id(db, "people", session=session)
            with mongo_transaction(session=session) as active_session:
                db.people.insert_one(
                    {
                        "id": person_id,
                        "name": data.name.strip(),
                        "phone": data.phone,
                        "email": data.email,
                        "company": data.company,
                        "address": data.address,
                        "notes": data.notes,
                        "tags": data.tags,
                        "village": getattr(data, "village", "") or "",
                        "aadhaarLast4": getattr(data, "aadhaar_last4", "") or "",
                        "rationCardNo": getattr(data, "ration_card_no", "") or "",
                        "khataNo": getattr(data, "khata_no", "") or "",
                        "citizenType": getattr(data, "citizen_type", "General") or "General",
                        "isArchived": False,
                        "createdAt": now,
                        "updatedAt": now,
                    },
                    session=active_session,
                )
                mongo_log_activity(
                    db, "person", person_id, "created", f"Created person: {data.name}", session=active_session
                )
            return self.get_by_id(person_id, session=session)

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO people (name, phone, email, company, address, notes, tags, village, aadhaar_last4, ration_card_no, khata_no, citizen_type, is_archived, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    data.name.strip(),
                    data.phone,
                    data.email,
                    data.company,
                    data.address,
                    data.notes,
                    data.tags,
                    getattr(data, "village", "") or "",
                    getattr(data, "aadhaar_last4", "") or "",
                    getattr(data, "ration_card_no", "") or "",
                    getattr(data, "khata_no", "") or "",
                    getattr(data, "citizen_type", "General") or "General",
                    now,
                    now,
                ),
            )
            person_id = cur.lastrowid
            log_activity(conn, "person", person_id, "created", f"Created person: {data.name}")
        return self.get_by_id(person_id)

    def get_by_id(self, person_id: int, *, session: Optional[Any] = None) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            doc = db.people.find_one({"id": person_id}, session=session)
            if not doc:
                raise NotFoundException(f"Person with ID {person_id} not found")
            summary = mongo_get_person_financial_summary(db, person_id, session=session)
            return self._mongo_to_api(doc, summary)

        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
            if not row:
                raise NotFoundException(f"Person with ID {person_id} not found")
            summary = get_person_financial_summary(conn, person_id)
            row.update(summary)
            row["is_archived"] = bool(row["is_archived"])
            return row

    def list_all(self, query: Optional[str] = None, include_archived: bool = False) -> List[Dict[str, Any]]:
        if self._use_mongo():
            db = get_mongo_db()
            flt: Dict[str, Any] = {}
            if not include_archived:
                flt["isArchived"] = False
            if query:
                pat = {"$regex": re.escape(query.strip()), "$options": "i"}
                flt["$or"] = [
                    {"name": pat},
                    {"phone": pat},
                    {"company": pat},
                    {"village": pat},
                    {"rationCardNo": pat},
                    {"khataNo": pat},
                ]
            people_docs = list(db.people.find(flt).sort("name", 1))
            if not people_docs:
                return []

            person_ids = [d["id"] for d in people_docs]
            cancelled = ["Cancelled", "Cancelled / Rejected"]
            completed = ["Completed", "Completed / Delivered"]

            work_map: Dict[int, Dict[str, Any]] = {
                r["_id"]: r
                for r in db.work.aggregate(
                    [
                        {"$match": {"personId": {"$in": person_ids}, "isArchived": False}},
                        {
                            "$group": {
                                "_id": "$personId",
                                "work_count": {"$sum": 1},
                                "total_agreed": {
                                    "$sum": {"$cond": [{"$not": [{"$in": ["$status", cancelled]}]}, "$agreedAmount", 0]}
                                },
                                "completed_work_count": {
                                    "$sum": {"$cond": [{"$in": ["$status", completed]}, 1, 0]}
                                },
                                "active_work_count": {
                                    "$sum": {
                                        "$cond": [{"$not": [{"$in": ["$status", completed + cancelled]}]}, 1, 0]
                                    }
                                },
                            }
                        },
                    ]
                )
            }

            pay_map: Dict[int, Dict[str, Any]] = {
                r["_id"]: r
                for r in db.payments.aggregate(
                    [
                        {"$match": {"personId": {"$in": person_ids}}},
                        {
                            "$group": {
                                "_id": "$personId",
                                "total_received": {
                                    "$sum": {
                                        "$cond": [
                                            {
                                                "$and": [
                                                    {"$eq": ["$paymentStatus", "received"]},
                                                    {"$ne": ["$paymentMethodLower", "udhar"]},
                                                ]
                                            },
                                            "$amount",
                                            0,
                                        ]
                                    }
                                },
                                "direct_udhar": {
                                    "$sum": {
                                        "$cond": [
                                            {
                                                "$and": [
                                                    {"$eq": ["$paymentMethodLower", "udhar"]},
                                                    {"$eq": ["$workId", None]},
                                                ]
                                            },
                                            "$amount",
                                            0,
                                        ]
                                    }
                                },
                                "direct_received": {
                                    "$sum": {
                                        "$cond": [
                                            {
                                                "$and": [
                                                    {"$eq": ["$paymentStatus", "received"]},
                                                    {"$ne": ["$paymentMethodLower", "udhar"]},
                                                    {"$eq": ["$workId", None]},
                                                ]
                                            },
                                            "$amount",
                                            0,
                                        ]
                                    }
                                },
                                "last_payment_date": {"$max": "$paymentDate"},
                            }
                        },
                    ]
                )
            }

            results = []
            for d in people_docs:
                pid = d["id"]
                w_row = work_map.get(pid, {})
                p_row = pay_map.get(pid, {})
                work_agreed = int(w_row.get("total_agreed") or 0)
                total_received = int(p_row.get("total_received") or 0)
                direct_udhar = int(p_row.get("direct_udhar") or 0)
                direct_received = int(p_row.get("direct_received") or 0)
                total_agreed = work_agreed + direct_udhar + direct_received
                work_pending = max(0, work_agreed - (total_received - direct_received))
                summary = {
                    "work_count": int(w_row.get("work_count") or 0),
                    "active_work_count": int(w_row.get("active_work_count") or 0),
                    "completed_work_count": int(w_row.get("completed_work_count") or 0),
                    "total_agreed": total_agreed,
                    "total_received": total_received,
                    "total_pending": work_pending + direct_udhar,
                    "last_payment_date": p_row.get("last_payment_date"),
                }
                results.append(self._mongo_to_api(d, summary))
            return results

        with get_db(self.db_path) as conn:
            sql = "SELECT * FROM people WHERE 1=1"
            params: List[Any] = []
            if not include_archived:
                sql += " AND is_archived = 0"
            if query:
                sql += " AND (name LIKE ? OR phone LIKE ? OR company LIKE ? OR village LIKE ? OR ration_card_no LIKE ? OR khata_no LIKE ?)"
                like_term = f"%{query.strip()}%"
                params.extend([like_term, like_term, like_term, like_term, like_term, like_term])
            sql += " ORDER BY name ASC"
            rows = conn.execute(sql, params).fetchall()
            results = []
            for r in rows:
                summary = get_person_financial_summary(conn, r["id"])
                r.update(summary)
                r["is_archived"] = bool(r["is_archived"])
                results.append(r)
            return results

    def update(self, person_id: int, data: PersonUpdate) -> Dict[str, Any]:
        existing = self.get_by_id(person_id)
        update_dict = data.model_dump(exclude_unset=True)
        if not update_dict:
            return existing

        if self._use_mongo():
            field_map = {
                "name": "name",
                "phone": "phone",
                "email": "email",
                "company": "company",
                "address": "address",
                "notes": "notes",
                "tags": "tags",
                "village": "village",
                "aadhaar_last4": "aadhaarLast4",
                "ration_card_no": "rationCardNo",
                "khata_no": "khataNo",
                "citizen_type": "citizenType",
                "is_archived": "isArchived",
            }
            set_fields = {
                field_map[k]: (bool(v) if k == "is_archived" else v)
                for k, v in update_dict.items()
                if k in field_map
            }
            set_fields["updatedAt"] = datetime.now(timezone.utc)
            db = get_mongo_db()

            with mongo_transaction() as session:
                db.people.update_one({"id": person_id}, {"$set": set_fields}, session=session)
                if any(k in update_dict for k in ("name", "phone", "village")):
                    new_snap = {
                        "name": update_dict.get("name", existing["name"]),
                        "phone": update_dict.get("phone", existing.get("phone")),
                        "village": update_dict.get("village", existing.get("village", "")),
                    }
                    db.work.update_many(
                        {"personId": person_id},
                        {"$set": {"personSnapshot": new_snap}},
                        session=session,
                    )
                    if "name" in update_dict:
                        db.payments.update_many(
                            {"personId": person_id},
                            {"$set": {"personName": update_dict["name"]}},
                            session=session,
                        )
                mongo_log_activity(db, "person", person_id, "updated", f"Updated person: {existing['name']}", session=session)

            return self.get_by_id(person_id)

        updates = []
        params = []
        for key, val in update_dict.items():
            updates.append(f"{key} = ?")
            params.append((1 if val else 0) if key == "is_archived" else val)
        updates.append("updated_at = ?")
        params.extend([now_utc_iso(), person_id])

        with get_db(self.db_path) as conn:
            conn.execute(f"UPDATE people SET {', '.join(updates)} WHERE id = ?", params)
            log_activity(conn, "person", person_id, "updated", f"Updated person: {existing['name']}")

        return self.get_by_id(person_id)

    def delete(self, person_id: int, cascade: bool = False) -> None:
        """Deletes or archives a person. If cascade=True, hard-deletes linked payments and work as well."""
        existing = self.get_by_id(person_id)
        if self._use_mongo():
            db = get_mongo_db()
            with mongo_transaction() as session:
                w_count = db.work.count_documents({"personId": person_id}, session=session)
                p_count = db.payments.count_documents({"personId": person_id}, session=session)
                if cascade:
                    work_ids = [w["id"] for w in db.work.find({"personId": person_id}, {"id": 1}, session=session)]
                    if work_ids:
                        db.expenses.update_many(
                            {"workId": {"$in": work_ids}},
                            {"$set": {"workId": None, "workTitle": None}},
                            session=session,
                        )
                    db.payments.delete_many({"personId": person_id}, session=session)
                    db.work.delete_many({"personId": person_id}, session=session)
                    db.people.delete_one({"id": person_id}, session=session)
                    mongo_log_activity(
                        db,
                        "person",
                        person_id,
                        "deleted",
                        f"Hard deleted person and all linked records: {existing['name']}",
                        session=session,
                    )
                elif w_count > 0 or p_count > 0:
                    db.people.update_one(
                        {"id": person_id},
                        {"$set": {"isArchived": True, "updatedAt": datetime.now(timezone.utc)}},
                        session=session,
                    )
                    mongo_log_activity(
                        db,
                        "person",
                        person_id,
                        "archived",
                        f"Archived person {existing['name']} because {w_count} work and {p_count} payments are linked.",
                        session=session,
                    )
                else:
                    db.people.delete_one({"id": person_id}, session=session)
                    mongo_log_activity(
                        db, "person", person_id, "deleted", f"Hard deleted person: {existing['name']}", session=session
                    )
            return

        with get_db(self.db_path) as conn:
            w_count = conn.execute("SELECT COUNT(*) AS c FROM work WHERE person_id = ?", (person_id,)).fetchone()["c"]
            p_count = conn.execute("SELECT COUNT(*) AS c FROM payments WHERE person_id = ?", (person_id,)).fetchone()["c"]
            if cascade:
                conn.execute("DELETE FROM payments WHERE person_id = ?", (person_id,))
                conn.execute("DELETE FROM work WHERE person_id = ?", (person_id,))
                conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
                log_activity(conn, "person", person_id, "deleted", f"Hard deleted person and all linked records: {existing['name']}")
            elif w_count > 0 or p_count > 0:
                conn.execute("UPDATE people SET is_archived = 1, updated_at = ? WHERE id = ?", (now_utc_iso(), person_id))
                log_activity(conn, "person", person_id, "archived", f"Archived person {existing['name']} because {w_count} work and {p_count} payments are linked.")
            else:
                conn.execute("DELETE FROM people WHERE id = ?", (person_id,))
                log_activity(conn, "person", person_id, "deleted", f"Hard deleted person: {existing['name']}")

    def get_full_detail(self, person_id: int) -> Dict[str, Any]:
        """Returns person details along with full work history and payment history."""
        person = self.get_by_id(person_id)
        if self._use_mongo():
            db = get_mongo_db()
            work_docs = list(db.work.find({"personId": person_id}).sort("createdAt", -1))
            pay_by_work = {
                r["_id"]: int(r["received_amount"])
                for r in db.payments.aggregate(
                    [
                        {
                            "$match": {
                                "personId": person_id,
                                "workId": {"$ne": None},
                                "paymentStatus": "received",
                                "paymentMethodLower": {"$ne": "udhar"},
                            }
                        },
                        {"$group": {"_id": "$workId", "received_amount": {"$sum": "$amount"}}},
                    ]
                )
            }
            work_items = []
            for w in work_docs:
                rec = pay_by_work.get(w["id"], 0)
                agreed = int(w.get("agreedAmount", 0))
                work_items.append(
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
                        "received_amount": rec,
                        "pending_amount": max(0, agreed - rec),
                    }
                )

            pay_docs = list(db.payments.find({"personId": person_id}).sort([("paymentDate", -1), ("paymentTime", -1)]))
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
                    "work_title": p.get("workTitle"),
                }
                for p in pay_docs
            ]

            person["work_history"] = work_items
            person["payment_history"] = payments
            return person

        with get_db(self.db_path) as conn:
            work_items = conn.execute(
                """
                SELECT w.*, 
                    COALESCE(SUM(CASE WHEN p.payment_status = 'received' AND LOWER(p.payment_method) != 'udhar' THEN p.amount ELSE 0 END), 0) AS received_amount
                FROM work w
                LEFT JOIN payments p ON p.work_id = w.id
                WHERE w.person_id = ?
                GROUP BY w.id
                ORDER BY w.created_at DESC
                """,
                (person_id,),
            ).fetchall()
            for w in work_items:
                w["pending_amount"] = max(0, w["agreed_amount"] - w["received_amount"])

            payments = conn.execute(
                """
                SELECT p.*, w.title AS work_title
                FROM payments p
                LEFT JOIN work w ON p.work_id = w.id
                WHERE p.person_id = ?
                ORDER BY p.payment_date DESC, p.payment_time DESC
                """,
                (person_id,),
            ).fetchall()

            person["work_history"] = work_items
            person["payment_history"] = payments
            return person
