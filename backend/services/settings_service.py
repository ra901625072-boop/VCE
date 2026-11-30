"""Service for managing categories, payment methods, work statuses, and settings."""
from datetime import datetime, timezone
from typing import Any, Dict, List
from backend.database.connection import get_db, get_mongo_db, is_mongodb
from backend.database.models import format_utc_iso
from backend.database.queries import next_seq_id
from backend.utils.dates import now_utc_iso


class SettingsService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    # Work Categories
    def list_work_categories(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            db = get_mongo_db()
            docs = db.work_categories.find({}).sort("name", 1)
            return [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "is_default": bool(d.get("isDefault", False)),
                    "created_at": format_utc_iso(d.get("createdAt")),
                }
                for d in docs
            ]
        with get_db(self.db_path) as conn:
            return conn.execute("SELECT * FROM work_categories ORDER BY name ASC").fetchall()

    def add_work_category(self, name: str) -> Dict[str, Any]:
        clean = name.strip()
        if self._use_mongo():
            db = get_mongo_db()
            seq_id = next_seq_id(db, "work_categories")
            db.work_categories.insert_one(
                {"id": seq_id, "name": clean, "isDefault": False, "createdAt": datetime.now(timezone.utc)}
            )
            return {"id": seq_id, "name": clean, "is_default": False}
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO work_categories (name, is_default, created_at) VALUES (?, 0, ?)",
                (clean, now_utc_iso()),
            )
            return {"id": cur.lastrowid, "name": clean, "is_default": False}

    def delete_work_category(self, cat_id: int) -> None:
        if self._use_mongo():
            get_mongo_db().work_categories.delete_one({"id": cat_id, "isDefault": False})
            return
        with get_db(self.db_path) as conn:
            conn.execute("DELETE FROM work_categories WHERE id = ? AND is_default = 0", (cat_id,))

    # Expense Categories
    def list_expense_categories(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            db = get_mongo_db()
            docs = db.expense_categories.find({}).sort("name", 1)
            return [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "is_default": bool(d.get("isDefault", False)),
                    "created_at": format_utc_iso(d.get("createdAt")),
                }
                for d in docs
            ]
        with get_db(self.db_path) as conn:
            return conn.execute("SELECT * FROM expense_categories ORDER BY name ASC").fetchall()

    def add_expense_category(self, name: str) -> Dict[str, Any]:
        clean = name.strip()
        if self._use_mongo():
            db = get_mongo_db()
            seq_id = next_seq_id(db, "expense_categories")
            db.expense_categories.insert_one(
                {"id": seq_id, "name": clean, "isDefault": False, "createdAt": datetime.now(timezone.utc)}
            )
            return {"id": seq_id, "name": clean, "is_default": False}
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO expense_categories (name, is_default, created_at) VALUES (?, 0, ?)",
                (clean, now_utc_iso()),
            )
            return {"id": cur.lastrowid, "name": clean, "is_default": False}

    def delete_expense_category(self, cat_id: int) -> None:
        if self._use_mongo():
            get_mongo_db().expense_categories.delete_one({"id": cat_id, "isDefault": False})
            return
        with get_db(self.db_path) as conn:
            conn.execute("DELETE FROM expense_categories WHERE id = ? AND is_default = 0", (cat_id,))

    # Payment Methods
    def list_payment_methods(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            db = get_mongo_db()
            docs = db.payment_methods.find({}).sort("id", 1)
            return [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "is_system": bool(d.get("isSystem", False)),
                    "is_default": bool(d.get("isDefault", False)),
                }
                for d in docs
            ]
        with get_db(self.db_path) as conn:
            return conn.execute("SELECT * FROM payment_methods ORDER BY id ASC").fetchall()

    def add_payment_method(self, name: str) -> Dict[str, Any]:
        clean = name.strip()
        if self._use_mongo():
            db = get_mongo_db()
            seq_id = next_seq_id(db, "payment_methods")
            db.payment_methods.insert_one(
                {"id": seq_id, "name": clean, "isSystem": False, "isDefault": False}
            )
            return {"id": seq_id, "name": clean, "is_system": False, "is_default": False}
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO payment_methods (name, is_system, is_default) VALUES (?, 0, 0)",
                (clean,),
            )
            return {"id": cur.lastrowid, "name": clean, "is_system": False, "is_default": False}

    def delete_payment_method(self, method_id: int) -> None:
        if self._use_mongo():
            get_mongo_db().payment_methods.delete_one({"id": method_id, "isSystem": False})
            return
        with get_db(self.db_path) as conn:
            conn.execute("DELETE FROM payment_methods WHERE id = ? AND is_system = 0", (method_id,))

    # Work Statuses
    def list_work_statuses(self) -> List[Dict[str, Any]]:
        if self._use_mongo():
            db = get_mongo_db()
            docs = db.work_statuses.find({}).sort("sortOrder", 1)
            return [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "color": d.get("color", "#64748b"),
                    "sort_order": int(d.get("sortOrder", 0)),
                    "is_default": bool(d.get("isDefault", False)),
                }
                for d in docs
            ]
        with get_db(self.db_path) as conn:
            return conn.execute("SELECT * FROM work_statuses ORDER BY sort_order ASC").fetchall()

    def add_work_status(self, name: str, color: str = "#3b82f6", sort_order: int = 0) -> Dict[str, Any]:
        clean = name.strip()
        if self._use_mongo():
            db = get_mongo_db()
            seq_id = next_seq_id(db, "work_statuses")
            db.work_statuses.insert_one(
                {"id": seq_id, "name": clean, "color": color, "sortOrder": sort_order, "isDefault": False}
            )
            return {"id": seq_id, "name": clean, "color": color, "sort_order": sort_order, "is_default": False}
        with get_db(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO work_statuses (name, color, sort_order, is_default) VALUES (?, ?, ?, 0)",
                (clean, color, sort_order),
            )
            return {"id": cur.lastrowid, "name": clean, "color": color, "sort_order": sort_order, "is_default": False}

    # App Settings
    def get_all_settings(self) -> Dict[str, str]:
        if self._use_mongo():
            docs = get_mongo_db().settings.find({})
            return {d["key"]: d["value"] for d in docs}
        with get_db(self.db_path) as conn:
            rows = conn.execute("SELECT key, value FROM settings").fetchall()
            return {r["key"]: r["value"] for r in rows}

    def update_setting(self, key: str, value: str) -> None:
        if self._use_mongo():
            get_mongo_db().settings.update_one(
                {"_id": key},
                {"$set": {"key": key, "value": value, "updatedAt": datetime.now(timezone.utc)}},
                upsert=True,
            )
            return
        with get_db(self.db_path) as conn:
            conn.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (key, value, now_utc_iso()),
            )
