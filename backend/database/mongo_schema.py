"""MongoDB Atlas M0 schema validators, query-driven indexes, counters, and idempotent seeders."""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pymongo import ASCENDING, DESCENDING, IndexModel
from pymongo.errors import CollectionInvalid, DuplicateKeyError, OperationFailure

from backend.core.config import settings
from backend.core.security import hash_password
from backend.database.connection import get_mongo_db
from backend.database.queries import next_seq_id

SEQUENCE_COLLECTIONS = (
    "users",
    "people",
    "work",
    "payments",
    "expenses",
    "savings",
    "activity_log",
    "portal_wallets",
    "wallet_transactions",
    "dept_work_orders",
    "panchayat_remittances",
    "rojmel_day_closes",
    "work_categories",
    "work_statuses",
    "payment_methods",
    "expense_categories",
)

DEFAULT_PAYMENT_METHODS = (
    ("Online", True, True),
    ("Cash", True, False),
    ("Udhar", True, False),
    ("UPI", False, False),
    ("Bank Transfer", False, False),
    ("Cheque", False, False),
)

DEFAULT_WORK_STATUSES = (
    ("New", "#3b82f6", 1, True),
    ("In Progress", "#f59e0b", 2, False),
    ("Pending Approval", "#8b5cf6", 3, False),
    ("Ready / Printed", "#06b6d4", 4, False),
    ("Completed / Delivered", "#10b981", 5, False),
    ("Cancelled / Rejected", "#ef4444", 6, False),
)

DEFAULT_WORK_CATEGORIES = (
    "AnyRoR Land Records (7/12 & 8-A)",
    "Digital Gujarat Certificates",
    "Farmer & iKhedut / PM-Kisan",
    "Civil Supplies & Ration Card",
    "Panchayat & Civic Services",
    "Identity & Ayushman Card",
    "Utility Bills & CSC Services",
    "State Dept Work Orders (₹20/Unit)",
    "General Digital Services",
)

DEFAULT_EXPENSE_CATEGORIES = (
    "Paper Reams (A4 / Legal)",
    "Printer Toner & Drum Refill",
    "Broadband & Internet Recharge",
    "Lamination Film & Stationery",
    "Hardware & Scanner Maintenance",
    "Electricity & Power Backup",
    "Center Hospitality & Refreshments",
    "Panchayat & Duty Travel",
    "Other Center Expenses",
)

DEFAULT_PORTAL_WALLETS = (
    ("Digital Gujarat Portal", 0, 10000),
    ("AnyRoR Land Records", 0, 10000),
    ("CSC Digital Seva", 0, 20000),
    ("Discom Electricity Float", 0, 50000),
)

DEFAULT_APP_SETTINGS = {
    "app_title": "VCE Pali — e-Gram Seva & Financial Ledger",
    "currency": "INR",
    "currency_symbol": "₹",
    "date_format": "YYYY-MM-DD",
    "accounting_mode": "cash_flow",
    "theme": "slate",
    "vce_min_govt_rate": "20.00",
    "state": "Gujarat",
}

INT_TYPE = ["int", "long"]

