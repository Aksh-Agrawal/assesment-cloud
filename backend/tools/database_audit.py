"""Read-only database preflight. Requires an explicit DATABASE_AUDIT_URL.

Never migrates or prints connection strings, student identifiers, or answers.
"""

import json
import os

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import CheckConstraint, Column, UniqueConstraint, inspect, text

from backend.app.db.models import Base
from backend.app.db.session import create_database_engine

INVARIANTS = {
    "duplicate_attempts": "SELECT count(*) FROM (SELECT device_attempt_id FROM attempts GROUP BY 1 HAVING count(*) > 1) x",
    "duplicate_responses": "SELECT count(*) FROM (SELECT attempt_id,question_id FROM attempt_responses GROUP BY 1,2 HAVING count(*) > 1) x",
    "invalid_ownership": "SELECT count(*) FROM attempts WHERE NOT ((ownership_state='owned' AND study_profile_id IS NOT NULL) OR (ownership_state='legacy_unclaimed' AND study_profile_id IS NULL))",
    "invalid_attempt_timing": "SELECT count(*) FROM attempts WHERE duration_ms < 0 OR completed_at < started_at",
    "invalid_response_timing": "SELECT count(*) FROM attempt_responses WHERE response_time_ms < 0",
    "invalid_confidence": "SELECT count(*) FROM attempt_responses WHERE confidence IS NOT NULL AND confidence NOT IN ('sure','not_sure','guessing','unrated')",
    "invalid_skipped": "SELECT count(*) FROM attempt_responses WHERE selected_key IS NULL AND (confidence IS NOT NULL OR is_correct IS NOT NULL)",
    "published_without_pack": "SELECT count(*) FROM content_versions WHERE state='PUBLISHED' AND pack_id IS NULL",
    "mismatched_version_pack": "SELECT count(*) FROM content_versions v JOIN question_packs p ON p.id=v.pack_id WHERE v.set_id<>p.set_id OR v.version<>p.version",
    "publication_without_retained_version": "SELECT count(*) FROM student_library_publications p LEFT JOIN content_versions v ON v.pack_id=p.pack_id AND v.state IN ('PUBLISHED','ARCHIVED') WHERE v.id IS NULL",
    "cross_profile_delivery": "SELECT count(*) FROM profile_content_deliveries d JOIN library_selections s ON s.id=d.selection_id JOIN profile_device_links l ON l.id=d.link_id WHERE s.study_profile_id<>l.study_profile_id OR s.student_account_id<>l.student_account_id",
    "wrong_acknowledged_set": "SELECT count(*) FROM profile_content_deliveries d JOIN library_selections s ON s.id=d.selection_id JOIN question_packs p ON p.id=d.acknowledged_pack_id WHERE p.set_id<>s.set_id",
    "invalid_completed_practice": "SELECT count(*) FROM practice_sessions s JOIN attempts a ON a.id=s.completed_attempt_id WHERE a.device_attempt_id<>s.id OR a.study_profile_id<>s.study_profile_id OR a.source<>'web'",
}


def audit(connection):
    inspector = inspect(connection)
    type_comparison = MigrationContext.configure(connection).impl
    missing = []
    drift = []
    for name, table in Base.metadata.tables.items():
        if not inspector.has_table(name):
            missing.append(name)
            continue
        columns = {c["name"]: c for c in inspector.get_columns(name)}
        for column in table.columns:
            actual = columns.get(column.name)
            if actual is None:
                drift.append(f"{name}.{column.name}: missing")
            elif actual["nullable"] != column.nullable:
                drift.append(f"{name}.{column.name}: nullability")
            elif type_comparison.compare_type(Column(column.name, actual["type"]), column):
                drift.append(f"{name}.{column.name}: type")
    missing_indexes = []
    missing_checks = []
    missing_uniques = []
    missing_foreign_keys = []
    for name, table in Base.metadata.tables.items():
        if name in missing:
            continue
        actual = {i["name"] for i in inspector.get_indexes(name)}
        missing_indexes.extend(i.name for i in table.indexes if i.name not in actual)
        checks = {c["name"] for c in inspector.get_check_constraints(name)}
        missing_checks.extend(f"{name}.{c.name}" for c in table.constraints
                              if isinstance(c, CheckConstraint) and c.name and c.name not in checks)
        uniques = {tuple(c["column_names"]) for c in inspector.get_unique_constraints(name)}
        missing_uniques.extend(f"{name}: {','.join(c.columns.keys())}" for c in table.constraints
                               if isinstance(c, UniqueConstraint)
                               and tuple(c.columns.keys()) not in uniques)
        foreign_keys = {
            (tuple(f["constrained_columns"]), f["referred_table"], tuple(f["referred_columns"]))
            for f in inspector.get_foreign_keys(name)
        }
        for constraint in table.foreign_key_constraints:
            elements = list(constraint.elements)
            shape = (tuple(c.parent.name for c in elements), elements[0].column.table.name,
                     tuple(c.column.name for c in elements))
            if shape not in foreign_keys:
                missing_foreign_keys.append(f"{name}: {','.join(shape[0])}")
    revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    return {
        "revision": revision,
        "expected_revision": ScriptDirectory.from_config(Config("backend/alembic.ini")).get_current_head(),
        "missing_tables": missing,
        "column_drift": drift,
        "missing_indexes": sorted(missing_indexes),
        "missing_checks": sorted(missing_checks),
        "missing_unique_constraints": sorted(missing_uniques),
        "missing_foreign_keys": sorted(missing_foreign_keys),
        "counts": {name: connection.execute(text(f'SELECT count(*) FROM "{name}"')).scalar_one()
                   for name in Base.metadata.tables if name not in missing},
        "invariants": {name: connection.execute(text(query)).scalar_one()
                       for name, query in INVARIANTS.items()} if not missing else None,
        "response_states": [dict(row) for row in connection.execute(text(
            "SELECT CASE WHEN selected_key IS NULL THEN 'skipped' "
            "WHEN is_correct IS NULL THEN 'ungraded' "
            "WHEN confidence IS NULL THEN 'missing_confidence' "
            "ELSE 'graded_with_confidence' END AS observation, count(*) AS count "
            "FROM attempt_responses GROUP BY 1 ORDER BY 1"
        )).mappings()] if "attempt_responses" not in missing else [],
    }


def main():
    url = os.environ.get("DATABASE_AUDIT_URL")
    if not url:
        raise SystemExit("Set DATABASE_AUDIT_URL explicitly; no application URL is used by default.")
    engine = create_database_engine(url)
    try:
        with engine.connect() as connection, connection.begin():
            if connection.dialect.name == "postgresql":
                connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
                connection.execute(text("SET LOCAL statement_timeout = '30s'"))
            else:
                connection.execute(text("PRAGMA query_only = ON"))
            result = audit(connection)
            print(json.dumps(result, indent=2))
            if (result["missing_tables"] or result["column_drift"] or result["missing_indexes"]
                    or result["missing_checks"] or result["missing_unique_constraints"]
                    or result["missing_foreign_keys"]
                    or result["revision"] != result["expected_revision"]
                    or result["invariants"] is None or any(result["invariants"].values())):
                raise SystemExit(1)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
