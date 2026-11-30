"""Pytest fixtures and configuration."""
import os
import tempfile
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

from backend.database.migrations import init_db
from backend.main import app
from backend.core.config import settings


@pytest.fixture(autouse=True, scope="session")
def _ensure_test_credentials():
    """Provides deterministic test operator credentials when .env is absent (e.g. CI)."""
    if not settings.DEFAULT_OPERATOR_PASS:
        settings.DEFAULT_OPERATOR_PASS = "Akshay@05"
    yield


@pytest.fixture
def temp_db():
    """Creates an isolated temporary SQLite database for a test run."""
    old_url = settings.DATABASE_URL
    old_mongo = settings.MONGODB_URI
    old_backend = settings.DB_BACKEND
    settings.DATABASE_URL = None
    settings.MONGODB_URI = None
    settings.DB_BACKEND = "sqlite"
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    init_db(path)
    yield path
    try:
        os.remove(path)
        for ext in ["-wal", "-shm"]:
            wal = Path(path + ext)
            if wal.exists():
                os.remove(wal)
    except Exception:
        pass
    settings.DATABASE_URL = old_url
    settings.MONGODB_URI = old_mongo
    settings.DB_BACKEND = old_backend


@pytest.fixture
def client(temp_db):
    """TestClient that points to the temporary database with legacy non-auth test mode."""
    old_db = settings.DB_PATH
    old_url = settings.DATABASE_URL
    old_mongo = settings.MONGODB_URI
    old_backend = settings.DB_BACKEND
    old_req_auth = settings.REQUIRE_AUTH
    settings.DB_PATH = temp_db
    settings.DATABASE_URL = None
    settings.MONGODB_URI = None
    settings.DB_BACKEND = "sqlite"
    settings.REQUIRE_AUTH = False
    with TestClient(app) as c:
        yield c
    settings.DB_PATH = old_db
    settings.DATABASE_URL = old_url
    settings.MONGODB_URI = old_mongo
    settings.DB_BACKEND = old_backend
    settings.REQUIRE_AUTH = old_req_auth
