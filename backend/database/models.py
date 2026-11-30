"""Pydantic v2 document models and serialization helpers for MongoDB."""
from datetime import datetime, timezone
from typing import Annotated, Any, Dict, Optional
from bson import ObjectId
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _validate_object_id(value: Any) -> ObjectId:
    """Validates and coerces ObjectId values from BSON or 24-char hex strings."""
    if isinstance(value, ObjectId):
        return value
    if isinstance(value, str) and ObjectId.is_valid(value):
        return ObjectId(value)
    raise ValueError(f"Invalid ObjectId: {value!r}")


PyObjectId = Annotated[ObjectId, BeforeValidator(_validate_object_id)]


class MongoDoc(BaseModel):
    """Base Pydantic v2 document model preserving integer API IDs alongside BSON _id."""

    model_config = ConfigDict(populate_by_name=True, arbitrary_types_allowed=True)
    mongo_id: Optional[PyObjectId] = Field(default=None, alias="_id")
    id: int


def to_utc_datetime(value: Any = None) -> datetime:
    """Converts ISO timestamp strings or naive datetimes into timezone-aware UTC datetimes."""
    if value is None:
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        cleaned = value.strip().replace("Z", "+00:00")
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
            try:
                return datetime.strptime(cleaned, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
        try:
            parsed = datetime.fromisoformat(cleaned)
            return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def format_utc_iso(value: Any) -> Optional[str]:
    """Formats a datetime or string into the existing API timestamp format (YYYY-MM-DD HH:MM:SS)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        utc_dt = value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return utc_dt.strftime("%Y-%m-%d %H:%M:%S")
    return str(value)


def doc_to_api(doc: Optional[Dict[str, Any]], *, drop_mongo_id: bool = True) -> Optional[Dict[str, Any]]:
    """Normalizes a MongoDB document into an API-compatible dictionary."""
    if doc is None:
        return None
    out = dict(doc)
    if drop_mongo_id:
        out.pop("_id", None)
    elif "_id" in out and isinstance(out["_id"], ObjectId):
        out["_id"] = str(out["_id"])
    for ts_key in ("createdAt", "updatedAt", "created_at", "updated_at", "timestamp"):
        if ts_key in out and isinstance(out[ts_key], datetime):
            out[ts_key] = format_utc_iso(out[ts_key])
    return out
