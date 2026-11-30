"""Application Configuration Module."""
import hashlib
import secrets
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

# Base Directories
BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent
DATABASE_DIR = ROOT_DIR / "database"
DATABASE_DIR.mkdir(parents=True, exist_ok=True)
DEFAULT_DB_PATH = DATABASE_DIR / "vce.db"
DIST_DIR = ROOT_DIR / "frontend" / "dist"
FRONTEND_DIR = DIST_DIR if DIST_DIR.exists() else (ROOT_DIR / "frontend")

# SHA-256 fingerprints of previously exposed default credentials (never store plaintext)
_LEGACY_SECRET_HASHES = frozenset({
    "9d4e8d284a3a311d8194709d0747d7bb79933831301553e54b509cd792e970f7",
})
_LEGACY_OPERATOR_PASS_HASHES = frozenset({
    "10361602e595e39f5a1bf6b29c3d897c0ef389fce92e6f3ecd321271a06b34a5",
})


class Settings(BaseSettings):
    APP_NAME: str = "VCE Pali — e-Gram Seva & Financial Ledger"
    APP_ENV: str = "development"
    DEBUG: bool = True
    HOST: str = "127.0.0.1"
    PORT: int = 8000
    SECRET_KEY: str = Field(default_factory=lambda: secrets.token_urlsafe(48))
    DB_BACKEND: str = "auto"  # auto | mongodb | postgres | sqlite
    DB_PATH: str = str(DEFAULT_DB_PATH)
    DATABASE_URL: Optional[str] = None
    MONGODB_URI: Optional[str] = None
    MONGODB_DB_NAME: str = "vce"
    MONGODB_MAX_POOL_SIZE: int = 10
    REQUIRE_AUTH: bool = True
    CORS_ORIGINS: Union[str, List[str]] = ["*"]
    TIMEZONE: str = "Asia/Kolkata"
    CURRENCY_SYMBOL: str = "₹"
    DEFAULT_OPERATOR_ID: str = "akrajput2005"
    DEFAULT_OPERATOR_PASS: str = ""
    BACKEND_URL: str = "https://vce-pali-api-production.up.railway.app"
    FRONTEND_URL: str = "https://vce-xi.vercel.app"
    SERVE_FRONTEND: bool = False

    # AI Smart Copilot Configuration
    AI_PROVIDER: str = "gemini"  # gemini | openai_compatible | mock
    GEMINI_API_KEY: Optional[str] = None
    AI_MODEL: str = "gemini-3.8-flash"
    OPENAI_API_KEY: Optional[str] = None
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    AI_MAX_IMAGE_BYTES: int = 10 * 1024 * 1024
    AI_REQUEST_TIMEOUT_SECONDS: int = 45

    def security_audit(self) -> Dict[str, Any]:
        """Evaluates production security readiness without exposing secret values."""
        blockers: List[str] = []
        warnings: List[str] = []

        secret = self.SECRET_KEY or ""
        secret_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        if secret_hash in _LEGACY_SECRET_HASHES or "replace_with" in secret.lower():
            blockers.append("SECRET_KEY matches a previously exposed or placeholder value; rotate before cutover.")
        elif len(secret) < 32:
            blockers.append("SECRET_KEY is shorter than 32 characters; generate at least a 256-bit key.")

        op_pass = self.DEFAULT_OPERATOR_PASS or ""
        if op_pass:
            op_hash = hashlib.sha256(op_pass.encode("utf-8")).hexdigest()
            if op_hash in _LEGACY_OPERATOR_PASS_HASHES:
                blockers.append("DEFAULT_OPERATOR_PASS matches the legacy exposed password; rotate before cutover.")
            elif len(op_pass) < 12:
                warnings.append("DEFAULT_OPERATOR_PASS should be at least 12 characters in production.")

        if not self.REQUIRE_AUTH:
            blockers.append("REQUIRE_AUTH must be True in production.")

        if self.MONGODB_MAX_POOL_SIZE > 15:
            warnings.append(
                f"MONGODB_MAX_POOL_SIZE={self.MONGODB_MAX_POOL_SIZE} exceeds Atlas M0 recommended cap (<= 10)."
            )

        if self.APP_ENV.lower() == "production" and self.CORS_ORIGINS == ["*"]:
            warnings.append("CORS_ORIGINS is wildcard '*'; consider restricting to FRONTEND_URL.")

        return {"ok": len(blockers) == 0, "blockers": blockers, "warnings": warnings}

    @property
    def active_db_backend(self) -> str:
        """Resolves the active database backend ('mongodb', 'postgres', or 'sqlite')."""
        mode = (self.DB_BACKEND or "auto").strip().lower()
        if mode in ("mongodb", "postgres", "sqlite"):
            return mode
        if self.MONGODB_URI and (
            self.MONGODB_URI.startswith("mongodb://")
            or self.MONGODB_URI.startswith("mongodb+srv://")
        ):
            return "mongodb"
        if self.DATABASE_URL and (
            self.DATABASE_URL.startswith("postgresql://")
            or self.DATABASE_URL.startswith("postgres://")
        ):
            return "postgres"
        return "sqlite"



    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def parse_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str):
            if not v or v.strip() == "*":
                return ["*"]
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        elif isinstance(v, (list, tuple)):
            return list(v)
        return ["*"]

    model_config = {
        "env_file": str(ROOT_DIR / ".env"),
        "env_file_encoding": "utf-8",
        "extra": "ignore"
    }


settings = Settings()

