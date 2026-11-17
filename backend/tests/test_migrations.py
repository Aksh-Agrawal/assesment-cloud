import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from backend.app.db.session import create_database_engine


def test_fresh_sqlite_migration_and_repeat_upgrade(tmp_path: Path) -> None:
    database_url = f"sqlite+pysqlite:///{(tmp_path / 'migration.db').as_posix()}"
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = database_url

    command.upgrade(config, "head")
    command.upgrade(config, "head")

    engine = create_database_engine(database_url)
    inspector = inspect(engine)
    assert {
        "alembic_version",
        "attempts",
        "attempt_responses",
        "devices",
        "pairing_sessions",
        "device_credentials",
    } <= set(inspector.get_table_names())
    engine.dispose()


@pytest.mark.parametrize("dialect", ["sqlite", "postgres"])
def test_student_migration_preserves_existing_attempt_and_responses(tmp_path, dialect):
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy import MetaData, Table, select

    url = f"sqlite:///{(tmp_path / 'legacy.db').as_posix()}"
    if dialect == "postgres":
        from sqlalchemy.engine import make_url
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if not parsed.drivername.startswith("postgresql") or "test" not in (parsed.database or "").lower():
            pytest.fail("Only disposable test databases may be reset")
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    if dialect == "postgres":
        command.downgrade(config, "base")
    command.upgrade(config, "3244d8fd3de0")
    engine = create_database_engine(url)
    metadata = MetaData()
    attempts = Table("attempts", metadata, autoload_with=engine)
    responses = Table("attempt_responses", metadata, autoload_with=engine)
    now = datetime.now(UTC)
    with engine.begin() as connection:
        result = connection.execute(attempts.insert().values(
            device_attempt_id=uuid4() if dialect == "postgres" else uuid4().hex, payload_version=1, profile_id="legacy-local",
            server_user_id="unverified", question_set_id="legacy-pack", question_set_version=7,
            marking_correct=4, marking_wrong=-1, marking_skip=0, started_at=now,
            completed_at=now, duration_ms=2000, score=4, payload_hash="a" * 64, created_at=now,
        ))
        connection.execute(responses.insert().values(
            attempt_id=result.inserted_primary_key[0], device_response_id="legacy-answer",
            question_id="q1", selected_key="A", confidence="sure", is_correct=True,
            response_time_ms=1200, marked_review=False,
        ))
        before = dict(connection.execute(select(attempts)).mappings().one())
        answers = dict(connection.execute(select(responses)).mappings().one())
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    updated = Table("attempts", MetaData(), autoload_with=engine)
    with engine.connect() as connection:
        after = dict(connection.execute(select(updated)).mappings().one())
        assert {key: after[key] for key in before} == before
        assert connection.execute(select(responses)).mappings().one() == answers
        assert after["study_profile_id"] is None
        assert after["ownership_state"] == "legacy_unclaimed"
        assert after["source"] == "device"
    from sqlalchemy.orm import Session

    from backend.app.db.models import StudentAccount
    with Session(engine) as session:
        session.add(StudentAccount(id=uuid4(), email="guard@test", display_name="Guard",
                    status="active", created_at=now, updated_at=now))
        session.commit()
    with pytest.raises(RuntimeError, match="Student data exists"):
        command.downgrade(config, "3244d8fd3de0")
    with Session(engine) as session:
        assert session.query(StudentAccount).count() == 1
        session.query(StudentAccount).delete()
        session.commit()
    if dialect == "postgres":
        command.check(config)
    engine.dispose()


