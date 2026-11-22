"""One-time recovery capabilities in the existing opaque-session store.

Reset rows have a non-hex prefix; ordinary session HMACs are always hexadecimal.
The distinct HMAC purpose also prevents a reset capability authenticating as a session.
No schema change or account recreation is needed on the deployed identity schema.
"""

import logging
import secrets
import smtplib
import ssl
from datetime import timedelta
from email.message import EmailMessage
from urllib.parse import quote, urlsplit

from fastapi import HTTPException
from sqlalchemy import delete, select

from backend.app.db.models import StudentAccount, StudentPasswordCredential, StudentSession
from backend.app.services.auth import password_hash, token_hash

ACCEPTED = "If this address can receive account recovery email, a reset link will arrive shortly."
INVALID = "This reset link is invalid or expired. Request a new link."


def reset_hash(request, token):
    # 252 bits remain, well above the 128-bit security requirement. The reserved
    # non-hex prefix makes the two persisted capability types unambiguous.
    return "r" + token_hash(request, "student-password-reset:" + token)[1:]


def reset_url(settings, token):
    base = settings.public_frontend_url.rstrip("/")
    parsed = urlsplit(base)
    if (parsed.scheme not in {"http", "https"} or not parsed.hostname
            or parsed.username or parsed.password or parsed.query or parsed.fragment
            or (settings.environment == "production" and parsed.scheme != "https")):
        raise ValueError("Recovery requires a trusted PUBLIC_FRONTEND_URL")
    # Fragments never reach HTTP access logs or the Referer header.
    return base + "/reset-password#token=" + quote(token, safe="")


class SmtpResetDelivery:
    def __init__(self, settings):
        self.settings = settings

    def __call__(self, email, url):
        settings = self.settings
        message = EmailMessage()
        message["From"] = settings.recovery_smtp_from
        message["To"] = email
        message["Subject"] = "Reset your Questraa password"
        message.set_content("Use this one-time link to reset your password:\n" + url
                            + "\nIf you did not request this, ignore this email.")
        with smtplib.SMTP(settings.recovery_smtp_host, settings.recovery_smtp_port, timeout=10) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(settings.recovery_smtp_user, settings.recovery_smtp_password)
            smtp.send_message(message)


def configured_delivery(settings):
    if not settings.recovery_email_verified:
        return None
    if not all((settings.recovery_smtp_host, settings.recovery_smtp_user,
                settings.recovery_smtp_password, settings.recovery_smtp_from)):
        raise ValueError("Verified recovery delivery requires complete SMTP configuration")
    reset_url(settings, "configuration-check")
    return SmtpResetDelivery(settings)


def deliver_reset(factory, delivery, email, url, digest):
    try:
        delivery(email, url)
    except Exception:
        try:
            with factory() as cleanup:
                cleanup.execute(delete(StudentSession).where(StudentSession.token_hash == digest))
                cleanup.commit()
        except Exception:
            # A failed cleanup leaves a short-lived capability; never emit SQL,
            # tokens or provider exceptions from an already-sent response.
            pass
        # Provider exceptions can contain credentials, recipients and usable links.
        logging.getLogger("assessment").warning("Password recovery delivery unavailable")


def request_reset(request, session, email, enqueue=None):
    delivery = request.app.state.password_reset_delivery
    if delivery is None:
        # Same response for known, unknown and disabled identities. No dead tokens.
        return {"message": ACCEPTED}
    account = session.scalar(select(StudentAccount).where(StudentAccount.email == email).with_for_update())
    if account is None or account.status != "active":
        return {"message": ACCEPTED}
    credential = session.get(StudentPasswordCredential, account.id)
    if credential is None:
        return {"message": ACCEPTED}
    now = request.app.state.clock()
    session.execute(delete(StudentSession).where(
        StudentSession.account_id == account.id, StudentSession.token_hash.like("r%"),
        StudentSession.expires_at <= now).execution_options(synchronize_session="fetch"))
    # Persisted per-account bound applies across workers; the public response stays
    # identical when throttled. The middleware additionally limits IP request volume.
    pending = list(session.scalars(select(StudentSession.token_hash).where(
        StudentSession.account_id == account.id,
        StudentSession.token_hash.like("r%"), StudentSession.expires_at > now)))
    if len(pending) >= 3:
        return {"message": ACCEPTED}
    token = secrets.token_urlsafe(32)
    digest = reset_hash(request, token)
    url = reset_url(request.app.state.settings, token)
    session.add(StudentSession(token_hash=digest, account_id=account.id,
                              expires_at=now + timedelta(seconds=request.app.state.settings.password_reset_ttl_seconds)))
    session.commit()
    arguments = (request.app.state.session_factory, delivery, account.email,
                 url, digest)
    # HTTP sends the generic response before SMTP runs, avoiding an obvious
    # account-enumeration timing signal from provider latency. Background cleanup
    # owns its session and never reuses a request-scoped connection.
    if enqueue is not None:
        enqueue(deliver_reset, *arguments)
    else:
        deliver_reset(*arguments)
    return {"message": ACCEPTED}


def replace_password(session, account, new_password):
    """Caller holds the account row lock; change only credential and capabilities."""
    credential = session.get(StudentPasswordCredential, account.id)
    if credential is None or account.status != "active":
        raise HTTPException(400, INVALID)
    credential.password_hash = password_hash(new_password)
    session.execute(delete(StudentSession).where(StudentSession.account_id == account.id))


def complete_reset(request, session, token, new_password):
    digest = reset_hash(request, token)
    row = session.get(StudentSession, digest)
    if row is None:
        raise HTTPException(400, INVALID)
    account = session.scalar(select(StudentAccount).where(StudentAccount.id == row.account_id)
                             .with_for_update().execution_options(populate_existing=True))
    # Re-read/consume after acquiring the same owner lock used by login and other
    # resets, so competing sibling tokens cannot both change the credential.
    consumed = session.execute(delete(StudentSession).where(
        StudentSession.token_hash == digest, StudentSession.expires_at > request.app.state.clock()
    ).returning(StudentSession.account_id).execution_options(synchronize_session="fetch")).scalar_one_or_none()
    if account is None or consumed is None or account.status != "active":
        session.rollback()
        raise HTTPException(400, INVALID)
    replace_password(session, account, new_password)
    session.commit()
    return {"message": "Password updated. Log in with your new password."}
