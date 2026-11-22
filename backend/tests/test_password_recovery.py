"""Disposable identity tests; no environment database or email provider is used."""

import json
import ssl
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from backend.app.api.routes.student import ForgotPassword, Login, ResetPassword, reset_password
from backend.app.config import Settings
from backend.app.db.models import (
    Base,
    StudentAccount,
    StudentPasswordCredential,
    StudentSession,
    StudyProfile,
)
from backend.app.services.auth import password_hash, token_hash
from backend.app.services.password_recovery import (
    ACCEPTED,
    complete_reset,
    configured_delivery,
    replace_password,
    request_reset,
    reset_hash,
    reset_url,
)
from backend.app.services.student_auth import (
    COOKIE,
    PasswordAuthentication,
    current_student,
    start_session,
)
from backend.tools.recover_student_account import intended_account, main

PASSWORD = " existing-password-123 "
NEW = "new-recovery-password-456"


@pytest.fixture
def recovery(tmp_path):
    engine = create_engine("sqlite:///" + (tmp_path / "identity.db").as_posix())
    Base.metadata.create_all(engine)
    now = datetime(2026, 11, 22, tzinfo=UTC)
    sent = []
    settings = Settings(database_url=str(engine.url), public_frontend_url="https://student.example.test")
    state = SimpleNamespace(settings=settings, auth_secret=b"synthetic-test-secret" * 3,
                            session_factory=sessionmaker(engine, expire_on_commit=False),
                            clock=lambda: now, password_reset_delivery=lambda email, url: sent.append((email, url)))
    request = SimpleNamespace(app=SimpleNamespace(state=state), cookies={})
    with sessionmaker(engine, expire_on_commit=False)() as session:
        accounts = [StudentAccount(id=uuid4(), email=email, display_name="Synthetic", status="active",
                                   created_at=now, updated_at=now) for email in ("a@example.test", "b@example.test")]
        session.add_all(accounts)
        session.flush()
        for account in accounts:
            session.add(StudentPasswordCredential(account_id=account.id, password_hash=password_hash(PASSWORD)))
            session.add(StudyProfile(id=uuid4(), account_id=account.id, name="Existing", exam_context="JEE Main",
                                     status="active", created_at=now, updated_at=now))
        session.commit()
        yield SimpleNamespace(engine=engine, session=session, request=request, state=state, sent=sent,
                              a=accounts[0], b=accounts[1], now=now)
    engine.dispose()


def issue(c, account=None):
    assert request_reset(c.request, c.session, (account or c.a).email) == {"message": ACCEPTED}
    return parse_qs(urlsplit(c.sent[-1][1]).fragment)["token"][0]


def authenticate(c, password=PASSWORD, email=None):
    return PasswordAuthentication().authenticate(c.session, email or c.a.email, password, password_hash("dummy-password-123"))


def snapshot(c):
    # Exact row values in every non-auth table, including historical evidence,
    # object references, device links, resources, selections and assignments.
    return {table.name: [tuple(row) for row in c.session.execute(select(table))]
            for table in Base.metadata.sorted_tables
            if table.name not in {"student_sessions", "student_password_credentials"}}


def test_existing_login_password_whitespace_wrong_unknown_disabled(recovery):
    c = recovery
    assert authenticate(c).id == c.a.id
    assert authenticate(c, PASSWORD.strip()) is None
    assert authenticate(c, "wrong") is None
    assert authenticate(c, email="missing@example.test") is None
    c.a.status = "disabled"
    c.session.commit()
    assert authenticate(c) is None
    assert Login(email=" A@EXAMPLE.TEST ", password=PASSWORD).password == PASSWORD
    assert ForgotPassword(email=" A@EXAMPLE.TEST ").email == c.a.email


def test_reset_preserves_identity_and_revokes_only_intended_account(recovery):
    c = recovery
    before = snapshot(c)
    old_session = start_session(c.request, c.session, c.a)
    other_session = start_session(c.request, c.session, c.b)
    first, sibling = issue(c), issue(c)
    assert "token=" not in urlsplit(c.sent[0][1]).query
    assert all(first not in row.token_hash for row in c.session.scalars(select(StudentSession)))
    c.request.cookies[COOKIE] = first
    with pytest.raises(HTTPException):
        current_student(c.request, c.session)
    response = Response()
    result = reset_password(ResetPassword(token=first, password=NEW, confirmation=NEW), c.request, response, c.session)
    assert "Password updated" in result["message"]
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert authenticate(c, PASSWORD) is None
    assert authenticate(c, NEW).id == c.a.id
    c.request.cookies[COOKIE] = old_session
    with pytest.raises(HTTPException):
        current_student(c.request, c.session)
    c.request.cookies[COOKIE] = other_session
    assert current_student(c.request, c.session).id == c.b.id
    for token in (first, sibling, other_session):
        with pytest.raises(HTTPException) as rejected:
            complete_reset(c.request, c.session, token, PASSWORD)
        assert rejected.value.status_code == 400
    assert snapshot(c) == before


def test_expired_token_does_not_change_credential(recovery):
    c = recovery
    token = issue(c)
    c.state.clock = lambda: c.now + timedelta(seconds=900)
    with pytest.raises(HTTPException):
        complete_reset(c.request, c.session, token, NEW)
    assert authenticate(c).id == c.a.id