@pytest.mark.parametrize("dialect", ["sqlite", "postgres"])
def test_phase2_student_data_survives_profile_link_migration(tmp_path, dialect):
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session

    from backend.app.db.models import StudentAccount, StudyProfile

    url = f"sqlite:///{(tmp_path / 'phase2.db').as_posix()}"
    if dialect == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if not parsed.drivername.startswith("postgresql") or "test" not in (parsed.database or "").lower():
            pytest.fail("Only disposable test databases may be reset")
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    if dialect == "postgres":
        command.downgrade(config, "base")
    command.upgrade(config, "20261028_01")
    engine = create_database_engine(url)
    account_id, profile_id, now = uuid4(), uuid4(), datetime.now(UTC)
    with Session(engine) as session:
        session.add(StudentAccount(id=account_id, email="phase2@test", display_name="Phase 2",
                                   status="active", created_at=now, updated_at=now))
        session.flush()
        session.add(StudyProfile(id=profile_id, account_id=account_id, name="NEET",
                                 exam_context="NEET", status="active", created_at=now, updated_at=now))
        session.commit()
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    assert {"profile_link_sessions", "profile_device_links"} <= set(inspect(engine).get_table_names())
    with Session(engine) as session:
        assert session.get(StudentAccount, account_id).email == "phase2@test"
        assert session.get(StudyProfile, profile_id).account_id == account_id
    if dialect == "postgres":
        command.check(config)
    # An empty Phase 3 schema can roll back while retaining all Phase 2 records.
    command.downgrade(config, "20261028_01")
    with Session(engine) as session:
        assert session.get(StudyProfile, profile_id).name == "NEET"
        session.execute(StudyProfile.__table__.delete())
        session.execute(StudentAccount.__table__.delete())
        session.commit()
    command.upgrade(config, "head")
    engine.dispose()


@pytest.mark.parametrize("dialect", ["sqlite", "postgres"])
def test_phase3_upgrade_preserves_links_and_guards_library_downgrade(tmp_path, dialect):
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy import text
    from sqlalchemy.engine import make_url
    from sqlalchemy.orm import Session

    from backend.app.db.models import ProfileDeviceLink, StudentAccount, StudyProfile

    url = f"sqlite:///{(tmp_path / 'phase3.db').as_posix()}"
    if dialect == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if not parsed.drivername.startswith("postgresql") or "test" not in (parsed.database or "").lower():
            pytest.fail("Only disposable test databases may be reset")
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    if dialect == "postgres":
        command.downgrade(config, "base")
    command.upgrade(config, "20261028_02")
    engine = create_database_engine(url)
    account_id, profile_id, link_id, now = uuid4(), uuid4(), uuid4(), datetime.now(UTC)
    with Session(engine) as session:
        session.add(StudentAccount(id=account_id, email="phase3@test", display_name="Phase 3",
            status="active", created_at=now, updated_at=now))
        from types import SimpleNamespace

        from sqlalchemy import MetaData, Table
        # Seed the historical schema through reflection, not the newer ORM columns.
        historical_devices = Table("devices", MetaData(), autoload_with=engine)
        identity = uuid4() if dialect == "postgres" else uuid4().hex
        device = SimpleNamespace(id=session.execute(historical_devices.insert().values(
            device_id=identity, display_name="Phase 3 Pi", status="active", created_at=now
        )).inserted_primary_key[0])
        session.add(StudyProfile(id=profile_id, account_id=account_id, name="NEET", exam_context="NEET",
            status="active", created_at=now, updated_at=now))
        session.flush()
        historical_links = Table("profile_device_links", MetaData(), autoload_with=engine)
        historical_ids = tuple(
            value if dialect == "postgres" else value.hex
            for value in (link_id, account_id, profile_id)
        )
        session.execute(historical_links.insert().values(
            id=historical_ids[0], student_account_id=historical_ids[1],
            study_profile_id=historical_ids[2], device_id=device.id, local_profile_id="old-local",
            status="active", created_at=now, updated_at=now,
        ))
        session.commit()
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with Session(engine) as session:
        assert session.get(ProfileDeviceLink, link_id).local_profile_id == "old-local"
        assert session.get(StudyProfile, profile_id).name == "NEET"
    if dialect == "postgres":
        command.check(config)
        with engine.connect() as con:
            assert con.execute(text("SELECT count(*) FROM pg_class WHERE relname IN "
                "('library_selections','profile_content_deliveries','student_library_publications') "
                "AND relrowsecurity")).scalar() == 3
    command.downgrade(config, "20261028_02")
    with Session(engine) as session:
        assert session.execute(
            historical_links.select().where(historical_links.c.id == historical_ids[0])
        ).one().status == "active"
        session.execute(historical_links.delete())
        session.query(StudyProfile).delete()
        session.query(StudentAccount).delete()
        session.execute(historical_devices.delete())
        session.commit()
    command.upgrade(config, "head")
    engine.dispose()


