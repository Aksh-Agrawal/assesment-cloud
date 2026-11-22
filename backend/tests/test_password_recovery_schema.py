"""Recovery on the deployed revision, preserving populated domain records."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from alembic.script import ScriptDirectory
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.app.config import Settings
from backend.app.db.models import StudentAccount, StudentPasswordCredential
from backend.app.services.auth import password_hash, verify_password
from backend.app.services.password_recovery import complete_reset, request_reset
from backend.tests.test_database_stabilization import database as database
from backend.tests.test_phase1_verification import domain_snapshot, seed_domain


def test_recovery_at_deployed_revision_preserves_populated_domain(database):
    engine, config = database
    script = ScriptDirectory.from_config(config)
    assert script.get_heads() == ["20261122_03"]
    assert "20261117_01" in {revision.revision for revision in script.walk_revisions()}
    names = tuple(name for name in seed_domain(engine)
                  if name not in {"student_password_credentials", "student_sessions"})
    before = domain_snapshot(engine, names)
    sent = []
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(
        auth_secret=b"synthetic-recovery-schema-secret" * 2, clock=lambda: datetime.now(UTC),
        session_factory=sessionmaker(engine, expire_on_commit=False),
        settings=Settings(database_url=str(engine.url), public_frontend_url="https://student.example.test"),
        password_reset_delivery=lambda email, url: sent.append(url),
    )))
    with sessionmaker(engine, expire_on_commit=False)() as session:
        account = session.scalar(select(StudentAccount))
        credential = session.get(StudentPasswordCredential, account.id)
        credential.password_hash = password_hash("old-schema-password-123")
        session.commit()
        request_reset(request, session, account.email)
        token = parse_qs(urlsplit(sent[0]).fragment)["token"][0]
        complete_reset(request, session, token, "new-schema-password-456")
        session.refresh(credential)
        assert verify_password("new-schema-password-456", credential.password_hash)
        assert not verify_password("old-schema-password-123", credential.password_hash)
    assert domain_snapshot(engine, names) == before
    # Two independent connections race sibling capabilities. Exactly one may
    # change the password; the losing request must fail after the owner lock.
    with sessionmaker(engine, expire_on_commit=False)() as session:
        request_reset(request, session, account.email)
        request_reset(request, session, account.email)
    tokens = [parse_qs(urlsplit(url).fragment)["token"][0] for url in sent[-2:]]
    barrier = Barrier(2)
    def consume(token):
        with sessionmaker(engine, expire_on_commit=False)() as session:
            barrier.wait(timeout=10)
            try:
                complete_reset(request, session, token, "concurrent-schema-password-789")
                return True
            except HTTPException as error:
                assert error.status_code == 400
                return False
    with ThreadPoolExecutor(max_workers=2) as workers:
        assert sorted(workers.map(consume, tokens)) == [False, True]
    assert domain_snapshot(engine, names) == before
