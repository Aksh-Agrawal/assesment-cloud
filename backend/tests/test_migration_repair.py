"""Rehearse pending production upgrade only on disposable local databases."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory


def test_revision_graph_and_readiness_agree():
    from backend.app.api.routes.health import ALEMBIC_HEAD

    script = ScriptDirectory.from_config(Config("backend/alembic.ini"))
    revisions = list(script.walk_revisions())
    assert len({r.revision for r in revisions}) == len(revisions)
    assert script.get_heads() == [ALEMBIC_HEAD]
    assert script.get_revision("20261029_04").down_revision == "20261029_03"


@pytest.mark.parametrize("dialect", ["sqlite", "postgres"])
@pytest.mark.parametrize("start", ["base", "20261029_03"])
def test_pending_upgrade_preserves_existing_data(tmp_path: Path, dialect, start):
    control = None
    name = "migration_repair_test_" + uuid4().hex[:12]
    url = "sqlite:///" + (tmp_path / "migration.db").as_posix()
    if dialect == "postgres":
        raw = os.environ.get("WORKFLOW_TEST_ADMIN_URL")
        if not raw:
            pytest.skip("Local WORKFLOW_TEST_ADMIN_URL required")
        parsed = sa.engine.make_url(raw)
        assert parsed.host in {"localhost", "127.0.0.1"}
        assert "test" in (parsed.database or "").lower()
        control = sa.create_engine(parsed, isolation_level="AUTOCOMMIT", hide_parameters=True)
        with control.connect() as connection:
            connection.execute(sa.text(f'CREATE DATABASE "{name}"'))
        url = parsed.set(database=name).render_as_string(hide_password=False)
    engine = sa.create_engine(url, hide_parameters=True)
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    before = {}
    try:
        if start != "base":
            command.upgrade(config, start)
            from datetime import UTC, datetime

            now = datetime.now(UTC)
            metadata = sa.MetaData()
            tables = {
                n: sa.Table(n, metadata, autoload_with=engine)
                for n in (
                    "student_accounts",
                    "study_profiles",
                    "devices",
                    "subjects",
                    "chapters",
                    "question_sets",
                    "attempts",
                    "attempt_responses",
                )
            }
            with engine.begin() as connection:
                def uid():
                    return uuid4() if dialect == "postgres" else uuid4().hex
                account, profile = uid(), uid()
                connection.execute(
                    tables["student_accounts"]
                    .insert()
                    .values(
                        id=account,
                        email="retention@test",
                        display_name="Preserved",
                        status="active",
                        created_at=now,
                        updated_at=now,
                    )
                )
                connection.execute(
                    tables["study_profiles"]
                    .insert()
                    .values(
                        id=profile,
                        account_id=account,
                        name="NEET",
                        exam_context="NEET",
                        status="active",
                        created_at=now,
                        updated_at=now,
                    )
                )
                connection.execute(
                    tables["devices"]
                    .insert()
                    .values(device_id=uid(), status="active", created_at=now)
                )
                subject = connection.execute(
                    tables["subjects"].insert().values(name="Biology")
                ).inserted_primary_key[0]
                chapter = connection.execute(
                    tables["chapters"].insert().values(subject_id=subject, name="Cells")
                ).inserted_primary_key[0]
                connection.execute(
                    tables["question_sets"]
                    .insert()
                    .values(set_id="retained-set", chapter_id=chapter, title="Retained")
                )
                attempt = connection.execute(
                    tables["attempts"]
                    .insert()
                    .values(
                        device_attempt_id=uid(),
                        payload_version=1,
                        profile_id="legacy",
                        question_set_id="retained-set",
                        question_set_version=1,
                        marking_correct=4,
                        marking_wrong=-1,
                        marking_skip=0,
                        started_at=now,
                        completed_at=now,
                        duration_ms=500,
                        score=4,
                        payload_hash="a" * 64,
                        created_at=now,
                        source="device",
                        ownership_state="legacy_unclaimed",
                    )
                ).inserted_primary_key[0]
                connection.execute(
                    tables["attempt_responses"]
                    .insert()
                    .values(
                        attempt_id=attempt,
                        device_response_id="preserved-response",
                        question_id="q1",
                        selected_key="A",
                        confidence="sure",
                        is_correct=True,
                        response_time_ms=500,
                        marked_review=False,
                    )
                )
                before = {
                    n: [dict(r) for r in connection.execute(sa.select(t)).mappings()]
                    for n, t in tables.items()
                }
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        with engine.connect() as connection:
            assert (
                connection.execute(sa.text("SELECT version_num FROM alembic_version")).scalar_one()
                == ScriptDirectory.from_config(config).get_current_head()
            )
            inspector = sa.inspect(connection)
            assert inspector.has_table("account_device_links")
            assert {"owner_account_id", "archived"} <= {
                c["name"] for c in inspector.get_columns("question_sets")
            }
            for table, rows in before.items():
                after_table = sa.Table(table, sa.MetaData(), autoload_with=connection)
                after = connection.execute(sa.select(after_table)).mappings().all()
                assert len(rows) == len(after)
                for old, new in zip(rows, after, strict=True):
                    assert all(new[k] == value for k, value in old.items())
            if before:
                row = connection.execute(
                    sa.text("SELECT owner_account_id,archived FROM question_sets")
                ).one()
                assert row[0] is None and not row[1]
    finally:
        engine.dispose()
        if control:
            with control.connect() as connection:
                connection.execute(sa.text(f'DROP DATABASE "{name}" WITH (FORCE)'))
            control.dispose()
