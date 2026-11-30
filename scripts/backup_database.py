"""Backup utility supporting MongoDB Atlas M0 (mongodump --gzip / JSON snapshot) and SQLite."""
import argparse
import gzip
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from bson import json_util

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.core.config import settings
from backend.database.connection import close_mongo_client, get_mongo_db, is_mongodb


DEFAULT_BACKUP_DIR = ROOT_DIR / "database" / "backups"


def prune_old_backups(backup_dir: Path, keep: int) -> int:
    """Removes oldest backup files beyond `keep` count and returns removed count."""
    if keep <= 0:
        return 0
    files = sorted(
        [p for p in backup_dir.iterdir() if p.is_file() and p.name.startswith("vce_")],
        key=lambda p: (p.stat().st_mtime, p.name),
        reverse=True,
    )
    removed = 0
    for stale in files[keep:]:
        stale.unlink(missing_ok=True)
        removed += 1
    return removed


def backup_sqlite(source_db: Path, backup_dir: Path) -> Path:
    if not source_db.exists():
        raise FileNotFoundError(f"SQLite database file does not exist at {source_db}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    dest_file = backup_dir / f"vce_{timestamp}.db"
    shutil.copy2(source_db, dest_file)
    os.utime(dest_file, None)
    return dest_file


def backup_mongo_json_snapshot(mongo_db, backup_dir: Path) -> Path:
    """Writes a gzipped Extended-JSON snapshot of all MongoDB collections."""
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    dest_file = backup_dir / f"vce_{timestamp}.json.gz"
    payload = {}
    for col_name in sorted(mongo_db.list_collection_names()):
        payload[col_name] = list(mongo_db[col_name].find({}))
    encoded = json_util.dumps(payload, indent=2)
    with gzip.open(dest_file, "wt", encoding="utf-8") as gz:
        gz.write(encoded)
    return dest_file


def backup_mongo(backup_dir: Path, *, force_json: bool = False) -> Path:
    if not settings.MONGODB_URI and not force_json:
        raise RuntimeError("MONGODB_URI is required for MongoDB backup.")
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    mongodump_bin = shutil.which("mongodump")

    if mongodump_bin and not force_json:
        dest_file = backup_dir / f"vce_{timestamp}.gz"
        cmd = [
            mongodump_bin,
            f"--uri={settings.MONGODB_URI}",
            f"--db={settings.MONGODB_DB_NAME}",
            f"--archive={dest_file}",
            "--gzip",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"mongodump failed (exit {res.returncode}): {res.stderr.strip()}")
        return dest_file

    mongo_db = get_mongo_db()
    try:
        return backup_mongo_json_snapshot(mongo_db, backup_dir)
    finally:
        close_mongo_client()


def backup(
    *,
    backend: Optional[str] = None,
    backup_dir: Path = DEFAULT_BACKUP_DIR,
    keep: int = 30,
    json_snapshot: bool = False,
) -> Optional[Path]:
    mode = backend or ("mongodb" if is_mongodb() else "sqlite")
    if mode == "mongodb":
        dest = backup_mongo(backup_dir, force_json=json_snapshot)
    else:
        dest = backup_sqlite(Path(settings.DB_PATH), backup_dir)
    if keep > 0:
        prune_old_backups(backup_dir, keep)
    print(f"Successfully backed up {mode} database to: {dest}")
    return dest


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Create timestamped backup for VCE (MongoDB or SQLite).")
    parser.add_argument("--backend", choices=["mongodb", "sqlite"], default=None)
    parser.add_argument("--backup-dir", default=str(DEFAULT_BACKUP_DIR))
    parser.add_argument("--keep", type=int, default=30, help="Number of recent backups to retain (0 disables pruning)")
    parser.add_argument("--json-snapshot", action="store_true", help="Force PyMongo gzipped Extended-JSON snapshot")
    args = parser.parse_args(argv)
    try:
        backup(
            backend=args.backend,
            backup_dir=Path(args.backup_dir),
            keep=args.keep,
            json_snapshot=args.json_snapshot,
        )
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
