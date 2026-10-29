"""Read-only cloud inventory; never starts the app or applies schema changes."""
import argparse
import json
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import MetaData, Table, create_engine, func, inspect, select, text
from sqlalchemy.engine import make_url

TABLES = ("student_accounts", "study_profiles", "devices", "profile_device_links",
          "library_selections", "institutes", "institute_memberships", "attempts",
          "attempt_responses", "question_packs", "software_releases")


def inventory(engine):
    result = {"captured_at": datetime.now(UTC).isoformat(), "revision": None, "counts": {}}
    with engine.connect() as connection:
        if engine.dialect.name == "postgresql":
            connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
        else:
            connection.execute(text("PRAGMA query_only=ON"))
            connection.exec_driver_sql("BEGIN")
        tables = set(inspect(connection).get_table_names())
        metadata = MetaData()
        if "alembic_version" in tables:
            result["revision"] = connection.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        for name in TABLES:
            if name not in tables:
                result["counts"][name] = None
                continue
            table = Table(name, metadata, autoload_with=connection)
            result["counts"][name] = connection.scalar(select(func.count()).select_from(table))
        if "attempts" in metadata.tables:
            attempts = metadata.tables["attempts"]
            result["unclaimed_legacy_attempts"] = connection.scalar(select(func.count()).select_from(attempts).where(
                attempts.c.ownership_state == "legacy_unclaimed")) if "ownership_state" in attempts.c else result["counts"]["attempts"]
        if "question_packs" in metadata.tables:
            packs = metadata.tables["question_packs"]
            result["published_packs"] = connection.scalar(select(func.count()).select_from(packs).where(packs.c.published_at.is_not(None)))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    url = make_url(os.environ["DATABASE_URL"])
    if url.drivername.startswith("sqlite"):
        path = Path(url.database).resolve()
        engine = create_engine("sqlite://", creator=lambda: sqlite3.connect(path.as_uri() + "?mode=ro", uri=True))
    else:
        engine = create_engine(url, connect_args={"connect_timeout": 10})
    try:
        print(json.dumps(inventory(engine), indent=2))
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "unavailable", "kind": type(error).__name__}))
        raise SystemExit(1) from None
