"""Script to safely reset and re-initialize the active VCE database (MongoDB or SQLite)."""
import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_db, is_mongodb
from backend.database.migrations import init_db
from backend.database.mongo_schema import SEQUENCE_COLLECTIONS, init_mongo


def reset_mongo(db=None) -> None:
    target_db = db if db is not None else get_mongo_db()
    all_cols = set(SEQUENCE_COLLECTIONS) | {"panchayat_profile", "settings", "counters"}
    existing = set(target_db.list_collection_names())
    for col in sorted(all_cols & existing):
        target_db[col].drop()
    init_mongo(target_db)


def reset():
    if is_mongodb():
        try:
            reset_mongo()
            print(f"MongoDB database '{settings.MONGODB_DB_NAME}' successfully reset and re-initialized.")
        finally:
            close_mongo_client()
        return

    db_file = Path(settings.DB_PATH)
    if db_file.exists():
        os.remove(db_file)
        print(f"Removed database at {db_file}")

    for ext in ["-wal", "-shm"]:
        extra = Path(str(db_file) + ext)
        if extra.exists():
            os.remove(extra)

    init_db(settings.DB_PATH)
    print("Database schema successfully re-initialized.")


if __name__ == "__main__":
    reset()
