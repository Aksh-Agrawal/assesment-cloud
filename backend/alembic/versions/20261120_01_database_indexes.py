"""Targeted ownership, delivery and history indexes; no data changes.

For large deployments prebuild these exact indexes CONCURRENTLY outside a
transaction, verify definitions/validity, then run Alembic. IF NOT EXISTS allows
that handoff; it is not a substitute for checking an existing index definition.
"""

import sqlalchemy as sa
from alembic import op

revision = "20261120_01"
down_revision = "20261117_01"
branch_labels = None
depends_on = None

INDEXES = (
    ("question_sets", "ix_question_sets_owner_account", ["owner_account_id"]),
    ("library_selections", "ix_library_selections_set", ["set_id"]),
    ("saved_library_items", "ix_saved_library_items_set", ["set_id"]),
    ("practice_sessions", "ix_practice_sessions_pack", ["pack_id"]),
    ("profile_content_deliveries", "ix_profile_delivery_ack_pack", ["acknowledged_pack_id"]),
    ("mobile_upload_sessions", "ix_mobile_upload_account", ["student_account_id"]),
    ("mobile_upload_sessions", "ix_mobile_upload_link", ["link_id"]),
    ("profile_device_links", "ix_profile_device_links_owner", ["study_profile_id", "student_account_id"]),
    ("profile_link_sessions", "ix_profile_link_sessions_owner", ["study_profile_id", "student_account_id"]),
    ("profile_link_sessions", "ix_profile_link_sessions_device", ["device_id"]),
    ("institute_group_members", "ix_institute_group_members_membership", ["membership_id"]),
    ("institute_assignment_recipients", "ix_assignment_recipients_membership", ["membership_id"]),
    ("attempts", "ix_attempts_profile_completed", ["study_profile_id", "completed_at", "device_attempt_id"]),
)


def upgrade():
    for table, name, columns in INDEXES:
        if not op.get_context().as_sql:
            existing = next((i for i in sa.inspect(op.get_bind()).get_indexes(table)
                             if i["name"] == name), None)
            if existing is not None and (
                existing["column_names"] != columns or existing["unique"]
                or existing.get("dialect_options", {}).get("postgresql_where") is not None
                or existing.get("dialect_options", {}).get("sqlite_where") is not None
            ):
                raise RuntimeError(f"Index {name} has an unexpected definition; inspect before retrying")
        op.create_index(name, table, columns, if_not_exists=True)


def downgrade():
    for table, name, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