@pytest.mark.parametrize("dialect", ["sqlite", "postgres"])
def test_phase4_attempts_survive_browser_practice_migration(tmp_path, dialect):
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy import MetaData, Table, select, text
    from sqlalchemy.engine import make_url

    url = f"sqlite:///{(tmp_path / 'phase4.db').as_posix()}"
    if dialect == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if not parsed.drivername.startswith("postgresql") or "test" not in (parsed.database or "").lower():
            pytest.fail("Only disposable test databases may be reset")
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    if dialect == "postgres":
        command.downgrade(config, "base")
    command.upgrade(config, "20261029_01")
    engine = create_database_engine(url)
    attempts = Table("attempts", MetaData(), autoload_with=engine)
    now = datetime.now(UTC)
    with engine.begin() as con:
        con.execute(attempts.insert().values(
            device_attempt_id=uuid4() if dialect == "postgres" else uuid4().hex, payload_version=1,
            profile_id="legacy-profile", server_user_id="not-owner", question_set_id="old-content",
            question_set_version=3, marking_correct=4, marking_wrong=-1, marking_skip=0,
            started_at=now, completed_at=now, duration_ms=100, score=4, payload_hash="b"*64,
            created_at=now))
        before = dict(con.execute(select(attempts)).mappings().one())
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    current = Table("attempts", MetaData(), autoload_with=engine)
    with engine.connect() as con:
        after = dict(con.execute(select(current)).mappings().one())
        assert {key: after[key] for key in before} == before
        assert after["result_snapshot"] is None and after["study_profile_id"] is None
        assert after["source"] == "device" and after["ownership_state"] == "legacy_unclaimed"
        if dialect == "postgres":
            assert con.execute(text("SELECT relrowsecurity FROM pg_class WHERE relname='practice_sessions'")).scalar()
    if dialect == "postgres":
        command.check(config)
    command.downgrade(config, "20261029_01")
    with engine.connect() as con:
        assert dict(con.execute(select(attempts)).mappings().one()) == before
    command.upgrade(config, "head")
    engine.dispose()


@pytest.mark.parametrize("dialect", ["sqlite", "postgres"])
def test_phase5_to_institutes_preserves_legacy_evidence_and_private_tables(tmp_path, dialect):
    from datetime import UTC, datetime
    from uuid import uuid4

    from sqlalchemy import MetaData, Table, select, text
    from sqlalchemy.engine import make_url
    url = f"sqlite:///{(tmp_path / 'phase5.db').as_posix()}"
    if dialect == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if not parsed.drivername.startswith("postgresql") or "test" not in (parsed.database or "").lower():
            pytest.fail("Disposable test database required")
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    if dialect == "postgres":
        command.downgrade(config,"base")
    command.upgrade(config,"20261029_02")
    engine = create_database_engine(url)
    attempt = Table("attempts", MetaData(), autoload_with=engine)
    response = Table("attempt_responses", MetaData(), autoload_with=engine)
    now = datetime.now(UTC)
    with engine.begin() as c:
        key = c.execute(attempt.insert().values(device_attempt_id=uuid4() if dialect=="postgres" else uuid4().hex,
            payload_version=1,profile_id="legacy",question_set_id="old",question_set_version=1,
            marking_correct=4,marking_wrong=-1,marking_skip=0,started_at=now,completed_at=now,
            duration_ms=10,score=4,payload_hash="f"*64,created_at=now)).inserted_primary_key[0]
        c.execute(response.insert().values(attempt_id=key,device_response_id="old-response",question_id="old-q",
            selected_key="A",confidence="sure",is_correct=True,response_time_ms=10,marked_review=False))
        before = dict(c.execute(select(attempt)).mappings().one())
        before_response = dict(c.execute(select(response)).mappings().one())
    command.upgrade(config,"head")
    command.upgrade(config,"head")
    after_table = Table("attempts",MetaData(),autoload_with=engine)
    with engine.connect() as c:
        after = dict(c.execute(select(after_table)).mappings().one())
        assert {k:after[k] for k in before}==before
        assert after["institute_assignment_id"] is None
        assert dict(c.execute(select(response)).mappings().one())==before_response
        if dialect=="postgres":
            tables=c.execute(text("SELECT relname,relrowsecurity FROM pg_class WHERE relname LIKE 'institute%' AND relkind='r'")).all()
            assert len(tables)==8 and all(secure for _,secure in tables)
    command.downgrade(config,"20261029_02")
    with engine.connect() as c:
        assert dict(c.execute(select(attempt)).mappings().one())==before
        assert dict(c.execute(select(response)).mappings().one())==before_response
    command.upgrade(config,"head")
    if dialect=="postgres":
        command.check(config)
    engine.dispose()
