"""Preserve all earlier domains through the additive taxonomy migration."""
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.api.routes.uploads import save_pack
from backend.app.db.models import AdminUser, ContentVersion
from backend.app.services import concepts
from backend.app.services.storage import LocalStorageBackend
from backend.tests.test_database_stabilization import database as database
from backend.tests.test_phase1_verification import domain_snapshot, seed_domain


def test_phase5_upgrade_rebuild_rollback_preserves_existing_domain(database, tmp_path):
    engine, config = database
    command.upgrade(config, "20261122_02")
    names = seed_domain(engine)
    before = domain_snapshot(engine, names)
    command.upgrade(config, "head")
    command.check(config)
    command.upgrade(config, "head")
    assert domain_snapshot(engine, names) == before
    assert "question_concept_mappings" in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20261122_03"
    command.downgrade(config, "20261122_02")
    assert domain_snapshot(engine, names) == before
    command.upgrade(config, "head")
    assert domain_snapshot(engine, names) == before
    now = datetime.now(UTC)
    with Session(engine) as session:
        reviewer = AdminUser(email="curator@test.example", password_hash="unused", role="admin", active=True)
        session.add(reviewer)
        session.flush()
        content = json.loads(Path("content/sample_biology.json").read_bytes())
        content["set"]["id"] = "phase5-migration-fixture"
        pack = save_pack(session, LocalStorageBackend(tmp_path), content, now)
        version = session.scalar(select(ContentVersion).where(ContentVersion.pack_id == pack.id))
        identity = uuid4()
        concepts.save_concept(session, identity, dict(namespace="development-fixture", slug="cell-theory",
            subject="Biology", chapter="Cells", name="Cell theory", description=None, parent_id=None,
            status="active", provenance="Synthetic migration test only", expected_revision=0), reviewer, now)
        concepts.save_mapping(session, version.id, content["questions"][0]["id"], identity, 0,
                              "approved", "Synthetic exact fixture review", reviewer, now)
        session.commit()
    retained = domain_snapshot(engine, names)
    for action in ("UPDATE", "DELETE"):
        with engine.begin() as connection, pytest.raises(IntegrityError, match="immutable"):
            connection.execute(text("UPDATE question_concept_mappings SET status='rejected'" if action == "UPDATE"
                                    else "DELETE FROM question_concept_mappings"))
    with pytest.raises(RuntimeError, match="Retain Phase 5 curation evidence"):
        command.downgrade(config, "20261122_02")
    assert domain_snapshot(engine, names) == retained
