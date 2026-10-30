"""Extend existing delivery rows for durable, revision-bound removal acknowledgements."""
import sqlalchemy as sa
from alembic import op

revision = "94bde2efcab6"
down_revision = "20261030_01"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("profile_content_deliveries") as batch:
        batch.drop_constraint("ck_profile_delivery_status", type_="check")
        batch.alter_column("status", existing_type=sa.String(16), type_=sa.String(32))
        batch.add_column(sa.Column("operation", sa.String(16), server_default="install", nullable=False))
        batch.add_column(sa.Column("revision", sa.Integer(), server_default="1", nullable=False))
        batch.add_column(sa.Column("error_code", sa.String(64)))
        batch.add_column(sa.Column("device_seen_at", sa.DateTime(timezone=True)))
        batch.add_column(sa.Column("completed_at", sa.DateTime(timezone=True)))
        batch.create_check_constraint("ck_profile_delivery_status", "status IN ('queued','device_seen','downloading','downloaded','installed','failed','removed','removal_requested','removing')")
        batch.create_check_constraint("ck_delivery_operation", "operation IN ('install','remove')")
        batch.create_check_constraint("ck_delivery_revision", "revision > 0")
    op.add_column("devices", sa.Column("auto_sync_enabled", sa.Boolean(), nullable=True))
    if op.get_context().dialect.name == "postgresql":
        table = "profile_content_deliveries"
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                REVOKE ALL ON public.{table} FROM {role}; END IF; END $$""")
        op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='assessment_backend') THEN
            GRANT SELECT, INSERT, UPDATE ON public.{table} TO assessment_backend;
            END IF; END $$""")
        # The existing operation-specific backend policies are retained by ALTER TABLE.
        # Browser roles have no table access; account/device ownership is checked in API.


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM profile_content_deliveries")).scalar():
        raise RuntimeError("Library data exists: retain operation history and roll back code only.")
    with op.batch_alter_table("profile_content_deliveries") as batch:
        batch.drop_constraint("ck_profile_delivery_status", type_="check")
        batch.drop_constraint("ck_delivery_operation", type_="check")
        batch.drop_constraint("ck_delivery_revision", type_="check")
        for column in ("operation", "revision", "error_code", "device_seen_at", "completed_at"):
            batch.drop_column(column)
        batch.alter_column("status", existing_type=sa.String(32), type_=sa.String(16))
        batch.create_check_constraint("ck_profile_delivery_status", "status IN ('queued','device_seen','downloading','downloaded','installed','failed','removed')")
    op.drop_column("devices", "auto_sync_enabled")