COLLECTION_VALIDATORS: Dict[str, Dict[str, Any]] = {
    "users": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "username", "usernameLower", "passwordHash", "salt", "isActive", "createdAt"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "username": {"bsonType": "string", "minLength": 1},
                "usernameLower": {"bsonType": "string", "minLength": 1},
                "passwordHash": {"bsonType": "string", "minLength": 1},
                "salt": {"bsonType": "string", "minLength": 1},
                "isActive": {"bsonType": "bool"},
                "createdAt": {"bsonType": "date"},
            },
        }
    },
    "people": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "name", "isArchived", "createdAt", "updatedAt"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "name": {"bsonType": "string", "minLength": 1, "maxLength": 200},
                "isArchived": {"bsonType": "bool"},
                "createdAt": {"bsonType": "date"},
                "updatedAt": {"bsonType": "date"},
            },
        }
    },
    "work": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "id",
                "personId",
                "title",
                "agreedAmount",
                "receivedAmount",
                "status",
                "portalCost",
                "panchayatShare",
                "vceCommission",
                "isArchived",
                "createdAt",
                "updatedAt",
            ],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "personId": {"bsonType": INT_TYPE, "minimum": 1},
                "title": {"bsonType": "string", "minLength": 1, "maxLength": 255},
                "agreedAmount": {"bsonType": INT_TYPE, "minimum": 0},
                "receivedAmount": {"bsonType": INT_TYPE, "minimum": 0},
                "portalCost": {"bsonType": INT_TYPE, "minimum": 0},
                "panchayatShare": {"bsonType": INT_TYPE, "minimum": 0},
                "vceCommission": {"bsonType": INT_TYPE, "minimum": 0},
                "isArchived": {"bsonType": "bool"},
                "createdAt": {"bsonType": "date"},
                "updatedAt": {"bsonType": "date"},
            },
        }
    },
    "payments": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "id",
                "personId",
                "amount",
                "paymentMethod",
                "paymentMethodLower",
                "paymentStatus",
                "paymentDate",
                "paymentTime",
                "createdAt",
                "updatedAt",
            ],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "personId": {"bsonType": INT_TYPE, "minimum": 1},
                "workId": {"bsonType": ["int", "long", "null"]},
                "amount": {"bsonType": INT_TYPE, "minimum": 1},
                "paymentMethod": {"bsonType": "string", "minLength": 1},
                "paymentMethodLower": {"bsonType": "string", "minLength": 1},
                "paymentStatus": {"bsonType": "string", "enum": ["received", "pending"]},
                "createdAt": {"bsonType": "date"},
                "updatedAt": {"bsonType": "date"},
            },
        }
    },
    "expenses": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "id",
                "title",
                "amount",
                "paymentMethod",
                "paymentMethodLower",
                "expenseDate",
                "expenseTime",
                "isArchived",
                "createdAt",
                "updatedAt",
            ],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "title": {"bsonType": "string", "minLength": 1, "maxLength": 255},
                "amount": {"bsonType": INT_TYPE, "minimum": 1},
                "isArchived": {"bsonType": "bool"},
                "createdAt": {"bsonType": "date"},
                "updatedAt": {"bsonType": "date"},
            },
        }
    },
    "portal_wallets": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "portalName", "portalNameLower", "currentBalance", "minAlertBalance", "updatedAt"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "portalName": {"bsonType": "string", "minLength": 1},
                "portalNameLower": {"bsonType": "string", "minLength": 1},
                "currentBalance": {"bsonType": INT_TYPE},
                "minAlertBalance": {"bsonType": INT_TYPE, "minimum": 0},
                "updatedAt": {"bsonType": "date"},
            },
        }
    },
    "wallet_transactions": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "id",
                "walletId",
                "transactionType",
                "paymentMethod",
                "amount",
                "balanceAfter",
                "transactionDate",
                "createdAt",
            ],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "walletId": {"bsonType": INT_TYPE, "minimum": 1},
                "transactionType": {"bsonType": "string", "minLength": 1},
                "paymentMethod": {"bsonType": "string", "minLength": 1},
                "amount": {"bsonType": INT_TYPE, "minimum": 1},
                "balanceAfter": {"bsonType": INT_TYPE},
                "createdAt": {"bsonType": "date"},
            },
        }
    },
    "dept_work_orders": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": [
                "id",
                "deptName",
                "schemeName",
                "targetUnits",
                "completedUnits",
                "unitRate",
                "totalClaimAmount",
                "amountReceived",
                "tdsDeducted",
                "disallowedAmount",
                "claimStatus",
                "createdAt",
                "updatedAt",
            ],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "targetUnits": {"bsonType": INT_TYPE, "minimum": 0},
                "completedUnits": {"bsonType": INT_TYPE, "minimum": 0},
                "unitRate": {"bsonType": INT_TYPE, "minimum": 0},
                "totalClaimAmount": {"bsonType": INT_TYPE, "minimum": 0},
                "amountReceived": {"bsonType": INT_TYPE, "minimum": 0},
                "tdsDeducted": {"bsonType": INT_TYPE, "minimum": 0},
                "disallowedAmount": {"bsonType": INT_TYPE, "minimum": 0},
            },
        }
    },
    "panchayat_remittances": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "amount", "paymentMethod", "paymentMethodLower", "remittanceDate", "talatiReceiptNo", "createdAt"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "amount": {"bsonType": INT_TYPE, "minimum": 1},
                "talatiReceiptNo": {"bsonType": "string", "minLength": 1},
                "createdAt": {"bsonType": "date"},
            },
        }
    },
    "rojmel_day_closes": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "closeDate", "systemClosingCash", "physicalCashTotal", "cashVariance", "denominations", "isLocked", "createdAt"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "closeDate": {"bsonType": "string", "minLength": 10},
                "systemClosingCash": {"bsonType": INT_TYPE},
                "physicalCashTotal": {"bsonType": INT_TYPE, "minimum": 0},
                "cashVariance": {"bsonType": INT_TYPE},
                "denominations": {"bsonType": "object"},
                "isLocked": {"bsonType": "bool"},
                "createdAt": {"bsonType": "date"},
            },
        }
    },
    "savings": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "title", "targetAmount", "savedAmount", "createdAt", "updatedAt"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "targetAmount": {"bsonType": INT_TYPE, "minimum": 0},
                "savedAmount": {"bsonType": INT_TYPE, "minimum": 0},
            },
        }
    },
    "activity_log": {
        "$jsonSchema": {
            "bsonType": "object",
            "required": ["id", "timestamp", "entityType", "entityId", "action", "description"],
            "properties": {
                "id": {"bsonType": INT_TYPE, "minimum": 1},
                "timestamp": {"bsonType": "date"},
                "entityType": {"bsonType": "string", "minLength": 1},
                "entityId": {"bsonType": INT_TYPE},
                "action": {"bsonType": "string", "minLength": 1},
            },
        }
    },
}


