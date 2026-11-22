"""Replaceable student authentication adapter and separate opaque sessions."""

import secrets
from datetime import timedelta
from typing import Annotated, Protocol

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.api.dependencies import database_session
from backend.app.db.models import StudentAccount, StudentPasswordCredential, StudentSession
from backend.app.services.auth import password_hash, token_hash, verify_password
from backend.app.services.pairing import _aware

COOKIE = "assessment_student_session"


class StudentAuthentication(Protocol):
    def enroll(self, session: Session, account: StudentAccount, password: str) -> None: ...
    def authenticate(
        self, session: Session, email: str, password: str, dummy_hash: str
    ) -> StudentAccount | None: ...


class PasswordAuthentication:
    def enroll(self, session, account, password):
        session.add(
            StudentPasswordCredential(account_id=account.id, password_hash=password_hash(password))
        )

    def authenticate(self, session, email, password, dummy_hash):
        # Serialize credential verification/session creation with password resets.
        account = session.scalar(select(StudentAccount).where(StudentAccount.email == email)
                                 .with_for_update().execution_options(populate_existing=True))
        credential = session.get(StudentPasswordCredential, account.id) if account else None
        valid = verify_password(password, credential.password_hash if credential else dummy_hash)
        return account if valid and credential and account.status == "active" else None


def start_session(request, session, account):
    token = secrets.token_urlsafe(32)
    session.add(
        StudentSession(
            token_hash=token_hash(request, "student:" + token),
            account_id=account.id,
            expires_at=request.app.state.clock() + timedelta(hours=12),
        )
    )
    session.commit()
    return token


def current_student(
    request: Request, session: Annotated[Session, Depends(database_session)]
) -> StudentAccount:
    token = request.cookies.get(COOKIE)
    row = session.get(StudentSession, token_hash(request, "student:" + token)) if token else None
    if row is None or _aware(row.expires_at) <= request.app.state.clock():
        raise HTTPException(401, "Student login required")
    account = session.get(StudentAccount, row.account_id)
    if account is None or account.status != "active":
        raise HTTPException(401, "Student login required")
    return account
