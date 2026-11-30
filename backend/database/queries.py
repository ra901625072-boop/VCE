"""Reusable parameterized SQL and MongoDB queries and helper routines."""
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from pymongo import ReturnDocument
from backend.database.models import format_utc_iso
from backend.utils.dates import now_utc_iso


def next_seq_id(db: Any, collection_name: str, session: Optional[Any] = None) -> int:
    """Atomically allocates the next integer ID for a sequence-backed MongoDB collection."""
    doc = db.counters.find_one_and_update(
        {"_id": collection_name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
        session=session,
    )
    return int(doc["seq"])


def mongo_log_activity(
    db: Any,
    entity_type: str,
    entity_id: int,
    action: str,
    description: str,
    *,
    work_id: Optional[int] = None,
    session: Optional[Any] = None,
) -> int:
    """Inserts an audit timeline event into the MongoDB activity_log collection."""
    seq_id = next_seq_id(db, "activity_log", session=session)
    resolved_work_id = entity_id if (entity_type == "work" and work_id is None) else work_id
    db.activity_log.insert_one(
        {
            "id": seq_id,
            "timestamp": datetime.now(timezone.utc),
            "entityType": entity_type,
            "entityId": entity_id,
            "workId": resolved_work_id,
            "action": action,
            "description": description,
        },
        session=session,
    )
    return seq_id


def mongo_get_work_with_balances(db: Any, work_id: int, session: Optional[Any] = None) -> Optional[Dict[str, Any]]:
    """Fetches a work document and computes received, udhar, and pending amounts."""
    work_doc = db.work.find_one({"id": work_id}, session=session)
    if not work_doc:
        return None

    pay_agg = list(
        db.payments.aggregate(
            [
                {"$match": {"workId": work_id}},
                {
                    "$group": {
                        "_id": None,
                        "received_amount": {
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
                        "udhar_payments_amount": {
                            "$sum": {
                                "$cond": [{"$eq": ["$paymentMethodLower", "udhar"]}, "$amount", 0]
                            }
                        },
                    }
                },
            ],
            session=session,
        )
    )
    received = int(pay_agg[0]["received_amount"]) if pay_agg else 0
    udhar_amt = int(pay_agg[0]["udhar_payments_amount"]) if pay_agg else 0
    agreed = int(work_doc.get("agreedAmount", 0))
    snapshot = work_doc.get("personSnapshot") or {}

    return {
        "id": work_doc["id"],
        "person_id": work_doc["personId"],
        "title": work_doc["title"],
        "description": work_doc.get("description"),
        "category": work_doc.get("category", "General"),
        "agreed_amount": agreed,
        "status": work_doc.get("status", "New"),
        "priority": work_doc.get("priority", "Medium"),
        "start_date": work_doc.get("startDate"),
        "deadline": work_doc.get("deadline"),
        "completed_date": work_doc.get("completedDate"),
        "notes": work_doc.get("notes"),
        "service_category": work_doc.get("serviceCategory", "General"),
        "service_name": work_doc.get("serviceName", ""),
        "portal_name": work_doc.get("portalName", ""),
        "token_no": work_doc.get("tokenNo", ""),
        "ack_no": work_doc.get("ackNo", ""),
        "portal_cost": int(work_doc.get("portalCost", 0)),
        "panchayat_share": int(work_doc.get("panchayatShare", 0)),
        "vce_commission": int(work_doc.get("vceCommission", 0)),
        "is_archived": bool(work_doc.get("isArchived", False)),
        "created_at": format_utc_iso(work_doc.get("createdAt")),
        "updated_at": format_utc_iso(work_doc.get("updatedAt")),
        "person_name": snapshot.get("name"),
        "person_phone": snapshot.get("phone"),
        "person_village": snapshot.get("village"),
        "received_amount": received,
        "udhar_payments_amount": udhar_amt,
        "pending_amount": max(0, agreed - received),
    }


def mongo_get_person_financial_summary(db: Any, person_id: int, session: Optional[Any] = None) -> Dict[str, Any]:
    """Calculates all-time financial statistics for a specific person in MongoDB."""
    cancelled_statuses = ["Cancelled", "Cancelled / Rejected"]
    completed_statuses = ["Completed", "Completed / Delivered"]

    w_agg = list(
        db.work.aggregate(
            [
                {"$match": {"personId": person_id, "isArchived": False}},
                {
                    "$group": {
                        "_id": None,
                        "work_count": {"$sum": 1},
                        "total_agreed": {
                            "$sum": {
                                "$cond": [{"$not": [{"$in": ["$status", cancelled_statuses]}]}, "$agreedAmount", 0]
                            }
                        },
                        "completed_work_count": {
                            "$sum": {"$cond": [{"$in": ["$status", completed_statuses]}, 1, 0]}
                        },
                        "active_work_count": {
                            "$sum": {
                                "$cond": [
                                    {"$not": [{"$in": ["$status", completed_statuses + cancelled_statuses]}]},
                                    1,
                                    0,
                                ]
                            }
                        },
                    }
                },
            ],
            session=session,
        )
    )
    w_row = w_agg[0] if w_agg else {}
    work_agreed = int(w_row.get("total_agreed") or 0)

    p_agg = list(
        db.payments.aggregate(
            [
                {"$match": {"personId": person_id}},
                {
                    "$group": {
                        "_id": None,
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
            ],
            session=session,
        )
    )
    p_row = p_agg[0] if p_agg else {}

    total_received = int(p_row.get("total_received") or 0)
    direct_udhar = int(p_row.get("direct_udhar") or 0)
    direct_received = int(p_row.get("direct_received") or 0)

    total_agreed = work_agreed + direct_udhar + direct_received
    work_received = total_received - direct_received
    work_pending = max(0, work_agreed - work_received)

    return {
        "work_count": int(w_row.get("work_count") or 0),
        "active_work_count": int(w_row.get("active_work_count") or 0),
        "completed_work_count": int(w_row.get("completed_work_count") or 0),
        "total_agreed": total_agreed,
        "total_received": total_received,
        "total_pending": work_pending + direct_udhar,
        "last_payment_date": p_row.get("last_payment_date"),
    }


def log_activity(conn: sqlite3.Connection, entity_type: str, entity_id: int, action: str, description: str) -> None:
    """Inserts a record into the activity_log timeline."""
    conn.execute(
        "INSERT INTO activity_log (timestamp, entity_type, entity_id, action, description) VALUES (?, ?, ?, ?, ?)",
        (now_utc_iso(), entity_type, entity_id, action, description)
    )


def get_work_with_balances(conn: sqlite3.Connection, work_id: int) -> Optional[Dict[str, Any]]:
    """Fetches a work item and calculates received and pending amounts dynamically."""
    query = """
    SELECT 
        w.*,
        p.name AS person_name,
        p.phone AS person_phone,
        p.village AS person_village,
        COALESCE(SUM(CASE WHEN pay.payment_status = 'received' AND LOWER(pay.payment_method) != 'udhar' THEN pay.amount ELSE 0 END), 0) AS received_amount,
        COALESCE(SUM(CASE WHEN LOWER(pay.payment_method) = 'udhar' THEN pay.amount ELSE 0 END), 0) AS udhar_payments_amount
    FROM work w
    JOIN people p ON w.person_id = p.id
    LEFT JOIN payments pay ON pay.work_id = w.id
    WHERE w.id = ?
    GROUP BY w.id, p.id;
    """
    cur = conn.execute(query, (work_id,))
    row = cur.fetchone()
    if not row:
        return None
    
    agreed = row["agreed_amount"]
    received = row["received_amount"]
    pending = max(0, agreed - received)
    row["pending_amount"] = pending
    return row


def get_person_financial_summary(conn: sqlite3.Connection, person_id: int) -> Dict[str, Any]:
    """Calculates all-time financial statistics for a specific person."""
    work_query = """
    SELECT 
        COUNT(id) AS work_count,
        COALESCE(SUM(CASE WHEN status NOT IN ('Cancelled', 'Cancelled / Rejected') THEN agreed_amount ELSE 0 END), 0) AS total_agreed,
        COALESCE(SUM(CASE WHEN status IN ('Completed', 'Completed / Delivered') THEN 1 ELSE 0 END), 0) AS completed_work_count,
        COALESCE(SUM(CASE WHEN status NOT IN ('Completed', 'Completed / Delivered', 'Cancelled', 'Cancelled / Rejected') THEN 1 ELSE 0 END), 0) AS active_work_count
    FROM work
    WHERE person_id = ? AND is_archived = 0;
    """
    w_row = conn.execute(work_query, (person_id,)).fetchone() or {}
    work_agreed = int(w_row.get("total_agreed") or 0)
    work_count = int(w_row.get("work_count") or 0)
    active_work_count = int(w_row.get("active_work_count") or 0)
    completed_work_count = int(w_row.get("completed_work_count") or 0)

    pay_query = """
    SELECT 
        COALESCE(SUM(CASE WHEN payment_status = 'received' AND LOWER(payment_method) != 'udhar' THEN amount ELSE 0 END), 0) AS total_received,
        COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'udhar' AND work_id IS NULL THEN amount ELSE 0 END), 0) AS direct_udhar,
        COALESCE(SUM(CASE WHEN payment_status = 'received' AND LOWER(payment_method) != 'udhar' AND work_id IS NULL THEN amount ELSE 0 END), 0) AS direct_received,
        MAX(payment_date) AS last_payment_date
    FROM payments
    WHERE person_id = ?;
    """
    p_row = conn.execute(pay_query, (person_id,)).fetchone() or {}
    total_received = int(p_row.get("total_received") or 0)
    direct_udhar = int(p_row.get("direct_udhar") or 0)
    direct_received = int(p_row.get("direct_received") or 0)

    total_agreed = work_agreed + direct_udhar + direct_received
    work_received = total_received - direct_received
    work_pending = max(0, work_agreed - work_received)
    total_pending = work_pending + direct_udhar

    return {
        "work_count": work_count,
        "active_work_count": active_work_count,
        "completed_work_count": completed_work_count,
        "total_agreed": total_agreed,
        "total_received": total_received,
        "total_pending": total_pending,
        "last_payment_date": p_row.get("last_payment_date")
    }
