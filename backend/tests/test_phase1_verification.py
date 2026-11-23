"""Phase 1 release gates: full-domain retention and real HTTP readiness.

The database fixture creates a new database per PostgreSQL case. It never uses
the application's DATABASE_URL. Run connected cases through the guarded runner.
"""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi.testclient import TestClient

from backend.app.api.routes.health import health, readiness
from backend.app.config import Settings
from backend.app.main import create_app
from backend.tests.test_database_stabilization import database as database
from backend.tests.test_database_stabilization import seed_evidence
from shared.validator import validate_pack_bytes


def seed_domain(engine):
    """Seed the deployed schema by reflection, including immutable pack bytes."""
    seed_evidence(engine)
    metadata = sa.MetaData()
    names = (
        "student_accounts", "student_password_credentials", "student_sessions", "study_profiles",
        "devices", "device_credentials", "account_device_links", "profile_device_links",
        "subjects", "chapters", "question_sets", "question_packs", "content_versions",
        "student_library_publications", "saved_library_items", "library_selections",
        "profile_content_deliveries", "practice_sessions", "mobile_upload_sessions",
        "attempts", "attempt_responses",
    )
    tables = {name: sa.Table(name, metadata, autoload_with=engine) for name in names}
    now = datetime.now(UTC)
    data = Path("content/sample_biology.json").read_bytes()
    valid = validate_pack_bytes(data)
    content = json.loads(data)
    def uid():
        return uuid4() if engine.dialect.name == "postgresql" else uuid4().hex

    account, profile, archived, link, selection, account_link = (uid() for _ in range(6))
    with engine.begin() as connection:
        def put(table_name, **values):
            return connection.execute(tables[table_name].insert().values(**values)).inserted_primary_key[0]

        put("student_accounts", id=account, email="phase1-retained@test", display_name="Retained",
            status="active", created_at=now, updated_at=now)
        put("student_password_credentials", account_id=account, password_hash="test-only-opaque-hash")
        put("student_sessions", token_hash="a" * 64, account_id=account, expires_at=now + timedelta(days=1))
        for identifier, status in ((profile, "active"), (archived, "archived")):
            put("study_profiles", id=identifier, account_id=account, name=status,
                exam_context="NEET", status=status, created_at=now, updated_at=now)
        device = put("devices", device_id=uid(), status="active", created_at=now)
        put("device_credentials", device_id=device, credential_id="phase1-test-device",
            secret_hash="b" * 64, status="active", created_at=now)
        put("account_device_links", id=account_link, account_id=account, device_id=device,
            status="active", created_at=now)
        put("profile_device_links", id=link, student_account_id=account, study_profile_id=profile,
            device_id=device, local_profile_id="retained-local", status="active",
            created_at=now, updated_at=now)
        subject = put("subjects", name=valid.question_set.subject)
        chapter = put("chapters", subject_id=subject, name=valid.question_set.chapter)
        put("question_sets", set_id=valid.question_set.id, chapter_id=chapter,
            title=valid.question_set.title, archived=False)
        pack = put("question_packs", set_id=valid.question_set.id, version=valid.question_set.version,
            title=valid.question_set.title, subject=valid.question_set.subject,
            chapter=valid.question_set.chapter, schema_version=valid.schema_version,
            question_count=len(valid.question_set.questions), sha256=valid.sha256,
            size_bytes=len(data), storage_path=f"pack-{valid.sha256}.json", is_active=True,
            published_at=now, created_at=now)
        put("content_versions", set_id=valid.question_set.id, version=valid.question_set.version,
            state="PUBLISHED", data=data, pack_id=pack, created_at=now)
        put("student_library_publications", pack_id=pack, enabled=True, updated_at=now)
        put("saved_library_items", account_id=account, set_id=valid.question_set.id,
            status="saved", created_at=now, updated_at=now)
        put("library_selections", id=selection, student_account_id=account, study_profile_id=profile,
            set_id=valid.question_set.id, status="active", version_policy="latest_available",
            created_at=now, updated_at=now)
        put("profile_content_deliveries", id=uid(), selection_id=selection, link_id=link,
            status="installed", operation="install", revision=3, acknowledged_pack_id=pack,
            device_seen_at=now, completed_at=now, created_at=now, updated_at=now)
        put("practice_sessions", id=uid(), student_account_id=account, study_profile_id=profile,
            pack_id=pack, content_snapshot=content, question_order=[q["id"] for q in content["questions"]],
            progress={"phase": "question", "responses": []}, status="in_progress", revision=2,
            started_at=now, updated_at=now)
        put("mobile_upload_sessions", id=uid(), token_hash="c" * 64, student_account_id=account,
            study_profile_id=profile, device_id=device, link_id=link, status="waiting_for_phone",
            expires_at=now + timedelta(minutes=15), created_at=now)
        put("attempts", device_attempt_id=uid(), study_profile_id=archived, ownership_state="owned",
            source="device", authenticated_device_id=device, payload_version=1, profile_id="archived-local",
            question_set_id=valid.question_set.id, question_set_version=valid.question_set.version,
            marking_correct=4, marking_wrong=-1, marking_skip=0, started_at=now, completed_at=now,
            duration_ms=0, score=0, payload_hash="d" * 64, created_at=now)
    return names


