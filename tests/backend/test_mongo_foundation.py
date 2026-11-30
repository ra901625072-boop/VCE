"""Milestone 1 tests: MongoDB foundation, schema/indexes, query helpers, and auth enforcement."""
from datetime import datetime, timezone
from typing import Any, Dict, List
from bson import ObjectId
from fastapi.testclient import TestClient
from pymongo.errors import DuplicateKeyError

from backend.core.config import Settings, settings
from backend.database.models import MongoDoc, doc_to_api, format_utc_iso, to_utc_datetime
from backend.database.mongo_schema import (
    COLLECTION_VALIDATORS,
    DEFAULT_APP_SETTINGS,
    DEFAULT_EXPENSE_CATEGORIES,
    DEFAULT_PAYMENT_METHODS,
    DEFAULT_PORTAL_WALLETS,
    DEFAULT_WORK_CATEGORIES,
    DEFAULT_WORK_STATUSES,
    SEQUENCE_COLLECTIONS,
    build_collection_indexes,
    init_mongo,
)
from backend.database.queries import (
    mongo_get_person_financial_summary,
    mongo_get_work_with_balances,
    mongo_log_activity,
    next_seq_id,
)


class _InMemoryCollection:
    """Minimal PyMongo-compatible in-memory collection for unit-testing init_mongo & helpers."""

    def __init__(self, name: str):
        self.name = name
        self.docs: List[Dict[str, Any]] = []
        self.indexes: List[Any] = []

    @staticmethod
    def _matches(doc: Dict[str, Any], query: Dict[str, Any]) -> bool:
        for k, v in query.items():
            if doc.get(k) != v:
                return False
        return True

    def find_one(self, query: Dict[str, Any], projection: Dict[str, int] = None, session=None):
        for doc in self.docs:
            if self._matches(doc, query):
                return dict(doc)
        return None

    def insert_one(self, doc: Dict[str, Any], session=None):
        stored = dict(doc)
        stored.setdefault("_id", ObjectId())
        for existing in self.docs:
            if existing.get("_id") == stored["_id"]:
                raise DuplicateKeyError("Duplicate _id")
            if "id" in stored and existing.get("id") == stored["id"]:
                raise DuplicateKeyError("Duplicate id")
        self.docs.append(stored)
        return stored["_id"]

    def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False, session=None):
        target = None
        for doc in self.docs:
            if self._matches(doc, query):
                target = doc
                break
        if target is None:
            if not upsert:
                return
            target = dict(query)
            if "$setOnInsert" in update:
                target.update(update["$setOnInsert"])
            if "$set" in update:
                target.update(update["$set"])
            self.docs.append(target)
        else:
            if "$set" in update:
                target.update(update["$set"])

    def find_one_and_update(
        self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False, return_document=None, session=None
    ):
        target = None
        for doc in self.docs:
            if self._matches(doc, query):
                target = doc
                break
        if target is None:
            if not upsert:
                return None
            target = dict(query)
            target["seq"] = 0
            self.docs.append(target)
        for k, inc_val in update.get("$inc", {}).items():
            target[k] = target.get(k, 0) + inc_val
        return dict(target)

    def create_indexes(self, indexes):
        self.indexes.extend(indexes)

    def aggregate(self, pipeline, session=None):
        raise NotImplementedError("Use explicit mock in aggregation tests")


class _InMemoryMongoDB:
    """Minimal PyMongo Database double for testing init_mongo() idempotency."""

    def __init__(self):
        self.collections: Dict[str, _InMemoryCollection] = {}
        self.validators: Dict[str, Dict[str, Any]] = {}

    def __getitem__(self, name: str) -> _InMemoryCollection:
        if name not in self.collections:
            self.collections[name] = _InMemoryCollection(name)
        return self.collections[name]

    def __getattr__(self, name: str) -> _InMemoryCollection:
        return self[name]

    def list_collection_names(self) -> List[str]:
        return list(self.collections.keys())

    def create_collection(self, name: str, **kwargs):
        col = self[name]
        if "validator" in kwargs:
            self.validators[name] = kwargs["validator"]
        return col

    def command(self, cmd: Dict[str, Any]):
        if "collMod" in cmd:
            self.validators[cmd["collMod"]] = cmd["validator"]
        return {"ok": 1}


def test_settings_backend_resolution():
    s_default = Settings(DATABASE_URL=None, MONGODB_URI=None, DB_BACKEND="auto")
    assert s_default.active_db_backend == "sqlite"
    assert s_default.MONGODB_MAX_POOL_SIZE == 10
    assert s_default.REQUIRE_AUTH is True

    s_pg = Settings(DATABASE_URL="postgresql://user:pw@host:5432/db", MONGODB_URI=None, DB_BACKEND="auto")
    assert s_pg.active_db_backend == "postgres"

    s_mongo = Settings(
        DATABASE_URL="postgresql://user:pw@host:5432/db",
        MONGODB_URI="mongodb+srv://user:pw@cluster.mongodb.net/vce",
        DB_BACKEND="auto",
    )
    assert s_mongo.active_db_backend == "mongodb"

    s_forced = Settings(MONGODB_URI="mongodb+srv://u:p@c/vce", DB_BACKEND="sqlite")
    assert s_forced.active_db_backend == "sqlite"


def test_models_and_serialization():
    oid = ObjectId()
    doc = MongoDoc(_id=str(oid), id=42)
    assert doc.mongo_id == oid
    assert doc.id == 42

    dt = to_utc_datetime("2026-09-20 10:30:00")
    assert dt.tzinfo == timezone.utc
    assert format_utc_iso(dt) == "2026-09-20 10:30:00"

    api_row = doc_to_api({"_id": oid, "id": 42, "createdAt": datetime(2026, 9, 20, 10, 30, 0)})
    assert "_id" not in api_row
    assert api_row["id"] == 42
    assert api_row["createdAt"] == "2026-09-20 10:30:00"