def test_unknown_disabled_missing_and_throttled_requests_have_identical_response(recovery):
    c = recovery
    for _ in range(4):
        assert request_reset(c.request, c.session, c.a.email) == {"message": ACCEPTED}
    assert len(c.sent) == 3
    for email in ("missing@example.test", c.b.email):
        c.b.status = "disabled"
        c.session.commit()
        assert request_reset(c.request, c.session, email) == {"message": ACCEPTED}
    assert len(c.sent) == 3


def test_delivery_disabled_and_failed_never_expose_tokens(recovery, caplog):
    c = recovery
    c.state.password_reset_delivery = None
    assert request_reset(c.request, c.session, c.a.email) == {"message": ACCEPTED}
    assert c.session.scalars(select(StudentSession)).all() == []
    def fail(_email, _url):
        raise RuntimeError("secret-provider-password " + _url)
    c.state.password_reset_delivery = fail
    assert request_reset(c.request, c.session, c.a.email) == {"message": ACCEPTED}
    assert c.session.scalars(select(StudentSession)).all() == []
    assert "secret-provider-password" not in caplog.text
    assert "token=" not in caplog.text


def test_http_delivery_is_scheduled_after_generic_response(recovery):
    c = recovery
    queued = []
    result = request_reset(c.request, c.session, c.a.email,
                           enqueue=lambda operation, *args: queued.append((operation, args)))
    assert result == {"message": ACCEPTED} and not c.sent
    assert len(queued) == 1
    operation, args = queued[0]
    operation(*args)
    assert len(c.sent) == 1


def test_operator_identity_mismatch_and_atomic_replacement(recovery):
    c = recovery
    before = snapshot(c)
    issue(c)
    with pytest.raises(ValueError):
        intended_account(c.session, c.a.id, c.b.email)
    account = intended_account(c.session, c.a.id, c.a.email)
    replace_password(c.session, account, NEW)
    c.session.commit()
    assert authenticate(c, NEW).id == c.a.id
    assert authenticate(c, email=c.b.email).id == c.b.id
    assert c.session.scalars(select(StudentSession).where(StudentSession.account_id == c.a.id)).all() == []
    assert snapshot(c) == before


def test_operator_dry_run_and_noninteractive_apply_rejected(recovery, monkeypatch, capsys):
    c = recovery
    monkeypatch.setenv("DATABASE_URL", str(c.engine.url))
    before = snapshot(c)
    assert main(["--account-id", str(c.a.id), "--email", c.a.email, "--dry-run"]) == 0
    assert "DRY RUN" in capsys.readouterr().out
    assert snapshot(c) == before
    with pytest.raises(SystemExit):
        main(["--account-id", str(c.a.id), "--email", c.a.email, "--apply"])


@pytest.mark.parametrize("url", ["https://user:secret@example.test", "https://example.test?redirect=bad", "https://example.test#bad"])
def test_reset_url_rejects_unsafe_configuration(url):
    with pytest.raises(ValueError):
        reset_url(SimpleNamespace(public_frontend_url=url, environment="production"), "synthetic")


def test_email_requires_explicit_verified_provider_and_short_expiry():
    assert configured_delivery(Settings(database_url="sqlite://")) is None
    with pytest.raises(ValueError):
        configured_delivery(Settings(database_url="sqlite://", recovery_email_verified=True))
    with pytest.raises(ValueError):
        Settings(database_url="sqlite://", password_reset_ttl_seconds=86400)


@pytest.mark.parametrize("tls_fails", [False, True])
def test_smtp_requires_verified_tls_and_has_no_cleartext_fallback(monkeypatch, tls_fails):
    events = []
    class SMTP:
        def __init__(self, host, port, timeout):
            assert host == "smtp.example.test" and port == 587 and timeout == 10
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            pass
        def starttls(self, context):
            assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
            events.append("tls")
            if tls_fails:
                raise ssl.SSLError("synthetic TLS failure")
        def login(self, _user, _password):
            events.append("login")
        def send_message(self, message):
            assert message["To"] == "synthetic@example.test"
            events.append("send")
    monkeypatch.setattr("backend.app.services.password_recovery.smtplib.SMTP", SMTP)
    settings = Settings(database_url="sqlite://", recovery_email_verified=True,
                        recovery_smtp_host="smtp.example.test", recovery_smtp_user="synthetic-user",
                        recovery_smtp_password="synthetic-provider-password", recovery_smtp_from="sender@example.test")
    delivery = configured_delivery(settings)
    if tls_fails:
        with pytest.raises(ssl.SSLError):
            delivery("synthetic@example.test", "https://student.example.test/reset-password#token=synthetic")
        assert events == ["tls"]
    else:
        delivery("synthetic@example.test", "https://student.example.test/reset-password#token=synthetic")
        assert events == ["tls", "login", "send"]


def test_account_injection_password_mismatch_and_namespaces(recovery):
    c = recovery
    token = issue(c)
    with pytest.raises(ValueError):
        ResetPassword(token=token, password=NEW, confirmation=NEW, account_id=str(c.b.id))
    with pytest.raises(HTTPException):
        reset_password(ResetPassword(token=token, password=NEW, confirmation=PASSWORD), c.request, Response(), c.session)
    assert authenticate(c).id == c.a.id
    assert len(reset_hash(c.request, token)) == 64
    assert reset_hash(c.request, token).startswith("r")
    assert reset_hash(c.request, token) != token_hash(c.request, "student:" + token)
    assert "token" not in json.dumps(request_reset(c.request, c.session, "unknown@example.test"))
