"""Human authentication is independent from device bearer credentials."""

import base64
import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.app.api.dependencies import database_session
from backend.app.db.models import AdminSession, AdminUser
from backend.app.services.pairing import _aware

COOKIE = "assessment_session"


def password_hash(password: str) -> str:
    if len(password) < 12 or len(password) > 256:
        raise ValueError("Password must contain 12–256 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False


def token_hash(request: Request, token: str) -> str:
    return hmac.new(request.app.state.auth_secret, token.encode(), hashlib.sha256).hexdigest()


def start_session(request: Request, session: Session, user: AdminUser) -> str:
    token = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode()
    session.add(
        AdminSession(
            token_hash=token_hash(request, token),
            user_id=user.id,
            expires_at=request.app.state.clock() + timedelta(hours=12),
        )
    )
    session.commit()
    return token


def current_user(
    request: Request, session: Annotated[Session, Depends(database_session)]
) -> AdminUser:
    token = request.cookies.get(COOKIE, "")
    row = session.get(AdminSession, token_hash(request, token)) if token else None
    if row is None or _aware(row.expires_at) <= request.app.state.clock():
        raise HTTPException(401, "Login required")
    user = session.get(AdminUser, row.user_id)
    if user is None or not user.active:
        raise HTTPException(401, "Login required")
    return user


def administrator(user: Annotated[AdminUser, Depends(current_user)]) -> AdminUser:
    if user.role != "admin":
        raise HTTPException(403, "Administrator role required")
    return user
