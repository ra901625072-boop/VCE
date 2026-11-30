"""Pre-cutover Go/No-Go verification, shadow dry-run, and backup restore drill CLI."""
import argparse
import gzip
import json
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from bson import json_util

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_client, get_mongo_db
from backend.database.mongo_schema import SEQUENCE_COLLECTIONS, init_mongo
from scripts.backup_database import backup_mongo_json_snapshot
from scripts.etl_sql_to_mongo import SqlSourceReader, run_etl
from scripts.validate_mongo_migration import run_validation


def run_preflight(
    *,
    mode: str = "shadow",
    source_type: str = "sqlite",
    sqlite_path: Optional[str] = None,
    pg_url: Optional[str] = None,
    target_db: Optional[str] = None,
    target_settings=None,
) -> Dict[str, Any]:
    """Runs Milestone 5 security audit, DB ping/schema check, ETL+validation drill, and backup readability drill."""
    cfg = target_settings or settings
    sec = cfg.security_audit()
    blockers: List[str] = list(sec["blockers"])
    warnings: List[str] = list(sec["warnings"])
    checks: Dict[str, Any] = {"security": sec}

    if mode == "live":
        if not cfg.MONGODB_URI:
            blockers.append("MONGODB_URI is required in live mode.")
        elif not (cfg.MONGODB_URI.startswith("mongodb+srv://") or "tls=true" in cfg.MONGODB_URI.lower()):
            warnings.append("MONGODB_URI does not specify mongodb+srv:// or tls=true.")

    client = None
    try:
        if mode == "shadow" and not cfg.MONGODB_URI:
            from tests.mongo_double import InMemoryMongoClient

            client = InMemoryMongoClient()
            db_name = target_db or "vce_shadow_drill"
            mongo_db = client[db_name]
        else:
            client = get_mongo_client()
            db_name = target_db or cfg.MONGODB_DB_NAME
            mongo_db = client[db_name] if mode == "shadow" else get_mongo_db(db_name)

        t0 = time.perf_counter()
        mongo_db.command("ping")
        ping_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        if ping_ms > 100.0:
            warnings.append(f"MongoDB ping latency {ping_ms} ms exceeds 100 ms target.")
        checks["mongo_ping"] = {"db": db_name, "latency_ms": ping_ms, "ok": True}

        init_mongo(mongo_db)
        existing_cols = set(mongo_db.list_collection_names())
        expected_cols = set(SEQUENCE_COLLECTIONS) | {"panchayat_profile", "settings", "counters"}
        missing_cols = sorted(expected_cols - existing_cols)
        if missing_cols:
            blockers.append(f"Missing target collections after init_mongo: {missing_cols}")
        checks["collections"] = {"expected": len(expected_cols), "present": len(existing_cols), "missing": missing_cols}

        # Shadow ETL + Parity + Restore Snapshot Drill (only when SQL source exists or provided)
        src_sqlite = sqlite_path or cfg.DB_PATH
        has_sql_source = (source_type == "postgres" and bool(pg_url or cfg.DATABASE_URL)) or (
            source_type == "sqlite" and Path(src_sqlite).exists()
        )
        if mode == "shadow" and has_sql_source:
            with SqlSourceReader(
                source_type=source_type,
                sqlite_path=src_sqlite,
                pg_url=pg_url or cfg.DATABASE_URL,
            ) as reader:
                etl_res = run_etl(reader, mongo_db)
                val_res = run_validation(
                    reader,
                    mongo_db,
                    sqlite_path=src_sqlite if source_type == "sqlite" else None,
                    mongo_client=client,
                    verify_parity=(source_type == "sqlite"),
                )
            checks["etl"] = {"counts": etl_res["counts"], "quarantined_count": etl_res["quarantined_count"]}
            checks["validation"] = {"passed": val_res["passed"], "error_count": val_res["error_count"]}
            if not val_res["passed"]:
                blockers.extend(val_res["errors"])

        # Backup snapshot + read-back verification in temp directory
        with tempfile.TemporaryDirectory() as tmp_dir:
            snap_path = backup_mongo_json_snapshot(mongo_db, Path(tmp_dir))
            with gzip.open(snap_path, "rt", encoding="utf-8") as gz:
                restored = json_util.loads(gz.read())
            checks["backup_drill"] = {
                "archive_bytes": snap_path.stat().st_size,
                "collections_restored": len(restored),
                "ok": len(restored) >= len(expected_cols),
            }
            if len(restored) < len(expected_cols):
                blockers.append("Backup restore verification read fewer collections than expected.")
    except Exception as exc:
        blockers.append(f"Preflight exception: {exc}")
    finally:
        if mode == "live" or cfg.MONGODB_URI:
            close_mongo_client()

    return {
        "ready_for_cutover": len(blockers) == 0,
        "mode": mode,
        "blockers": blockers,
        "warnings": warnings,
        "checks": checks,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Run VCE MongoDB cutover Go/No-Go preflight & shadow drill.")
    parser.add_argument("--mode", choices=["shadow", "live"], default="shadow")
    parser.add_argument("--source", choices=["sqlite", "postgres"], default="sqlite")
    parser.add_argument("--sqlite-path", default=settings.DB_PATH)
    parser.add_argument("--pg-url", default=settings.DATABASE_URL)
    parser.add_argument("--target-db", default=None)
    args = parser.parse_args(argv)

    report = run_preflight(
        mode=args.mode,
        source_type=args.source,
        sqlite_path=args.sqlite_path,
        pg_url=args.pg_url,
        target_db=args.target_db,
    )
    print(json.dumps(report, indent=2, default=str))
    return 0 if report["ready_for_cutover"] else 1


if __name__ == "__main__":
    sys.exit(main())
