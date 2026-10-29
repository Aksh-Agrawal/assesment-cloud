"""Student discovery, personal selections and linked-profile delivery."""

import sqlalchemy as sa
from alembic import op

revision = "20261029_01"
down_revision = "20261028_02"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "student_library_publications",
        sa.Column(
            "pack_id",
            sa.Integer(),
            sa.ForeignKey("question_packs.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "library_selections",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("student_account_id", sa.Uuid(), nullable=False),
        sa.Column("study_profile_id", sa.Uuid(), nullable=False),
        sa.Column(
            "set_id",
            sa.String(100),
            sa.ForeignKey("question_sets.set_id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("version_policy", sa.String(32), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["study_profile_id", "student_account_id"],
            ["study_profiles.id", "study_profiles.account_id"],
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("study_profile_id", "set_id", name="uq_profile_library_set"),
        sa.CheckConstraint("status IN ('active', 'removed')"),
        sa.CheckConstraint("version_policy = 'latest_available'"),
    )
    op.create_index(
        "ix_library_selections_account",
        "library_selections",
        ["student_account_id", "study_profile_id"],
    )
    op.create_table(
        "profile_content_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "selection_id",
            sa.Uuid(),
            sa.ForeignKey("library_selections.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "link_id",
            sa.Uuid(),
            sa.ForeignKey("profile_device_links.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column(
            "acknowledged_pack_id",
            sa.Integer(),
            sa.ForeignKey("question_packs.id", ondelete="RESTRICT"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("selection_id", "link_id", name="uq_selection_delivery_link"),
        sa.CheckConstraint("status IN ('queued', 'downloaded', 'failed', 'removed')"),
    )
    op.create_index("ix_profile_delivery_link", "profile_content_deliveries", ["link_id"])
    if op.get_context().dialect.name == "postgresql":
        for table in (
            "student_library_publications",
            "library_selections",
            "profile_content_deliveries",
        ):
            op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
            for role in ("anon", "authenticated"):
                op.execute(f"""DO $$ BEGIN IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{role}')
                    THEN REVOKE ALL ON public.{table} FROM {role}; END IF; END $$""")


def downgrade():
    connection = op.get_bind()
    tables = ("profile_content_deliveries", "library_selections", "student_library_publications")
    if any(
        connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar() for table in tables
    ):
        raise RuntimeError("Library data exists: roll back application code and retain schema")
    for table in tables:
        op.drop_table(table)
