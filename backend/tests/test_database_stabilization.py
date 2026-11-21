"""Phase 1 invariants exercised only against disposable databases."""

import importlib
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from backend.app.db.models import Base
from backend.app.db.session import create_database_engine
from backend.app.services.content import publish_pack_bytes
from backend.tools.database_audit import audit
from shared.reliability import summarize
from shared.validator import validate_pack_bytes


@pytest.fixture(params=["sqlite", "postgres"])
def database(request, tmp_path):
    control = None
    name = "stabilization_test_" + uuid4().hex[:12]
    url = "sqlite:///" + (tmp_path / "stabilization.db").as_posix()
    if request.param == "postgres":
        raw = os.environ.get("WORKFLOW_TEST_ADMIN_URL")
        if not raw:
            pytest.skip("Disposable local WORKFLOW_TEST_ADMIN_URL required")
        parsed = sa.engine.make_url(raw)
        assert parsed.host in {"localhost", "127.0.0.1"}
        assert "test" in (parsed.database or "").lower()
        control = sa.create_engine(parsed, isolation_level="AUTOCOMMIT")
        with control.connect() as connection:
            connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
        url = parsed.set(database=name).render_as_string(hide_password=False)
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    engine = create_database_engine(url)
    try:
        command.upgrade(config, "20261117_01")
        yield engine, config
    finally:
        engine.dispose()
        if control:
            with control.connect() as connection:
                connection.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
            control.dispose()


def seed_evidence(engine):
    metadata = sa.MetaData()
    attempt = sa.Table("attempts", metadata, autoload_with=engine)
    response = sa.Table("attempt_responses", metadata, autoload_with=engine)
    now = datetime.now(UTC)
    with engine.begin() as connection:
        identity = uuid4() if engine.dialect.name == "postgresql" else uuid4().hex
        key = connection.execute(attempt.insert().values(
            device_attempt_id=identity, payload_version=1, profile_id="unclaimed-local",
            question_set_id="historical-offline-pack", question_set_version=3,
            marking_correct=4, marking_wrong=-1, marking_skip=0,
            started_at=now, completed_at=now, duration_ms=20, score=4,
            payload_hash="a" * 64, created_at=now,
        )).inserted_primary_key[0]
        connection.execute(response.insert(), [
            dict(attempt_id=key, device_response_id="graded", question_id="q1",
                 selected_key="A", confidence="sure", is_correct=True,
                 response_time_ms=10, marked_review=False),
            dict(attempt_id=key, device_response_id="skipped", question_id="q2",
                 selected_key=None, confidence=None, is_correct=None,
                 response_time_ms=10, marked_review=False),
            dict(attempt_id=key, device_response_id="legacy", question_id="q3",
                 selected_key="B", confidence=None, is_correct=None,
                 response_time_ms=0, marked_review=False),
        ])
    return attempt, response


def snapshot(engine, tables):
    with engine.connect() as connection:
        return {t.name: [dict(r) for r in connection.execute(sa.select(t).order_by(t.c.id)).mappings()]
                for t in tables}


def test_deployed_upgrade_rerun_rollback_preserves_legacy_evidence(database):
    engine, config = database
    tables = seed_evidence(engine)
    before = snapshot(engine, tables)
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    assert snapshot(engine, tables) == before
    with engine.connect() as connection:
        report = audit(connection)
        assert report["missing_tables"] == report["column_drift"] == report["missing_indexes"] == []
        assert report["missing_checks"] == report["missing_unique_constraints"] == report["missing_foreign_keys"] == []
        assert not any(report["invariants"].values())
        states = {r["observation"]: r["count"] for r in report["response_states"]}
        assert states == {"graded_with_confidence": 1, "skipped": 1, "ungraded": 1}
    assert before["attempts"][0]["study_profile_id"] is None
    assert before["attempts"][0]["ownership_state"] == "legacy_unclaimed"
    command.check(config)
    command.downgrade(config, "20261117_01")
    assert snapshot(engine, tables) == before
    command.upgrade(config, "head")
    assert snapshot(engine, tables) == before