def test_schema_validators_and_index_plan():
    indexes = build_collection_indexes()
    for col in SEQUENCE_COLLECTIONS:
        assert col in indexes
        uidx = [idx for idx in indexes[col] if idx.document["name"] == f"uidx_{col}_id"]
        assert len(uidx) == 1
        assert uidx[0].document["unique"] is True

    work_idx_names = {idx.document["name"] for idx in indexes["work"]}
    assert {"uidx_work_id", "idx_work_active_created", "idx_work_person_active", "idx_work_status_deadline", "idx_work_token_partial"} <= work_idx_names

    assert "payments" in COLLECTION_VALIDATORS
    assert "work" in COLLECTION_VALIDATORS
    assert "portal_wallets" in COLLECTION_VALIDATORS


def test_init_mongo_idempotent_seeding():
    fake_db = _InMemoryMongoDB()
    init_mongo(fake_db)
    init_mongo(fake_db)  # Second run must not duplicate rows or advance counters

    assert len(fake_db["counters"].docs) == len(SEQUENCE_COLLECTIONS)
    assert len(fake_db["users"].docs) == 1
    assert fake_db["users"].docs[0]["usernameLower"] == settings.DEFAULT_OPERATOR_ID.lower()
    assert len(fake_db["payment_methods"].docs) == len(DEFAULT_PAYMENT_METHODS)
    assert len(fake_db["work_statuses"].docs) == len(DEFAULT_WORK_STATUSES)
    assert len(fake_db["work_categories"].docs) == len(DEFAULT_WORK_CATEGORIES)
    assert len(fake_db["expense_categories"].docs) == len(DEFAULT_EXPENSE_CATEGORIES)
    assert len(fake_db["portal_wallets"].docs) == len(DEFAULT_PORTAL_WALLETS)
    assert len(fake_db["panchayat_profile"].docs) == 1
    assert fake_db["panchayat_profile"].docs[0]["_id"] == "default"
    assert len(fake_db["settings"].docs) == len(DEFAULT_APP_SETTINGS)

    users_counter = fake_db["counters"].find_one({"_id": "users"})
    assert users_counter["seq"] == 1


def test_mongo_query_helpers_with_mock_db():
    fake_db = _InMemoryMongoDB()
    init_mongo(fake_db)

    seq1 = next_seq_id(fake_db, "work")
    seq2 = next_seq_id(fake_db, "work")
    assert (seq1, seq2) == (1, 2)

    act_id = mongo_log_activity(fake_db, "work", 2, "created", "Created test application")
    assert act_id == 1
    assert fake_db["activity_log"].docs[0]["workId"] == 2

    # Mock aggregate responses for mongo_get_work_with_balances & mongo_get_person_financial_summary
    fake_db["work"].insert_one({
        "id": 2,
        "personId": 10,
        "personSnapshot": {"name": "Ramesh Patel", "phone": "99999", "village": "Pali"},
        "title": "7/12 Extract",
        "agreedAmount": 2500,
        "status": "In Progress",
        "createdAt": datetime(2026, 9, 20, 10, 0, 0, tzinfo=timezone.utc),
        "updatedAt": datetime(2026, 9, 20, 10, 0, 0, tzinfo=timezone.utc),
    })

    fake_db["payments"].aggregate = lambda pipeline, session=None: [{"received_amount": 1500, "udhar_payments_amount": 0}]
    w = mongo_get_work_with_balances(fake_db, 2)
    assert w["received_amount"] == 1500
    assert w["pending_amount"] == 1000
    assert w["person_name"] == "Ramesh Patel"

    fake_db["work"].aggregate = lambda pipeline, session=None: [
        {"work_count": 1, "total_agreed": 2500, "completed_work_count": 0, "active_work_count": 1}
    ]
    fake_db["payments"].aggregate = lambda pipeline, session=None: [
        {"total_received": 2000, "direct_udhar": 500, "direct_received": 500, "last_payment_date": "2026-09-20"}
    ]
    summary = mongo_get_person_financial_summary(fake_db, 10)
    assert summary["total_agreed"] == 3500
    assert summary["total_received"] == 2000
    assert summary["total_pending"] == 1500


def test_business_routes_require_auth_when_enabled(client: TestClient):
    old_flag = settings.REQUIRE_AUTH
    settings.REQUIRE_AUTH = True
    try:
        protected_paths = [
            "/api/people",
            "/api/work",
            "/api/payments",
            "/api/expenses",
            "/api/savings",
            "/api/dashboard",
            "/api/search",
            "/api/reports",
            "/api/settings/config",
            "/api/vce/wallets",
        ]
        for path in protected_paths:
            res = client.get(path)
            assert res.status_code == 401, f"Expected 401 on {path}, got {res.status_code}"

        # Public health check must remain accessible
        health = client.get("/api/health")
        assert health.status_code == 200
        h_json = health.json()
        assert h_json["status"] == "ok"
        assert h_json["db_connected"] is True
        assert isinstance(h_json["db_latency_ms"], float)

        # Login and access protected route with Bearer token
        login_res = client.post(
            "/api/auth/login",
            json={"username": settings.DEFAULT_OPERATOR_ID, "password": settings.DEFAULT_OPERATOR_PASS},
        )
        assert login_res.status_code == 200
        token = login_res.json()["access_token"]
        ok_res = client.get("/api/vce/wallets", headers={"Authorization": f"Bearer {token}"})
        assert ok_res.status_code == 200
    finally:
        settings.REQUIRE_AUTH = old_flag
