"""Mobile upload sessions for QR-based question import."""
import sqlalchemy as sa
from alembic import op

revision = "20261103_01"
down_revision = "20261031_01"
branch_labels = None
depends_on = None


def upgrade():
    table = "mobile_upload_sessions"
    op.create_table(
        table,
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("short_code_hash", sa.String(64), nullable=True, unique=True),
        sa.Column(
            "student_account_id",
            sa.Uuid(),
            sa.ForeignKey("student_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "study_profile_id",
            sa.Uuid(),
            sa.ForeignKey("study_profiles.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "device_id",
            sa.Integer(),
            sa.ForeignKey("devices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "link_id",
            sa.Uuid(),
            sa.ForeignKey("profile_device_links.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("phone_connected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("processing_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_code", sa.String(64), nullable=True),
        sa.Column("error_message", sa.String(500), nullable=True),
        sa.Column("result_set_id", sa.String(100), nullable=True),
        sa.Column("source_filename", sa.String(255), nullable=True),
        sa.Column("source_file_path", sa.String(500), nullable=True),
        sa.Column("candidate_questions", sa.JSON(), nullable=True),
        sa.Column("metadata_suggestion", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["study_profile_id", "student_account_id"],
            ["study_profiles.id", "study_profiles.account_id"],
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "status IN ('creating', 'waiting_for_phone', 'phone_connected', 'uploading', 'processing', 'needs_review', 'publishing', 'syncing_to_device', 'ready', 'expired', 'failed', 'cancelled', 'completed')",
            name="ck_mobile_upload_session_status",
        ),
    )
    op.create_index("ix_mobile_upload_device_status", table, ["device_id", "status"])
    op.create_index("ix_mobile_upload_profile", table, ["study_profile_id"])

    if op.get_context().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                REVOKE ALL ON public.{table} FROM {role}; END IF; END $$""")
        for action, predicate in (
            ("SELECT", "USING (true)"),
            ("INSERT", "WITH CHECK (true)"),
            ("UPDATE", "USING (true) WITH CHECK (true)"),
            ("DELETE", "USING (true)"),
        ):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='assessment_backend') THEN
                GRANT {action} ON public.{table} TO assessment_backend;
                CREATE POLICY assessment_backend_{action.lower()} ON public.{table}
                FOR {action} TO assessment_backend {predicate}; END IF; END $$""")


def downgrade():
    op.drop_table("mobile_upload_sessions")