def domain_snapshot(engine, names):
    with engine.connect() as connection:
        metadata = sa.MetaData()
        result = {}
        for name in names:
            table = sa.Table(name, metadata, autoload_with=connection)
            rows = connection.execute(sa.select(table).order_by(*table.primary_key.columns)).mappings()
            # Phase 4 only adds assignment settings. Preserve every pre-existing
            # column exactly; migration-specific tests cover the additive defaults.
            added = {"assignment_type", "accept_late", "max_score", "subject"} if name == "institute_assignments" else set()
            result[name] = [{k: v for k, v in row.items() if k not in added} for row in rows]
        return result


def test_phase1_complete_domain_preservation(database):
    engine, config = database
    names = seed_domain(engine)
    before = domain_snapshot(engine, names)
    assert all(before.values()), "Every retention table must contain test evidence"
    for revision in ("20261120_01", "20261120_02", "head"):
        command.upgrade(config, revision)
        assert domain_snapshot(engine, names) == before
    command.check(config)
    command.downgrade(config, "20261117_01")
    assert domain_snapshot(engine, names) == before
    command.upgrade(config, "head")
    assert domain_snapshot(engine, names) == before
    if engine.dialect.name == "postgresql":
        with engine.connect() as connection:
            assert connection.scalar(sa.text(
                "SELECT count(*) FROM pg_constraint WHERE connamespace='public'::regnamespace "
                "AND NOT convalidated"
            )) == 0
            assert connection.scalar(sa.text(
                "SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid "
                "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND NOT i.indisvalid"
            )) == 0


def test_phase1_readiness_database_transition(database):
    """Route logic against the real fixture engine; no TestClient substitutes."""
    engine, config = database
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    postgres = engine.dialect.name == "postgresql"
    for revision, current in ((None, False), ("20261120_01", False), ("20261120_02", False), ("20261122_01", False), ("20261122_02", False), ("20261122_03", True)):
        if revision:
            command.upgrade(config, revision)
        assert health() == {"status": "ok"}
        response = readiness(request)
        assert response.status_code == (503 if postgres and not current else 200)
        assert json.loads(response.body)["migration"] == (
            "current" if postgres and current else "outdated" if postgres else "not_managed"
        )


def test_phase1_health_readiness_http_transition(database, tmp_path, monkeypatch):
    engine, config = database
    if engine.dialect.name == "sqlite":
        from backend.app.db.models import Base
        # This test advances Alembic itself; development create_all must not
        # create future tables before their migrations run.
        monkeypatch.setattr(Base.metadata, "create_all", lambda _engine: None)
    app = create_app(Settings(database_url=config.attributes["database_url"],
                              content_storage_path=tmp_path / "objects"))
    postgres = engine.dialect.name == "postgresql"
    try:
        with TestClient(app) as client:
            for revision, current in ((None, False), ("20261120_01", False), ("20261120_02", False), ("20261122_01", False), ("20261122_02", False), ("20261122_03", True)):
                if revision:
                    command.upgrade(config, revision)
                assert client.get("/health").json() == {"status": "ok"}
                assert client.get("/health").status_code == 200
                response = client.get("/ready")
                assert response.status_code == (503 if postgres and not current else 200)
                body = response.json()
                assert body["database"] == "ok"
                assert body["migration"] == (
                    "current" if postgres and current else "outdated" if postgres else "not_managed"
                )
                assert set(body) == {"status", "database", "version", "migration"}
            command.downgrade(config, "20261117_01")
            assert client.get("/health").status_code == 200
            assert client.get("/ready").status_code == (503 if postgres else 200)
    finally:
        app.state.engine.dispose()


def test_phase1_readiness_unavailable_is_safe():
    class Unavailable:
        def connect(self):
            raise RuntimeError("private-database-url secret-key")

    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=Unavailable())))
    response = readiness(request)
    assert response.status_code == 503
    assert json.loads(response.body)["database"] == "unavailable"
    assert b"private-database" not in response.body and b"secret-key" not in response.body
    assert health() == {"status": "ok"}


@pytest.mark.parametrize("database", ["postgres"], indirect=True)
def test_phase1_immutable_evidence(database):
    engine, config = database
    names = seed_domain(engine)
    before = domain_snapshot(engine, names)
    command.upgrade(config, "20261120_02")
    metadata = sa.MetaData()
    packs = sa.Table("question_packs", metadata, autoload_with=engine)
    versions = sa.Table("content_versions", metadata, autoload_with=engine)
    attempts = sa.Table("attempts", metadata, autoload_with=engine)
    for table, mutation in (
        (packs, {"sha256": "0" * 64}),
        (versions, {"data": b"modified published content"}),
        (attempts, {"question_set_version": 999}),
    ):
        with engine.connect() as connection:
            with pytest.raises(sa.exc.IntegrityError), connection.begin():
                connection.execute(table.update().values(**mutation))
    assert domain_snapshot(engine, names) == before
