"""Account device ownership and private content; additive after production head."""

import sqlalchemy as sa
from alembic import op

revision = "20261029_04"
down_revision = "20261029_03"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "account_device_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("student_accounts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "device_id",
            sa.Integer(),
            sa.ForeignKey("devices.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('active', 'revoked')"),
    )
    for name, column in (("owner", "device_id"), ("primary_device", "account_id")):
        op.create_index(
            "uq_active_account_device_" + name
            if name == "owner"
            else "uq_active_account_primary_device",
            "account_device_links",
            [column],
            unique=True,
            postgresql_where=sa.text("status = 'active'"),
            sqlite_where=sa.text("status = 'active'"),
        )
    with op.batch_alter_table("question_sets") as batch:
        batch.add_column(sa.Column("owner_account_id", sa.Uuid(), nullable=True))
        batch.add_column(
            sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.create_foreign_key(
            "fk_question_sets_owner",
            "student_accounts",
            ["owner_account_id"],
            ["id"],
            ondelete="RESTRICT",
        )
    if op.get_context().dialect.name == "postgresql":
        op.execute("ALTER TABLE public.account_device_links ENABLE ROW LEVEL SECURITY")
        op.execute("REVOKE ALL ON public.account_device_links FROM PUBLIC")
        for role in ("anon", "authenticated"):
            op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}') THEN
                REVOKE ALL ON public.account_device_links FROM {role}; END IF; END $$""")
        op.execute("""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='assessment_backend') THEN
            GRANT UPDATE (updated_at) ON public.student_accounts TO assessment_backend;
            GRANT SELECT, INSERT, UPDATE ON public.account_device_links TO assessment_backend;
            CREATE POLICY backend_select ON public.account_device_links FOR SELECT TO assessment_backend USING (true);
            CREATE POLICY backend_insert ON public.account_device_links FOR INSERT TO assessment_backend WITH CHECK (true);
            CREATE POLICY backend_update ON public.account_device_links FOR UPDATE TO assessment_backend USING (true) WITH CHECK (true);
            END IF; END $$""")


def downgrade():
    connection = op.get_bind()
    if (
        connection.execute(sa.text("SELECT count(*) FROM account_device_links")).scalar()
        or connection.execute(
            sa.text("SELECT count(*) FROM question_sets WHERE owner_account_id IS NOT NULL")
        ).scalar()
    ):
        raise RuntimeError("Ownership data exists: retain additive schema and roll back code only.")
    if connection.execute(sa.text("SELECT count(*) FROM practice_sessions")).scalar():
        raise RuntimeError("Practice data exists: retain schema")
    if connection.execute(sa.text("SELECT count(*) FROM library_selections")).scalar():
        raise RuntimeError("Library data exists: retain schema")
    with op.batch_alter_table("question_sets") as batch:
        batch.drop_constraint("fk_question_sets_owner", type_="foreignkey")
        batch.drop_column("owner_account_id")
        batch.drop_column("archived")
    op.drop_table("account_device_links")
