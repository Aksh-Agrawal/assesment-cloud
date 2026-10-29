"""Durable browser drafts and shared completed-result snapshots."""

import sqlalchemy as sa
from alembic import op

revision = "20261029_02"
down_revision = "20261029_01"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("attempts", sa.Column("result_snapshot", sa.JSON(), nullable=True))
    op.create_table(
        "practice_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("student_account_id", sa.Uuid(), nullable=False),
        sa.Column("study_profile_id", sa.Uuid(), nullable=False),
        sa.Column(
            "pack_id",
            sa.Integer(),
            sa.ForeignKey("question_packs.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("content_snapshot", sa.JSON(), nullable=False),
        sa.Column("question_order", sa.JSON(), nullable=False),
        sa.Column("progress", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("last_save_id", sa.Uuid()),
        sa.Column("last_save_hash", sa.String(64)),
        sa.Column("submitted_revision", sa.Integer()),
        sa.Column(
            "completed_attempt_id",
            sa.Integer(),
            sa.ForeignKey("attempts.id", ondelete="RESTRICT"),
            unique=True,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["study_profile_id", "student_account_id"],
            ["study_profiles.id", "study_profiles.account_id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint("status IN ('in_progress', 'completed')"),
        sa.CheckConstraint("revision >= 0"),
        sa.CheckConstraint(
            "(status = 'in_progress' AND completed_attempt_id IS NULL) OR "
            "(status = 'completed' AND completed_attempt_id IS NOT NULL)"
        ),
    )
    op.create_index(
        "ix_practice_owner_status",
        "practice_sessions",
        ["student_account_id", "study_profile_id", "status"],
    )
    if op.get_context().dialect.name == "postgresql":
        op.execute("ALTER TABLE public.practice_sessions ENABLE ROW LEVEL SECURITY")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}')
                THEN REVOKE ALL ON public.practice_sessions FROM {role}; END IF; END $$""")


def downgrade():
    connection = op.get_bind()
    if (
        connection.execute(sa.text("SELECT count(*) FROM practice_sessions")).scalar()
        or connection.execute(
            sa.text("SELECT count(*) FROM attempts WHERE result_snapshot IS NOT NULL")
        ).scalar()
    ):
        raise RuntimeError("Practice data exists: roll back application code and retain schema")
    op.drop_table("practice_sessions")
    op.drop_column("attempts", "result_snapshot")
