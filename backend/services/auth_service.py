"""Authentication and session service for VCE Pali e-Gram."""
from datetime import datetime, timezone, timedelta
from typing import Dict, Any
from fastapi import HTTPException, status

from backend.database.connection import get_db, get_mongo_db, is_mongodb
from backend.core.security import verify_password, create_access_token, DEFAULT_SESSION_DURATION_HOURS
from backend.schemas.auth import LoginRequest, LoginResponse, UserInfo, VerifyResponse


class AuthService:
    @staticmethod
    def _find_user_by_username(username: str) -> Dict[str, Any] | None:
        if is_mongodb():
            db = get_mongo_db()
            doc = db.users.find_one({"usernameLower": username.lower()})
            if not doc:
                return None
            return {
                "id": doc["id"],
                "username": doc["username"],
                "password_hash": doc["passwordHash"],
                "salt": doc["salt"],
                "full_name": doc.get("fullName"),
                "role": doc.get("role"),
                "is_active": doc.get("isActive", True),
            }

        with get_db() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash, salt, full_name, role, is_active FROM users WHERE LOWER(username) = LOWER(?)",
                (username,),
            ).fetchone()
            return dict(row) if row else None

    def authenticate(self, credentials: LoginRequest) -> LoginResponse:
        username = credentials.username.strip()
        password = credentials.password
        user = self._find_user_by_username(username)

        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Operator ID or Password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not user.get("is_active", 1):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This operator account has been deactivated. Please contact admin.",
            )

        if not verify_password(password, user["password_hash"], user["salt"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid Operator ID or Password.",
                headers={"WWW-Authenticate": "Bearer"},
            )

        session_delta = timedelta(hours=DEFAULT_SESSION_DURATION_HOURS)
        token_payload = {
            "sub": user["username"],
            "uid": user["id"],
            "name": user.get("full_name") or "VCE Operator",
            "role": user.get("role") or "VCE Operator",
        }
        token, expire_dt = create_access_token(token_payload, expires_delta=session_delta)

        return LoginResponse(
            access_token=token,
            token_type="bearer",
            expires_in=int(session_delta.total_seconds()),  # 28,800s = 8 hours
            expires_at=expire_dt.isoformat(),
            user=UserInfo(
                id=user["id"],
                username=user["username"],
                full_name=user.get("full_name") or "VCE Operator",
                role=user.get("role") or "VCE Operator",
            ),
        )

    def verify_session(self, token_payload: Dict[str, Any]) -> VerifyResponse:
        username = token_payload.get("sub")
        if not username:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token claims.",
            )

        user = self._find_user_by_username(username)
        if not user or not user.get("is_active", 1):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Operator account not found or inactive.",
            )

        exp_ts = token_payload.get("exp", 0)
        now_ts = datetime.now(timezone.utc).timestamp()
        remaining = max(0, int(exp_ts - now_ts))
        expires_at_dt = datetime.fromtimestamp(exp_ts, tz=timezone.utc).isoformat()

        return VerifyResponse(
            valid=True,
            user=UserInfo(
                id=user["id"],
                username=user["username"],
                full_name=user.get("full_name") or "VCE Operator",
                role=user.get("role") or "VCE Operator",
            ),
            remaining_seconds=remaining,
            expires_at=expires_at_dt,
        )