def build_collection_indexes() -> Dict[str, List[IndexModel]]:
    """Returns query-driven MongoDB IndexModel definitions for all VCE collections."""
    indexes: Dict[str, List[IndexModel]] = {
        col: [IndexModel([("id", ASCENDING)], unique=True, name=f"uidx_{col}_id")]
        for col in SEQUENCE_COLLECTIONS
    }

    extra: Dict[str, List[IndexModel]] = {
        "users": [
            IndexModel([("usernameLower", ASCENDING)], unique=True, name="uidx_users_username_lower"),
        ],
        "people": [
            IndexModel([("isArchived", ASCENDING), ("name", ASCENDING)], name="idx_people_active_name"),
            IndexModel([("phone", ASCENDING)], name="idx_people_phone"),
            IndexModel([("village", ASCENDING)], name="idx_people_village"),
        ],
        "work": [
            IndexModel([("isArchived", ASCENDING), ("createdAt", DESCENDING)], name="idx_work_active_created"),
            IndexModel([("personId", ASCENDING), ("isArchived", ASCENDING), ("createdAt", DESCENDING)], name="idx_work_person_active"),
            IndexModel([("isArchived", ASCENDING), ("status", ASCENDING), ("deadline", ASCENDING)], name="idx_work_status_deadline"),
            IndexModel(
                [("tokenNo", ASCENDING)],
                name="idx_work_token_partial",
                partialFilterExpression={"tokenNo": {"$gt": ""}},
            ),
        ],
        "payments": [
            IndexModel([("paymentDate", DESCENDING), ("paymentTime", DESCENDING)], name="idx_payments_date_time"),
            IndexModel([("personId", ASCENDING), ("paymentDate", DESCENDING), ("paymentTime", DESCENDING)], name="idx_payments_person_date"),
            IndexModel([("workId", ASCENDING), ("paymentDate", ASCENDING), ("paymentTime", ASCENDING)], name="idx_payments_work_date"),
            IndexModel([("paymentStatus", ASCENDING), ("paymentMethodLower", ASCENDING), ("paymentDate", ASCENDING)], name="idx_payments_status_method_date"),
            IndexModel([("amount", ASCENDING)], name="idx_payments_amount"),
        ],
        "expenses": [
            IndexModel([("isArchived", ASCENDING), ("expenseDate", DESCENDING), ("expenseTime", DESCENDING)], name="idx_expenses_active_date"),
            IndexModel([("categoryId", ASCENDING), ("expenseDate", DESCENDING)], name="idx_expenses_category_date"),
            IndexModel([("workId", ASCENDING), ("expenseDate", ASCENDING)], name="idx_expenses_work_date"),
        ],
        "portal_wallets": [
            IndexModel([("portalNameLower", ASCENDING)], unique=True, name="uidx_portal_wallets_name_lower"),
        ],
        "wallet_transactions": [
            IndexModel([("walletId", ASCENDING), ("id", DESCENDING)], name="idx_wallet_tx_wallet_id"),
            IndexModel([("transactionType", ASCENDING), ("transactionDate", ASCENDING), ("paymentMethod", ASCENDING)], name="idx_wallet_tx_type_date_method"),
            IndexModel(
                [("referenceNo", ASCENDING), ("transactionType", ASCENDING)],
                name="idx_wallet_tx_ref_partial",
                partialFilterExpression={"referenceNo": {"$type": "string"}},
            ),
        ],
        "dept_work_orders": [
            IndexModel([("claimStatus", ASCENDING), ("id", DESCENDING)], name="idx_dept_orders_status"),
            IndexModel([("disbursementDate", ASCENDING)], name="idx_dept_orders_disb_date"),
        ],
        "panchayat_remittances": [
            IndexModel([("remittanceDate", DESCENDING), ("id", DESCENDING)], name="idx_remittances_date"),
        ],
        "rojmel_day_closes": [
            IndexModel([("closeDate", ASCENDING)], unique=True, name="uidx_rojmel_close_date"),
        ],
        "activity_log": [
            IndexModel([("workId", ASCENDING), ("timestamp", ASCENDING)], name="idx_activity_work_ts"),
            IndexModel([("entityType", ASCENDING), ("entityId", ASCENDING), ("timestamp", ASCENDING)], name="idx_activity_entity_ts"),
        ],
        "work_categories": [
            IndexModel([("name", ASCENDING)], unique=True, name="uidx_work_categories_name"),
        ],
        "work_statuses": [
            IndexModel([("name", ASCENDING)], unique=True, name="uidx_work_statuses_name"),
        ],
        "payment_methods": [
            IndexModel([("name", ASCENDING)], unique=True, name="uidx_payment_methods_name"),
        ],
        "expense_categories": [
            IndexModel([("name", ASCENDING)], unique=True, name="uidx_expense_categories_name"),
        ],
    }

    for col, col_indexes in extra.items():
        indexes.setdefault(col, []).extend(col_indexes)
    return indexes


