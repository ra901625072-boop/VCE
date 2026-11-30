"""Service for Savings tracking."""
from datetime import datetime, timezone
from typing import Any, Dict, List
from backend.core.exceptions import NotFoundException
from backend.database.connection import get_db, get_mongo_db, is_mongodb, mongo_transaction
from backend.database.models import format_utc_iso
from backend.database.queries import log_activity, mongo_log_activity, next_seq_id
from backend.schemas.savings import SavingsCreate, SavingsUpdate
from backend.utils.dates import now_utc_iso


class SavingsService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _format_row(doc: Dict[str, Any], *, from_mongo: bool = False) -> Dict[str, Any]:
        if from_mongo:
            target = int(doc.get("targetAmount", 0))
            saved = int(doc.get("savedAmount", 0))
            out = {
                "id": doc["id"],
                "title": doc["title"],
                "target_amount": target,
                "saved_amount": saved,
                "target_date": doc.get("targetDate"),
                "notes": doc.get("notes"),
                "created_at": format_utc_iso(doc.get("createdAt")),
                "updated_at": format_utc_iso(doc.get("updatedAt")),
            }
        else:
            out = dict(doc)
            target = out["target_amount"]
            saved = out["saved_amount"]

        pct = round((saved / target * 100), 1) if target > 0 else 100.0
        out["progress_percentage"] = min(pct, 100.0)
        return out

    def create(self, data: SavingsCreate) -> Dict[str, Any]:
        if self._use_mongo():
            db = get_mongo_db()
            now = datetime.now(timezone.utc)
            savings_id = next_seq_id(db, "savings")
            with mongo_transaction() as session:
                db.savings.insert_one(
                    {
                        "id": savings_id,
                        "title": data.title.strip(),
                        "targetAmount": data.target_amount,
                        "savedAmount": data.saved_amount,
                        "targetDate": data.target_date,
                        "notes": data.notes,
                        "createdAt": now,
                        "updatedAt": now,
                    },
                    session=session,
                )
                mongo_log_activity(
                    db, "savings", savings_id, "created", f"Created savings goal: {data.title}", session=session
                )
            return self.get_by_id(savings_id)

        now = now_utc_iso()
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                """
                INSERT INTO savings (title, target_amount, saved_amount, target_date, notes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (data.title.strip(), data.target_amount, data.saved_amount, data.target_date, data.notes, now, now),
            )
            savings_id = cur.lastrowid
            log_activity(conn, "savings", savings_id, "created", f"Created savings goal: {data.title}")
        return self.get_by_id(savings_id)

    def get_by_id(self, savings_id: int) -> Dict[str, Any]:
        if self._use_mongo():
            doc = get_mongo_db().savings.find_one({"id": savings_id})
            if not doc:
                raise NotFoundException(f"Savings goal with ID {savings_id} not found")
            return self._format_row(doc, from_mongo=True)

        with get_db(self.db_path) as conn:
            row = conn.execute("SELECT * FROM savings WHERE id = ?", (savings_id,)).fetchone()
            if not row:
                raise NotFoundException(f"Savings goal with ID {savings_id} not found")
            return self._format_row(row)

    def list_all(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            docs = get_mongo_db().savings.find({}).sort("createdAt", -1)
            return [self._format_row(d, from_mongo=True) for d in docs]

        with get_db(self.db_path) as conn:
            rows = conn.execute("SELECT * FROM savings ORDER BY created_at DESC").fetchall()
            return [self._format_row(r) for r in rows]

    def update(self, savings_id: int, data: SavingsUpdate) -> Dict[str, Any]:
        existing = self.get_by_id(savings_id)
        update_dict = data.model_dump(exclude_unset=True)
        if not update_dict:
            return existing

        if self._use_mongo():
            field_map = {
                "title": "title",
                "target_amount": "targetAmount",
                "saved_amount": "savedAmount",
                "target_date": "targetDate",
                "notes": "notes",
            }
            set_fields = {field_map[k]: v for k, v in update_dict.items() if k in field_map}
            set_fields["updatedAt"] = datetime.now(timezone.utc)
            db = get_mongo_db()
            with mongo_transaction() as session:
                db.savings.update_one({"id": savings_id}, {"$set": set_fields}, session=session)
                mongo_log_activity(
                    db, "savings", savings_id, "updated", f"Updated savings goal: {existing['title']}", session=session
                )
            return self.get_by_id(savings_id)

        updates = [f"{key} = ?" for key in update_dict]
        params = list(update_dict.values())
        updates.append("updated_at = ?")
        params.extend([now_utc_iso(), savings_id])
        with get_db(self.db_path) as conn:
            conn.execute(f"UPDATE savings SET {', '.join(updates)} WHERE id = ?", params)
            log_activity(conn, "savings", savings_id, "updated", f"Updated savings goal: {existing['title']}")
        return self.get_by_id(savings_id)

    def delete(self, savings_id: int) -> None:
        self.get_by_id(savings_id)
        if self._use_mongo():
            db = get_mongo_db()
            with mongo_transaction() as session:
                db.savings.delete_one({"id": savings_id}, session=session)
                mongo_log_activity(
                    db, "savings", savings_id, "deleted", f"Deleted savings goal #{savings_id}", session=session
                )
            return

        with get_db(self.db_path) as conn:
            conn.execute("DELETE FROM savings WHERE id = ?", (savings_id,))
            log_activity(conn, "savings", savings_id, "deleted", f"Deleted savings goal #{savings_id}")
