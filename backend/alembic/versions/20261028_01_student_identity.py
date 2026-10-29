"""Student identity foundation; additive, no historical ownership inference."""

import sqlalchemy as sa
from alembic import op

revision = "20261028_01"
down_revision = "3244d8fd3de0"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_accounts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("display_name", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'disabled')"),
    )
    op.create_table(
        "student_password_credentials",
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("student_accounts.id"), primary_key=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
    )
    op.create_table(
        "student_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("student_accounts.id"), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_student_sessions_account_id", "student_sessions", ["account_id"])
    op.create_table(
        "study_profiles",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("student_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("exam_context", sa.String(100), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('active', 'archived')"),
    )
    op.create_index("ix_study_profiles_account_id", "study_profiles", ["account_id"])
    # Inline REFERENCES permits an additive SQLite ALTER without rebuilding attempts.
    if op.get_context().dialect.name == "sqlite":
        op.execute(
            "ALTER TABLE attempts ADD COLUMN study_profile_id CHAR(32) REFERENCES study_profiles(id) ON DELETE RESTRICT"
        )
    else:
        op.add_column(
            "attempts",
            sa.Column(
                "study_profile_id",
                sa.Uuid(),
                sa.ForeignKey(
                    "study_profiles.id", name="fk_attempt_study_profile", ondelete="RESTRICT"
                ),
            ),
        )
    op.create_index("ix_attempts_study_profile_id", "attempts", ["study_profile_id"])
    op.add_column(
        "attempts", sa.Column("source", sa.String(16), nullable=False, server_default="device")
    )
    op.add_column(
        "attempts",
        sa.Column(
            "ownership_state", sa.String(32), nullable=False, server_default="legacy_unclaimed"
        ),
    )
    if op.get_context().dialect.name == "postgresql":
        op.create_check_constraint("ck_attempt_source", "attempts", "source IN ('device', 'web')")
        op.create_check_constraint(
            "ck_attempt_ownership",
            "attempts",
            "(ownership_state = 'legacy_unclaimed' AND study_profile_id IS NULL) OR (ownership_state = 'owned' AND study_profile_id IS NOT NULL)",
        )
        for table in (
            "student_accounts",
            "student_password_credentials",
            "student_sessions",
            "study_profiles",
        ):
            op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
            op.execute(f"""DO $$ BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                    REVOKE ALL ON public.{table} FROM anon;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                    REVOKE ALL ON public.{table} FROM authenticated;
                END IF;
            END $$""")


def downgrade():
    # Only empty identity schemas can be removed; real student data requires code rollback.
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT count(*) FROM student_accounts")).scalar():
        raise RuntimeError("Student data exists: roll back application code and retain schema")
    op.drop_index("ix_attempts_study_profile_id", table_name="attempts")
    if connection.dialect.name == "postgresql":
        op.drop_constraint("ck_attempt_ownership", "attempts", type_="check")
        op.drop_constraint("ck_attempt_source", "attempts", type_="check")
        op.drop_constraint("fk_attempt_study_profile", "attempts", type_="foreignkey")
    op.drop_column("attempts", "ownership_state")
    op.drop_column("attempts", "source")
    op.drop_column("attempts", "study_profile_id")
    op.drop_table("study_profiles")
    op.drop_table("student_sessions")
    op.drop_table("student_password_credentials")
    op.drop_table("student_accounts")