def _ensure_collections_and_validators(db) -> None:
    """Creates collections with $jsonSchema validation or updates existing validators."""
    existing = set(db.list_collection_names())
    all_collections = set(SEQUENCE_COLLECTIONS) | {"panchayat_profile", "settings", "counters"}
    for col in sorted(all_collections):
        validator = COLLECTION_VALIDATORS.get(col)
        if col not in existing:
            try:
                if validator:
                    db.create_collection(
                        col,
                        validator=validator,
                        validationLevel="strict",
                        validationAction="error",
                    )
                else:
                    db.create_collection(col)
            except CollectionInvalid:
                pass
        elif validator:
            try:
                db.command(
                    {
                        "collMod": col,
                        "validator": validator,
                        "validationLevel": "strict",
                        "validationAction": "error",
                    }
                )
            except OperationFailure:
                pass


def _seed_counters(db) -> None:
    """Pre-seeds sequence counters to prevent dynamic doc creation inside transactions."""
    for col in SEQUENCE_COLLECTIONS:
        db.counters.update_one({"_id": col}, {"$setOnInsert": {"seq": 0}}, upsert=True)


def _insert_if_missing(db, collection_name: str, unique_filter: Dict[str, Any], doc_builder) -> None:
    """Inserts a seeded document with a sequential integer ID only if it does not yet exist."""
    col = db[collection_name]
    if col.find_one(unique_filter, {"_id": 1}) is not None:
        return
    seq_id = next_seq_id(db, collection_name)
    doc = doc_builder(seq_id)
    try:
        col.insert_one(doc)
    except DuplicateKeyError:
        pass


