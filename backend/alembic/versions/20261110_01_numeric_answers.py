"""Preserve numerical answers alongside the existing multiple-choice keys."""

import sqlalchemy as sa
from alembic import op

revision = "20261110_01"
down_revision = "20261103_01"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("attempt_responses") as batch:
        batch.alter_column("selected_key", existing_type=sa.String(1), type_=sa.String(64))


def downgrade():
    connection = op.get_bind()
    responses = sa.table("attempt_responses", sa.column("selected_key", sa.String(64)))
    if connection.scalar(sa.select(sa.exists().where(responses.c.selected_key.not_in(("A", "B", "C", "D"))))):
        raise RuntimeError("Numerical answer history exists; retain the widened answer column.")
    with op.batch_alter_table("attempt_responses") as batch:
        batch.alter_column("selected_key", existing_type=sa.String(64), type_=sa.String(1))
