"""Service for Expense tracking and categorization."""
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from backend.core.exceptions import NotFoundException
from backend.database.connection import get_db, get_mongo_db, is_mongodb, mongo_transaction
from backend.database.models import format_utc_iso
from backend.database.queries import log_activity, mongo_log_activity, next_seq_id
from backend.schemas.expense import ExpenseCreate, ExpenseUpdate
from backend.utils.dates import now_utc_iso
from backend.utils.money import format_inr


class ExpenseService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _mongo_to_api(doc: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "id": doc["id"],
            "category_id": doc.get("categoryId"),
            "title": doc["title"],
            "description": doc.get("description"),
            "amount": int(doc["amount"]),
            "payment_method": doc.get("paymentMethod", "Cash"),
            "expense_date": doc["expenseDate"],
            "expense_time": doc["expenseTime"],
            "vendor": doc.get("vendor"),
            "work_id": doc.get("workId"),
            "receipt_ref": doc.get("receiptRef"),
            "notes": doc.get("notes"),
            "is_archived": bool(doc.get("isArchived", False)),
            "created_at": format_utc_iso(doc.get("createdAt")),
            "updated_at": format_utc_iso(doc.get("updatedAt")),
            "category_name": doc.get("categoryName"),
            "work_title": doc.get("workTitle"),
        }

    def create(self, data: ExpenseCreate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            cat_name = None
            if data.category_id is not None:
                cat = db.expense_categories.find_one({"id": data.category_id}, {"name": 1})
                cat_name = cat["name"] if cat else None
            work_title = None
            if data.work_id is not None:
                w = db.work.find_one({"id": data.work_id}, {"title": 1})
                work_title = w["title"] if w else None

            expense_id = next_seq_id(db, "expenses")
            with mongo_transaction() as session:
                db.expenses.insert_one(
                    {
                        "id": expense_id,
                        "categoryId": data.category_id,
                        "categoryName": cat_name,
                        "workId": data.work_id,
                        "workTitle": work_title,
                        "title": data.title.strip(),
                        "description": data.description,
                        "amount": data.amount,
                        "paymentMethod": data.payment_method,
                        "paymentMethodLower": data.payment_method.lower(),
                        "expenseDate": data.expense_date,
                        "expenseTime": data.expense_time,
                        "vendor": data.vendor,
                        "receiptRef": data.receipt_ref,
                        "notes": data.notes,
                        "isArchived": False,
                        "createdAt": now,
                        "updatedAt": now,
                    },
                    session=session,
                )
                mongo_log_activity(
                    db,
                    "expense",
                    expense_id,
                    "created",
                    f"Added expense '{data.title}' for {format_inr(data.amount)}",
                    work_id=data.work_id,
                    session=session,
                )
            return self.get_by_id(expense_id)

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO expenses (
                    category_id, title, description, amount, payment_method,
                    expense_date, expense_time, vendor, work_id, receipt_ref,
                    notes, is_archived, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    data.category_id,
                    data.title.strip(),
                    data.description,
                    data.amount,
                    data.payment_method,
                    data.expense_date,
                    data.expense_time,
                    data.vendor,
                    data.work_id,
                    data.receipt_ref,
                    data.notes,
                    now,
                    now,
                ),
            )
            expense_id = cur.lastrowid
            log_activity(conn, "expense", expense_id, "created", f"Added expense '{data.title}' for {format_inr(data.amount)}")

        return self.get_by_id(expense_id)

    def get_by_id(self, expense_id: int) -> Dict[str, Any]:
        if self._use_mongo():
            doc = get_mongo_db().expenses.find_one({"id": expense_id})
            if not doc:
                raise NotFoundException(f"Expense with ID {expense_id} not found")
            return self._mongo_to_api(doc)

        with get_db(self.db_path) as conn:
            row = conn.execute(
                """
                SELECT e.*, ec.name AS category_name, w.title AS work_title
                FROM expenses e
                LEFT JOIN expense_categories ec ON e.category_id = ec.id
                LEFT JOIN work w ON e.work_id = w.id
                WHERE e.id = ?
                """,
                (expense_id,),
            ).fetchone()
            if not row:
                raise NotFoundException(f"Expense with ID {expense_id} not found")
            row["is_archived"] = bool(row["is_archived"])
            return row

    def list_all(
        self,
        category_id: Optional[int] = None,
        payment_method: Optional[str] = None,
        vendor: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
        min_amount: Optional[int] = None,
        max_amount: Optional[int] = None,
        query: Optional[str] = None,
        include_archived: bool = False,
    ) -> List[Dict[str, Any]]:
        if self._use_mongo():
            flt: Dict[str, Any] = {}
            if not include_archived:
                flt["isArchived"] = False
            if category_id:
                flt["categoryId"] = category_id
            if payment_method:
                flt["paymentMethodLower"] = payment_method.lower()
            if vendor:
                flt["vendor"] = {"$regex": re.escape(vendor.strip()), "$options": "i"}
            if date_from or date_to:
                date_rng: Dict[str, Any] = {}
                if date_from:
                    date_rng["$gte"] = date_from
                if date_to:
                    date_rng["$lte"] = date_to
                flt["expenseDate"] = date_rng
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
                    {"title": pat},
                    {"description": pat},
                    {"vendor": pat},
                    {"categoryName": pat},
                ]
            docs = get_mongo_db().expenses.find(flt).sort([("expenseDate", -1), ("expenseTime", -1)])
            return [self._mongo_to_api(d) for d in docs]

        with get_db(self.db_path) as conn:
            sql = """
            SELECT e.*, ec.name AS category_name, w.title AS work_title
            FROM expenses e
            LEFT JOIN expense_categories ec ON e.category_id = ec.id
            LEFT JOIN work w ON e.work_id = w.id
            WHERE 1=1
            """
            params: List[Any] = []

            if not include_archived:
                sql += " AND e.is_archived = 0"
            if category_id:
                sql += " AND e.category_id = ?"
                params.append(category_id)
            if payment_method:
                sql += " AND LOWER(e.payment_method) = LOWER(?)"
                params.append(payment_method)
            if vendor:
                sql += " AND e.vendor LIKE ?"
                params.append(f"%{vendor.strip()}%")
            if date_from:
                sql += " AND e.expense_date >= ?"
                params.append(date_from)
            if date_to:
                sql += " AND e.expense_date <= ?"
                params.append(date_to)
            if min_amount is not None:
                sql += " AND e.amount >= ?"
                params.append(min_amount)
            if max_amount is not None:
                sql += " AND e.amount <= ?"
                params.append(max_amount)
            if query:
                sql += " AND (e.title LIKE ? OR e.description LIKE ? OR e.vendor LIKE ? OR ec.name LIKE ?)"
                like_term = f"%{query.strip()}%"
                params.extend([like_term, like_term, like_term, like_term])

            sql += " ORDER BY e.expense_date DESC, e.expense_time DESC"
            rows = conn.execute(sql, params).fetchall()
            for r in rows:
                r["is_archived"] = bool(r["is_archived"])
            return rows

    def update(self, expense_id: int, data: ExpenseUpdate) -> Dict[str, Any]:
        existing = self.get_by_id(expense_id)
        update_dict = data.model_dump(exclude_unset=True)
        if not update_dict:
            return existing

        if self._use_mongo():
            field_map = {
                "category_id": "categoryId",
                "title": "title",
                "description": "description",
                "amount": "amount",
                "payment_method": "paymentMethod",
                "expense_date": "expenseDate",
                "expense_time": "expenseTime",
                "vendor": "vendor",
                "work_id": "workId",
                "receipt_ref": "receiptRef",
                "notes": "notes",
                "is_archived": "isArchived",
            }
            db = get_mongo_db()
            set_fields: Dict[str, Any] = {}
            for k, v in update_dict.items():
                if k in field_map:
                    set_fields[field_map[k]] = bool(v) if k == "is_archived" else v
            if "payment_method" in update_dict and update_dict["payment_method"]:
                set_fields["paymentMethodLower"] = update_dict["payment_method"].lower()
            if "category_id" in update_dict:
                cat = db.expense_categories.find_one({"id": update_dict["category_id"]}, {"name": 1}) if update_dict["category_id"] else None
                set_fields["categoryName"] = cat["name"] if cat else None
            if "work_id" in update_dict:
                w = db.work.find_one({"id": update_dict["work_id"]}, {"title": 1}) if update_dict["work_id"] else None
                set_fields["workTitle"] = w["title"] if w else None
            set_fields["updatedAt"] = datetime.now(timezone.utc)

            with mongo_transaction() as session:
                db.expenses.update_one({"id": expense_id}, {"$set": set_fields}, session=session)
                mongo_log_activity(
                    db,
                    "expense",
                    expense_id,
                    "updated",
                    f"Updated expense '{existing['title']}'",
                    work_id=set_fields.get("workId", existing.get("work_id")),
                    session=session,
                )
            return self.get_by_id(expense_id)

        updates = []
        params = []
        now = now_utc_iso()
        for key, val in update_dict.items():
            updates.append(f"{key} = ?")
            params.append((1 if val else 0) if key == "is_archived" else val)

        updates.append("updated_at = ?")
        params.extend([now, expense_id])

        with get_db(self.db_path) as conn:
            conn.execute(f"UPDATE expenses SET {', '.join(updates)} WHERE id = ?", params)
            log_activity(conn, "expense", expense_id, "updated", f"Updated expense '{existing['title']}'")

        return self.get_by_id(expense_id)

    def delete(self, expense_id: int) -> None:
        existing = self.get_by_id(expense_id)
        if self._use_mongo():
            db = get_mongo_db()
            with mongo_transaction() as session:
                db.expenses.delete_one({"id": expense_id}, session=session)
                mongo_log_activity(
                    db,
                    "expense",
                    expense_id,
                    "deleted",
                    f"Deleted expense '{existing['title']}' for {format_inr(existing['amount'])}",
                    work_id=existing.get("work_id"),
                    session=session,
                )
            return

        with get_db(self.db_path) as conn:
            conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
            log_activity(
                conn,
                "expense",
                expense_id,
                "deleted",
                f"Deleted expense '{existing['title']}' for {format_inr(existing['amount'])}",
            )