def _seed_defaults(db) -> None:
    """Idempotently seeds operator account, lookups, portal wallets, profile, and settings."""
    now = datetime.now(timezone.utc)
    default_op_id = getattr(settings, "DEFAULT_OPERATOR_ID", "akrajput2005")
    default_op_pass = getattr(settings, "DEFAULT_OPERATOR_PASS", "")

    existing_user = db.users.find_one({"usernameLower": default_op_id.lower()})
    if not existing_user and default_op_pass:
        hashed_pw, salt = hash_password(default_op_pass)
        _insert_if_missing(
            db,
            "users",
            {"usernameLower": default_op_id.lower()},
            lambda seq_id: {
                "id": seq_id,
                "username": default_op_id,
                "usernameLower": default_op_id.lower(),
                "passwordHash": hashed_pw,
                "salt": salt,
                "fullName": "Akshay Rajput",
                "role": "VCE Operator",
                "isActive": True,
                "createdAt": now,
            },
        )
    else:
        raw_hash = existing_user.get("passwordHash", "")
        raw_salt = existing_user.get("salt", "")
        if raw_hash.startswith("(") or "," in raw_hash or raw_salt.startswith("("):
            clean_hash = raw_hash.strip("()\"' ").split(",")[0].strip("\"' ")
            clean_salt = raw_salt.strip("()\"' ").split(",")[-1].strip("\"' ")
            db.users.update_one(
                {"_id": existing_user["_id"]},
                {"$set": {"passwordHash": clean_hash, "salt": clean_salt}},
            )

    for name, is_system, is_def in DEFAULT_PAYMENT_METHODS:
        _insert_if_missing(
            db,
            "payment_methods",
            {"name": name},
            lambda seq_id, n=name, s=is_system, d=is_def: {
                "id": seq_id,
                "name": n,
                "isSystem": s,
                "isDefault": d,
            },
        )

    for name, color, order, is_def in DEFAULT_WORK_STATUSES:
        _insert_if_missing(
            db,
            "work_statuses",
            {"name": name},
            lambda seq_id, n=name, c=color, o=order, d=is_def: {
                "id": seq_id,
                "name": n,
                "color": c,
                "sortOrder": o,
                "isDefault": d,
            },
        )

    for cat in DEFAULT_WORK_CATEGORIES:
        _insert_if_missing(
            db,
            "work_categories",
            {"name": cat},
            lambda seq_id, c=cat: {
                "id": seq_id,
                "name": c,
                "isDefault": True,
                "createdAt": now,
            },
        )

    for cat in DEFAULT_EXPENSE_CATEGORIES:
        _insert_if_missing(
            db,
            "expense_categories",
            {"name": cat},
            lambda seq_id, c=cat: {
                "id": seq_id,
                "name": c,
                "isDefault": True,
                "createdAt": now,
            },
        )

    for pname, bal, mbal in DEFAULT_PORTAL_WALLETS:
        _insert_if_missing(
            db,
            "portal_wallets",
            {"portalNameLower": pname.lower()},
            lambda seq_id, p=pname, b=bal, m=mbal: {
                "id": seq_id,
                "portalName": p,
                "portalNameLower": p.lower(),
                "currentBalance": b,
                "minAlertBalance": m,
                "lastRechargeDate": None,
                "updatedAt": now,
            },
        )

    db.panchayat_profile.update_one(
        {"_id": "default"},
        {
            "$setOnInsert": {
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
        },
        upsert=True,
    )

    for key, val in DEFAULT_APP_SETTINGS.items():
        db.settings.update_one(
            {"_id": key},
            {"$setOnInsert": {"_id": key, "key": key, "value": val, "updatedAt": now}},
            upsert=True,
        )


def init_mongo(db: Optional[Any] = None) -> None:
    """Initializes MongoDB collections, $jsonSchema validators, indexes, counters, and seed data."""
    target_db = db if db is not None else get_mongo_db()
    _ensure_collections_and_validators(target_db)
    for col_name, col_indexes in build_collection_indexes().items():
        if col_indexes:
            target_db[col_name].create_indexes(col_indexes)
    _seed_counters(target_db)
    _seed_defaults(target_db)
