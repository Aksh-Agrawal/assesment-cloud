"""Persist explicit profile unlinks and authenticate disconnect retries."""

import sqlalchemy as sa
from alembic import op

revision = "20261114_01"
down_revision = "20261110_01"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("profile_device_links", sa.Column("unlinked_account_link_id", sa.Uuid()))
    op.add_column("account_device_links", sa.Column("disconnect_credential_id", sa.String(64)))


def downgrade():
    op.drop_column("account_device_links", "disconnect_credential_id")
    op.drop_column("profile_device_links", "unlinked_account_link_id")