def test_constraints_reject_invalid_new_evidence_and_foreign_keys(database):
    engine, config = database
    attempt, response = seed_evidence(engine)
    command.upgrade(config, "head")
    with engine.connect() as connection:
        if engine.dialect.name == "sqlite":
            connection.execute(sa.text("PRAGMA foreign_keys=ON"))
            connection.commit()
        for table, values in [
            (attempt, {"duration_ms": -1}),
            (attempt, {"ownership_state": "owned"}),
            (attempt, {"source": "invalid"}),
            (response, {"response_time_ms": -1}),
            (response, {"confidence": "confident"}),
            (response, {"selected_key": None, "confidence": "sure"}),
            (response, {"attempt_id": 999999}),
        ]:
            with pytest.raises(IntegrityError), connection.begin():
                connection.execute(table.update().where(table.c.id == 1).values(**values))
        with pytest.raises(IntegrityError), connection.begin():
            original = dict(connection.execute(sa.select(response).where(response.c.id == 1)).mappings().one())
            original.pop("id")
            connection.execute(response.insert().values(**original))


def test_index_migration_can_adopt_prebuilt_indexes(database):
    engine, config = database
    module = importlib.import_module("backend.alembic.versions.20261120_01_database_indexes")
    table, name, columns = module.INDEXES[0]
    with engine.begin() as connection:
        connection.execute(sa.text(f'CREATE INDEX {name} ON {table} ({", ".join(columns)})'))
    command.upgrade(config, "head")
    for table, name, columns in module.INDEXES:
        indexes = {i["name"]: i for i in sa.inspect(engine).get_indexes(table)}
        assert indexes[name]["column_names"] == columns


def test_index_name_collision_fails_without_changing_existing_index(database):
    engine, config = database
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE INDEX ix_question_sets_owner_account ON question_sets (title)"))
    with pytest.raises(RuntimeError, match="unexpected definition"):
        command.upgrade(config, "head")
    indexes = {i["name"]: i for i in sa.inspect(engine).get_indexes("question_sets")}
    assert indexes["ix_question_sets_owner_account"]["column_names"] == ["title"]


def test_failed_publication_never_deletes_a_canonical_artifact(tmp_path):
    data = Path("content/sample_biology.json").read_bytes()
    pack = validate_pack_bytes(data)
    canonical = tmp_path / f"{pack.question_set.id}-v{pack.question_set.version}-{pack.sha256}.json"
    canonical.write_bytes(data)

    class FailedPublisher:
        def scalar(self, _):
            return None  # A transaction racing another publisher's commit.

        def add(self, _):
            pass

        def commit(self):
            raise IntegrityError("insert", {}, RuntimeError("concurrent unique winner"))

        def rollback(self):
            pass

    with pytest.raises(IntegrityError):
        publish_pack_bytes(data, session=FailedPublisher(), storage_root=tmp_path)
    assert canonical.read_bytes() == data
    assert list(tmp_path.iterdir()) == [canonical]


def test_nullable_skipped_and_graded_confidence_remain_distinct_and_deduplicated():
    base = dict(attempt_id="stable-uuid", completed_at="2026-11-20T00:00:00Z", set_id="p")
    rows = [
        {**base, "question_id": "q1", "outcome": "skipped", "confidence": None},
        {**base, "question_id": "q2", "outcome": "ungraded", "confidence": None},
        {**base, "question_id": "q3", "outcome": "correct", "confidence": None},
        {**base, "question_id": "q4", "outcome": "wrong", "confidence": "sure"},
    ]
    result = summarize(rows + rows)["overall"]
    assert result["skipped"] == result["ungraded"] == result["unrated"] == 1
    assert result["graded"] == 2 and result["rated"] == 1
    assert result["accuracy"] == 0.5


def test_metadata_enforces_the_deployed_ownership_contract():
    checks = {c.name for c in Base.metadata.tables["attempts"].constraints}
    assert {"ck_attempt_source", "ck_attempt_ownership"} <= checks


