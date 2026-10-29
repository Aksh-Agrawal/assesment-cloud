"""Self-service profile linking; additive to Phase 2."""

import sqlalchemy as sa
from alembic import op

revision = "20261028_02"
down_revision = "20261028_01"
branch_labels = None
depends_on = None


def upgrade():
    # A unique index supports the composite owner FK without rebuilding SQLite.
    op.create_index("uq_study_profile_owner", "study_profiles", ["id", "account_id"], unique=True)
    for name in ("profile_link_sessions", "profile_device_links"):
        columns = [
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("student_account_id", sa.Uuid(), nullable=False),
            sa.Column("study_profile_id", sa.Uuid(), nullable=False),
            sa.Column(
                "device_id",
                sa.Integer(),
                sa.ForeignKey("devices.id", ondelete="RESTRICT"),
                nullable=name == "profile_link_sessions",
            ),
            sa.Column("local_profile_id", sa.String(255), nullable=name == "profile_link_sessions"),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.ForeignKeyConstraint(
                ["study_profile_id", "student_account_id"],
                ["study_profiles.id", "study_profiles.account_id"],
                ondelete="RESTRICT",
            ),
        ]
        if name == "profile_link_sessions":
            columns += [
                sa.Column("code_hash", sa.String(64), nullable=False, unique=True),
                sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("consumed_at", sa.DateTime(timezone=True)),
                sa.CheckConstraint("status IN ('pending', 'consumed', 'expired', 'cancelled')"),
            ]
        else:
            columns += [
                sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
                sa.Column("revoked_at", sa.DateTime(timezone=True)),
                sa.CheckConstraint("status IN ('active', 'revoked')"),
            ]
        op.create_table(name, *columns)
        if op.get_context().dialect.name == "postgresql":
            op.execute(f"ALTER TABLE public.{name} ENABLE ROW LEVEL SECURITY")
            for role in ("anon", "authenticated"):
                op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}')
                    THEN REVOKE ALL ON public.{name} FROM {role}; END IF; END $$""")
    op.create_index(
        "uq_active_device_local_profile",
        "profile_device_links",
        ["device_id", "local_profile_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
        sqlite_where=sa.text("status = 'active'"),
    )


def downgrade():
    connection = op.get_bind()
    if any(
        connection.execute(sa.text(f"SELECT count(*) FROM {name}")).scalar()
        for name in ("profile_device_links", "profile_link_sessions")
    ):
        raise RuntimeError("Link data exists: roll back application code and retain schema")
    op.drop_table("profile_device_links")
    op.drop_table("profile_link_sessions")
    op.drop_index("uq_study_profile_owner", table_name="study_profiles")
