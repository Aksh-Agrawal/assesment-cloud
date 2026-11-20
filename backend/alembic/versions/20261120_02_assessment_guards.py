"""Guard new assessment evidence without filling nullable legacy observations."""

import sqlalchemy as sa
from alembic import op

revision = "20261120_02"
down_revision = "20261120_01"
branch_labels = None
depends_on = None

CHECKS = {
    "attempts": (
        ("ck_attempt_duration", "duration_ms >= 0"),
        ("ck_attempt_timeline", "completed_at >= started_at"),
    ),
    "attempt_responses": (
        ("ck_response_time", "response_time_ms >= 0"),
        ("ck_response_confidence", "confidence IS NULL OR confidence IN ('sure', 'not_sure', 'guessing', 'unrated')"),
        ("ck_response_skipped", "selected_key IS NOT NULL OR (confidence IS NULL AND is_correct IS NULL)"),
    ),
}


def sqlite_table(table):
    """Preserve inline FK details missed by SQLite's reflection parser."""
    reflected = sa.Table(table, sa.MetaData(), autoload_with=op.get_bind())
    names = {
        ("attempts", "study_profile_id"): "fk_attempt_study_profile",
        ("attempts", "institute_assignment_id"): "fk_attempts_institute_assignment",
        ("practice_sessions", "institute_assignment_id"): "fk_practice_sessions_institute_assignment",
    }
    for constraint in reflected.foreign_key_constraints:
        key = (table, next(iter(constraint.columns)).name)
        if key in names:
            constraint.name = names[key]
            constraint.ondelete = "RESTRICT"
    return reflected


def upgrade():
    for table, checks in CHECKS.items():
        if op.get_context().dialect.name == "postgresql":
            # Validate separately from installation; failures roll back the
            # migration rather than rewriting historical evidence.
            for name, expression in checks:
                op.execute(f'ALTER TABLE {table} ADD CONSTRAINT {name} CHECK ({expression}) NOT VALID')
            for name, _ in checks:
                op.execute(f'ALTER TABLE {table} VALIDATE CONSTRAINT {name}')
        else:
            with op.batch_alter_table(table, copy_from=sqlite_table(table)) as batch:
                if table == "attempts":
                    # Older migrations installed these guards only on PostgreSQL.
                    batch.create_check_constraint("ck_attempt_source", "source IN ('device', 'web')")
                    batch.create_check_constraint("ck_attempt_ownership",
                        "(ownership_state = 'legacy_unclaimed' AND study_profile_id IS NULL) OR "
                        "(ownership_state = 'owned' AND study_profile_id IS NOT NULL)")
                for name, expression in checks:
                    batch.create_check_constraint(name, expression)
    if op.get_context().dialect.name == "sqlite":
        with op.batch_alter_table("practice_sessions", copy_from=sqlite_table("practice_sessions"),
                                  recreate="always"):
            pass


def downgrade():
    for table, checks in reversed(list(CHECKS.items())):
        options = {"copy_from": sqlite_table(table)} if op.get_context().dialect.name == "sqlite" else {}
        with op.batch_alter_table(table, **options) as batch:
            if table == "attempts" and op.get_context().dialect.name == "sqlite":
                batch.drop_constraint("ck_attempt_ownership", type_="check")
                batch.drop_constraint("ck_attempt_source", type_="check")
            for name, _ in reversed(checks):
                batch.drop_constraint(name, type_="check")
