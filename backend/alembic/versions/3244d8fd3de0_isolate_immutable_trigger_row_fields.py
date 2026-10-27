"""isolate immutable trigger row fields

Revision ID: 3244d8fd3de0
Revises: 13bb97c1c4ea
Create Date: 2026-10-27 18:48:27.012899
"""

from collections.abc import Sequence

from alembic import op

revision: str = "3244d8fd3de0"
down_revision: str | None = "13bb97c1c4ea"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    if op.get_context().dialect.name != "postgresql":
        return
    op.execute("""CREATE OR REPLACE FUNCTION public.assessment_immutable_artifact()
        RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
        SET search_path = pg_catalog AS $$
        DECLARE
            previous jsonb := to_jsonb(OLD);
            updated jsonb := to_jsonb(NEW);
        BEGIN
            CASE TG_TABLE_NAME
            WHEN 'question_packs' THEN
                IF (updated - 'is_active') IS DISTINCT FROM (previous - 'is_active') THEN
                    RAISE EXCEPTION 'Published pack metadata is immutable' USING ERRCODE='23514';
                END IF;
            WHEN 'content_versions' THEN
                IF previous->>'pack_id' IS NOT NULL THEN
                    IF (updated - 'state') IS DISTINCT FROM (previous - 'state') OR NOT
                       (updated->>'state' = previous->>'state' OR
                        (previous->>'state' = 'PUBLISHED' AND updated->>'state' = 'ARCHIVED')) THEN
                        RAISE EXCEPTION 'Published content is immutable' USING ERRCODE='23514';
                    END IF;
                END IF;
            WHEN 'attempts' THEN
                IF updated->>'question_set_id' IS DISTINCT FROM previous->>'question_set_id' OR
                   updated->>'question_set_version' IS DISTINCT FROM
                   previous->>'question_set_version' THEN
                    RAISE EXCEPTION 'Attempt content version is pinned' USING ERRCODE='23514';
                END IF;
            ELSE NULL;
            END CASE;
            RETURN NEW;
        END $$""")

    # CREATE OR REPLACE preserves the function's revoked PUBLIC privileges.


def downgrade() -> None:
    # The corrected function has the same contract; don't restore a broken guard.
    pass