@pytest.mark.parametrize("actual, expected, differs", [
    (sa.DOUBLE_PRECISION(), sa.Float(), False),
    (sa.REAL(), sa.Float(), True),
    (sa.Integer(), sa.Float(), True),
    (sa.String(100), sa.String(100), False),
    (sa.String(50), sa.String(100), True),
    (sa.DateTime(timezone=False), sa.DateTime(timezone=True), True),
])
def test_audit_accepts_postgres_type_aliases_but_rejects_real_drift(monkeypatch, actual, expected, differs):
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from sqlalchemy.dialects import postgresql

    from backend.tools import database_audit

    metadata = sa.MetaData()
    sa.Table("type_probe", metadata, sa.Column("value", expected, nullable=False))
    monkeypatch.setattr(database_audit, "Base", SimpleNamespace(metadata=metadata))
    inspector = MagicMock()
    inspector.get_columns.return_value = [{"name": "value", "type": actual, "nullable": False}]
    for method in ("get_indexes", "get_check_constraints", "get_unique_constraints", "get_foreign_keys"):
        getattr(inspector, method).return_value = []
    monkeypatch.setattr(database_audit, "inspect", lambda _: inspector)
    connection = MagicMock()
    connection.dialect = postgresql.dialect()
    assert audit(connection)["column_drift"] == (["type_probe.value: type"] if differs else [])


def test_browser_retry_history_pinning_private_isolation_and_archival(tmp_path):
    import json
    from copy import deepcopy
    from types import SimpleNamespace

    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from backend.app.api.routes.practice import Submit, submit
    from backend.app.api.routes.uploads import save_pack
    from backend.app.db.models import Attempt, PracticeSession, StudentAccount, StudyProfile
    from backend.app.services.library import discoverable
    from backend.app.services.practice import history_view, require_history
    from backend.app.services.storage import LocalStorageBackend

    engine = create_database_engine("sqlite:///" + (tmp_path / "browser.db").as_posix())
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    content = json.loads(Path("content/sample_biology.json").read_bytes())
    storage = LocalStorageBackend(tmp_path / "packs")
    try:
        with Session(engine, expire_on_commit=False) as session:
            owner = StudentAccount(id=uuid4(), email="owner@test", display_name="Owner",
                status="active", created_at=now, updated_at=now)
            other = StudentAccount(id=uuid4(), email="other@test", display_name="Other",
                status="active", created_at=now, updated_at=now)
            session.add_all([owner, other])
            session.flush()
            profile = StudyProfile(id=uuid4(), account_id=owner.id, name="History",
                exam_context="NEET", status="active", created_at=now, updated_at=now)
            session.add(profile)
            pack = save_pack(session, storage, content, now, owner_id=owner.id)
            progress = {"phase": "submit_confirm", "responses": [dict(
                question_id=q["id"], selected_key=q["correct_key"], confidence="sure",
                marked_review=False, response_time_ms=10,
            ) for q in content["questions"]]}
            draft = PracticeSession(id=uuid4(), student_account_id=owner.id,
                study_profile_id=profile.id, pack_id=pack.id, content_snapshot=content,
                question_order=[q["id"] for q in content["questions"]], progress=progress,
                status="in_progress", revision=0, started_at=now, updated_at=now)
            session.add(draft)
            session.commit()
            request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda: now)))
            original = submit(draft.id, Submit(revision=0), request, session, owner)
            repeated = submit(draft.id, Submit(revision=0), request, session, owner)
            assert original == repeated
            assert session.scalar(sa.select(sa.func.count()).select_from(Attempt)) == 1
            assert session.scalars(discoverable(other.id)).all() == []
            with pytest.raises(HTTPException) as denied:
                require_history(session, other, draft.id)
            assert denied.value.status_code == 404
            updated = deepcopy(content)
            updated["set"]["version"] = 2
            updated["questions"][0]["correct_key"] = "B" if updated["questions"][0]["correct_key"] == "A" else "A"
            from backend.app.db.models import QuestionSet
            save_pack(session, storage, updated, now,
                      existing=session.get(QuestionSet, pack.set_id))
            profile.status = "archived"
            session.commit()
            stored = require_history(session, owner, draft.id)
            assert history_view(session, stored, detail=True) == original
            assert stored.score == len(content["questions"]) * content["set"]["marking"]["correct"]
    finally:
        engine.dispose()


