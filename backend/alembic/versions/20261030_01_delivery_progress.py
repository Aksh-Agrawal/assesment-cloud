"""Persist device receipt and installation separately; retain existing RLS and grants."""

import sqlalchemy as sa
from alembic import op

revision = "20261030_01"
down_revision = "20261029_04"
branch_labels = None
depends_on = None

TABLE = "profile_content_deliveries"
OLD = "'queued', 'downloaded', 'failed', 'removed'"
NEW = "'queued', 'device_seen', 'downloading', 'downloaded', 'installed', 'failed', 'removed'"


def replace_check(values):
    checks = sa.inspect(op.get_bind()).get_check_constraints(TABLE)
    current = next(c for c in checks if "status" in c["sqltext"])
    # SQLite's original constraint was unnamed. Batch reflection gives it a stable name.
    convention = {"ck": "ck_%(table_name)s_status"}
    with op.batch_alter_table(TABLE, naming_convention=convention) as batch:
        batch.drop_constraint(current["name"] or "ck_profile_content_deliveries_status", type_="check")
        batch.create_check_constraint("ck_profile_delivery_status", f"status IN ({values})")


def upgrade():
    replace_check(NEW)
    if op.get_context().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE public.{TABLE} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{TABLE} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                REVOKE ALL ON public.{TABLE} FROM {role}; END IF; END $$""")
        # Fresh installs need the same restricted access as the production provisioning
        # runbook. Existing policies are retained; no DELETE or browser access is added.
        op.execute(f"""DO $$ BEGIN IF EXISTS (
            SELECT 1 FROM pg_roles WHERE rolname='assessment_backend') THEN
            GRANT SELECT, INSERT, UPDATE ON public.{TABLE} TO assessment_backend;
            END IF; END $$""")
        for operation, predicate in (
            ("select", "USING (true)"),
            ("insert", "WITH CHECK (true)"),
            ("update", "USING (true) WITH CHECK (true)"),
        ):
            name = "assessment_backend_" + operation
            op.execute(f"""DO $$ BEGIN IF EXISTS (
                SELECT 1 FROM pg_roles WHERE rolname='assessment_backend') AND NOT EXISTS (
                SELECT 1 FROM pg_policies WHERE schemaname='public'
                AND tablename='{TABLE}' AND policyname='{name}') THEN
                CREATE POLICY {name} ON public.{TABLE} FOR {operation.upper()}
                TO assessment_backend {predicate}; END IF; END $$""")


def downgrade():
    if op.get_bind().execute(sa.text(
        f"SELECT count(*) FROM {TABLE} WHERE status NOT IN ({OLD})"
    )).scalar():
        raise RuntimeError("Delivery progress exists: retain schema and roll back code only.")
    replace_check(OLD)
