"""Deployed-to-current upgrade retains both assessment and private-file references."""

import hashlib
from datetime import UTC, datetime
from uuid import uuid4

import sqlalchemy as sa
from alembic import command

from backend.tests.test_database_stabilization import database as database
from backend.tests.test_phase1_verification import domain_snapshot, seed_domain


def reflected_snapshot(engine, columns):
    metadata = sa.MetaData()
    with engine.connect() as connection:
        return {
            name: [dict(row) for row in connection.execute(sa.select(
                *[table.c[column] for column in fields]).order_by(*table.primary_key.columns)).mappings()]
            for name, fields in columns.items()
            for table in [sa.Table(name, metadata, autoload_with=connection)]
        }


def test_combined_upgrade_preserves_private_objects_and_legacy_domain(database, tmp_path):
    engine, config = database
    names = seed_domain(engine)
    before = domain_snapshot(engine, names)
    command.upgrade(config, "20261122_01")
    metadata = sa.MetaData()
    tables = {name: sa.Table(name, metadata, autoload_with=engine) for name in
              ("content_import_jobs", "source_assets", "learning_resources")}
    columns = {name: list(table.c.keys()) for name, table in tables.items()}
    now = datetime.now(UTC)
    # The fixture has no student data and never uses a production storage backend.
    original = b"Synthetic source bytes retained through the combined migration"
    storage_key = "phase6-original.txt"
    (tmp_path / storage_key).write_bytes(original)
    with engine.begin() as connection:
        profile = connection.execute(sa.text(
            "SELECT id, account_id FROM study_profiles WHERE status='active'")).one()
        def identity():
            return uuid4() if engine.dialect.name == "postgresql" else uuid4().hex
        job_id, asset_id = identity(), identity()
        connection.execute(tables["content_import_jobs"].insert().values(
            id=job_id, owner_account_id=profile.account_id, study_profile_id=profile.id,
            idempotency_key="phase6-retained-import", input_sha256=hashlib.sha256(original).hexdigest(),
            status="resource", parser_version="fixture", retry_count=0, revision=1,
            draft={"questions": []}, warnings=[], settings={}, correction_count=0,
            created_at=now, updated_at=now))
        connection.execute(tables["source_assets"].insert().values(
            id=asset_id, job_id=job_id, owner_account_id=profile.account_id,
            original_filename="notes.txt", mime_type="text/plain", format="txt",
            byte_size=len(original), sha256=hashlib.sha256(original).hexdigest(), storage_key=storage_key,
            position=0, role="document", retention_state="retained", created_at=now))
        connection.execute(tables["learning_resources"].insert().values(
            id=identity(), job_id=job_id, owner_account_id=profile.account_id,
            study_profile_id=profile.id, title="Synthetic retained resource",
            data={"asset_ids": [str(asset_id)], "notes": "Original reference"}, created_at=now))
    private_before = reflected_snapshot(engine, columns)
    for revision in ("20261122_02", "20261122_03", "head"):
        command.upgrade(config, revision)
        assert domain_snapshot(engine, names) == before
        assert reflected_snapshot(engine, columns) == private_before
        assert (tmp_path / storage_key).read_bytes() == original
    command.check(config)
    # No Phase 4/5 work has been created: this supported rollback retains Phase 3 data.
    command.downgrade(config, "20261122_01")
    assert reflected_snapshot(engine, columns) == private_before
    command.upgrade(config, "head")
    command.check(config)
    assert domain_snapshot(engine, names) == before
    assert reflected_snapshot(engine, columns) == private_before
    assert (tmp_path / storage_key).read_bytes() == original
