"""Disposable migration matrix, non-mutating inventory and PostgreSQL backup restore."""
import os
import subprocess
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from backend.app.api.routes.health import ALEMBIC_HEAD
from backend.tools.backup_database import backup, pg_environment
from backend.tools.inventory import inventory

REVISIONS = ("3244d8fd3de0", "20261028_01", "20261028_02", "20261029_01",
             "20261029_02", "20261029_03", "20261029_04")


def test_full_upgrade_matrix_sqlite_and_read_only_inventory(tmp_path):
    for revision in REVISIONS:
        url = "sqlite:///" + (tmp_path / (revision + ".db")).as_posix()
        config = Config("backend/alembic.ini")
        config.attributes["database_url"] = url
        command.upgrade(config, revision)
        engine = create_engine(url)
        before = inventory(engine)
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        after = inventory(engine)
        assert after["revision"] == [ALEMBIC_HEAD]
        assert all(after["counts"][name] == count for name, count in before["counts"].items() if count is not None)
        assert inventory(engine)["counts"] == after["counts"]
        engine.dispose()


def test_postgres_upgrade_matrix_and_dump_restore(tmp_path):
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Disposable TEST_DATABASE_URL required")
    parsed = make_url(url)
    assert parsed.drivername.startswith("postgresql") and "test" in parsed.database.lower()
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = url
    engine = create_engine(url)
    for revision in REVISIONS:
        command.downgrade(config, "base")
        command.upgrade(config, revision)
        before = inventory(engine)
        command.upgrade(config, "head")
        command.upgrade(config, "head")
        command.check(config)
        after = inventory(engine)
        assert after["revision"] == [ALEMBIC_HEAD]
        assert all(after["counts"][name] == count for name, count in before["counts"].items() if count is not None)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO devices(device_id, display_name, status, created_at) VALUES ('11111111-1111-4111-8111-111111111111','pilot fixture','active',CURRENT_TIMESTAMP)"))
    before = inventory(engine)
    pg_bin = Path(os.environ.get("PG_BIN", "C:/Program Files/PostgreSQL/17/bin"))
    if not (pg_bin / ("pg_dump.exe" if os.name == "nt" else "pg_dump")).exists():
        pytest.fail("PG_BIN required for backup/restore acceptance")
    manifest = backup(url, tmp_path / "backup", pg_bin=pg_bin)
    assert manifest["sha256"] and not manifest["restore_verified"]
    # This is explicitly the disposable test database; never runtime DATABASE_URL.
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM devices WHERE display_name='pilot fixture'"))
    executable = pg_bin / ("pg_restore.exe" if os.name == "nt" else "pg_restore")
    result = subprocess.run([str(executable), "--clean", "--if-exists", "--no-owner", "--no-acl",
                             "--exit-on-error", "--dbname", parsed.database,
                             str(tmp_path / "backup/database.dump")],
                            env=pg_environment(url), capture_output=True)
    assert result.returncode == 0, "Disposable restore failed; details withheld"
    after = inventory(engine)
    assert after["counts"] == before["counts"] and after["revision"] == before["revision"]
    assert "devices" in inspect(engine).get_table_names()
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM devices WHERE display_name='pilot fixture'"))
    engine.dispose()
