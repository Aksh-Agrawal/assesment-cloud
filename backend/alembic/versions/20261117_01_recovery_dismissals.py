"""Persist profile-owned recommendation dismissals."""

import sqlalchemy as sa
from alembic import op

revision = "20261117_01"
down_revision = "20261114_01"
branch_labels = None
depends_on = None


def upgrade():
    table = "recovery_dismissals"
    op.create_table(
        table,
        sa.Column("study_profile_id", sa.Uuid(), nullable=False),
        sa.Column("recommendation_id", sa.String(64), nullable=False),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("study_profile_id", "recommendation_id"),
        sa.ForeignKeyConstraint(["study_profile_id"], ["study_profiles.id"], ondelete="CASCADE"),
    )
    if op.get_context().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}')
                THEN REVOKE ALL ON public.{table} FROM {role}; END IF; END $$""")
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles
            WHERE rolname='assessment_backend') THEN
            GRANT SELECT, INSERT, DELETE ON public.{table} TO assessment_backend;
            CREATE POLICY recovery_dismissals_access ON public.{table}
                TO assessment_backend USING (true) WITH CHECK (true);
            END IF; END $$""")


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT count(*) FROM recovery_dismissals")):
        raise RuntimeError("Recovery preferences exist. Roll back application code and retain schema.")
    op.drop_table("recovery_dismissals")
