"""Independent saved collection and repair delivery intent after re-add."""
import sqlalchemy as sa
from alembic import op

revision = "20261031_01"
down_revision = "94bde2efcab6"
branch_labels = None
depends_on = None


def repair_existing(bind):
    # Selection membership is authoritative. Conditional updates are repeat-safe.
    bind.execute(sa.text("""UPDATE profile_content_deliveries SET
        operation='install', status='queued', revision=revision+1,
        acknowledged_pack_id=NULL, device_seen_at=NULL, completed_at=NULL, error_code=NULL
        WHERE (operation='remove' OR status='removed') AND selection_id IN
        (SELECT id FROM library_selections WHERE status='active')"""))
    bind.execute(sa.text("""UPDATE profile_content_deliveries SET
        operation='remove', status='removal_requested', revision=revision+1,
        device_seen_at=NULL, completed_at=NULL, error_code=NULL
        WHERE operation='install' AND selection_id IN
        (SELECT id FROM library_selections WHERE status='removed')"""))


def upgrade():
    table = "saved_library_items"
    op.create_table(table,
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("student_accounts.id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("set_id", sa.String(100), sa.ForeignKey("question_sets.set_id", ondelete="RESTRICT"), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("status IN ('saved','removed')", name="ck_saved_library_status"))
    # Preserve the old My Library collection as the union of current selections.
    op.execute("""INSERT INTO saved_library_items(account_id,set_id,status,created_at,updated_at)
        SELECT student_account_id,set_id,'saved',MIN(created_at),MAX(updated_at)
        FROM library_selections WHERE status='active' GROUP BY student_account_id,set_id""")
    repair_existing(op.get_bind())
    if op.get_context().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON public.{table} FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                REVOKE ALL ON public.{table} FROM {role}; END IF; END $$""")
        for action, predicate in (("SELECT", "USING (true)"), ("INSERT", "WITH CHECK (true)"),
                                  ("UPDATE", "USING (true) WITH CHECK (true)")):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='assessment_backend') THEN
                GRANT {action} ON public.{table} TO assessment_backend;
                CREATE POLICY assessment_backend_{action.lower()} ON public.{table}
                FOR {action} TO assessment_backend {predicate}; END IF; END $$""")


def downgrade():
    if op.get_bind().execute(sa.text("SELECT count(*) FROM saved_library_items")).scalar():
        raise RuntimeError("Saved collection exists: retain schema and roll back code only.")
    op.drop_table("saved_library_items")