def test_device_replay_retains_unclaimed_ownership_and_response_evidence(tmp_path, payload):
    from copy import deepcopy

    from sqlalchemy.orm import Session

    from backend.app.api.dependencies import AuthenticatedDevice
    from backend.app.db.models import Attempt, AttemptResponse, Device
    from backend.app.schemas.attempts import AttemptUpload
    from backend.app.services.attempts import ConflictingAttempt, store_attempt

    engine = create_database_engine("sqlite:///" + (tmp_path / "device.db").as_posix())
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as session:
            device = Device(id=1, device_id=uuid4(), status="active", created_at=datetime.now(UTC))
            session.add(device)
            session.commit()
            actor = AuthenticatedDevice(database_id=1, device_id=str(device.device_id))
            validated = AttemptUpload.model_validate(payload)
            first = store_attempt(session, validated, actor)
            before = snapshot(engine, (Attempt.__table__, AttemptResponse.__table__))
            assert not first.already_uploaded
            assert store_attempt(session, validated, actor).already_uploaded
            changed = deepcopy(payload)
            changed["result"]["score"] += 1
            with pytest.raises(ConflictingAttempt):
                store_attempt(session, AttemptUpload.model_validate(changed), actor)
            assert snapshot(engine, (Attempt.__table__, AttemptResponse.__table__)) == before
            assert first.attempt.study_profile_id is None
            assert first.attempt.ownership_state == "legacy_unclaimed"
    finally:
        engine.dispose()


def test_private_delivery_requires_matching_device_profile_and_live_link(tmp_path):
    import json

    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from backend.app.api.dependencies import AuthenticatedDevice
    from backend.app.api.routes.uploads import save_pack
    from backend.app.db.models import (
        Device,
        LibrarySelection,
        ProfileContentDelivery,
        ProfileDeviceLink,
        StudentAccount,
        StudyProfile,
    )
    from backend.app.services.library import delivery_for_pack
    from backend.app.services.profile_links import require_device_profile_link
    from backend.app.services.storage import LocalStorageBackend

    engine = create_database_engine("sqlite:///" + (tmp_path / "authorization.db").as_posix())
    Base.metadata.create_all(engine)
    now = datetime.now(UTC)
    try:
        with Session(engine) as session:
            owner = StudentAccount(id=uuid4(), email="private@test", display_name="Owner",
                status="active", created_at=now, updated_at=now)
            session.add(owner)
            session.flush()
            profiles = [StudyProfile(id=uuid4(), account_id=owner.id, name=str(i), exam_context="NEET",
                        status="active", created_at=now, updated_at=now) for i in range(2)]
            session.add_all(profiles)
            device = Device(id=1, device_id=uuid4(), status="active", created_at=now)
            session.add(device)
            session.flush()
            links = [ProfileDeviceLink(id=uuid4(), student_account_id=owner.id,
                study_profile_id=p.id, device_id=1, local_profile_id=str(i), status="active",
                created_at=now, updated_at=now) for i, p in enumerate(profiles)]
            session.add_all(links)
            pack = save_pack(session, LocalStorageBackend(tmp_path / "packs"),
                json.loads(Path("content/sample_biology.json").read_bytes()), now, owner_id=owner.id)
            selection = LibrarySelection(id=uuid4(), student_account_id=owner.id,
                study_profile_id=profiles[0].id, set_id=pack.set_id, status="active",
                version_policy="latest_available", created_at=now, updated_at=now)
            session.add(selection)
            session.flush()
            session.add(ProfileContentDelivery(id=uuid4(), selection_id=selection.id, link_id=links[0].id,
                status="queued", operation="install", revision=1, created_at=now, updated_at=now))
            session.commit()
            actor = AuthenticatedDevice(database_id=1, device_id=str(device.device_id))
            def authorized_download(link, actor=actor):
                verified = require_device_profile_link(session, actor, link.local_profile_id,
                                                       link.study_profile_id, link.id)
                return delivery_for_pack(session, verified, pack.set_id, pack.version)
            assert authorized_download(links[0])[1].id == pack.id
            with pytest.raises(HTTPException) as denied:
                authorized_download(links[1])
            assert denied.value.status_code == 404
            with pytest.raises(HTTPException) as denied:
                authorized_download(links[0], AuthenticatedDevice(database_id=2, device_id="other"))
            assert denied.value.status_code == 403
            links[0].status = "revoked"
            session.commit()
            with pytest.raises(HTTPException) as denied:
                authorized_download(links[0])
            assert denied.value.status_code == 403
            links[0].status = "active"
            profiles[0].status = "archived"
            session.commit()
            with pytest.raises(HTTPException) as denied:
                authorized_download(links[0])
            assert denied.value.status_code == 403
    finally:
        engine.dispose()
