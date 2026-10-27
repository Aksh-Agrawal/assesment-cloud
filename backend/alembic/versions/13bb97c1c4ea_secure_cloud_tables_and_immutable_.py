"""secure cloud tables and immutable content

Revision ID: 13bb97c1c4ea
Revises: 92aad310d137
Create Date: 2026-10-27 18:39:51.585754
"""

from collections.abc import Sequence

from alembic import op

revision: str = "13bb97c1c4ea"
down_revision: str | None = "92aad310d137"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for table, column in INDEXES:
        op.create_index(f"ix_{table}_{column}", table, [column])
    if op.get_context().dialect.name != "postgresql":
        return
    # FastAPI is the only data access boundary; browser JWT roles get no policies.
    for table in TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"""DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON public.{table} FROM anon;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE ALL ON public.{table} FROM authenticated;
            END IF;
        END $$""")
    op.execute("""CREATE FUNCTION public.assessment_immutable_artifact()
        RETURNS trigger LANGUAGE plpgsql SECURITY INVOKER
        SET search_path = pg_catalog AS $$
        BEGIN
            IF TG_TABLE_NAME = 'question_packs' THEN
                IF (to_jsonb(NEW) - 'is_active') IS DISTINCT FROM
                   (to_jsonb(OLD) - 'is_active') THEN
                    RAISE EXCEPTION 'Published pack metadata is immutable' USING ERRCODE='23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'content_versions' AND OLD.pack_id IS NOT NULL THEN
                IF (to_jsonb(NEW) - 'state') IS DISTINCT FROM (to_jsonb(OLD) - 'state')
                   OR NOT (NEW.state = OLD.state OR
                       (OLD.state = 'PUBLISHED' AND NEW.state = 'ARCHIVED')) THEN
                    RAISE EXCEPTION 'Published content is immutable' USING ERRCODE='23514';
                END IF;
            ELSIF TG_TABLE_NAME = 'attempts' THEN
                IF NEW.question_set_id IS DISTINCT FROM OLD.question_set_id OR
                   NEW.question_set_version IS DISTINCT FROM OLD.question_set_version THEN
                    RAISE EXCEPTION 'Attempt content version is pinned' USING ERRCODE='23514';
                END IF;
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION public.assessment_immutable_artifact() FROM PUBLIC")
    for table in ("question_packs", "content_versions", "attempts"):
        op.execute(f"""CREATE TRIGGER assessment_immutable_artifact
            BEFORE UPDATE ON public.{table} FOR EACH ROW
            EXECUTE FUNCTION public.assessment_immutable_artifact()""")


def downgrade() -> None:
    if op.get_context().dialect.name == "postgresql":
        for table in ("question_packs", "content_versions", "attempts"):
            op.execute(f"DROP TRIGGER assessment_immutable_artifact ON public.{table}")
        op.execute("DROP FUNCTION public.assessment_immutable_artifact()")
        # Keep RLS and revoked browser grants: a rollback must not expose private data.
    for table, column in reversed(INDEXES):
        op.drop_index(f"ix_{table}_{column}", table_name=table)


INDEXES = (
    ("admin_sessions", "user_id"),
    ("attempts", "authenticated_device_id"),
    ("device_credentials", "device_id"),
    ("pairing_sessions", "device_id"),
    ("question_sets", "chapter_id"),
)
TABLES = (
    "alembic_version",
    "admin_users",
    "admin_sessions",
    "devices",
    "device_credentials",
    "pairing_sessions",
    "subjects",
    "chapters",
    "question_sets",
    "content_versions",
    "question_packs",
    "assignments",
    "attempts",
    "attempt_responses",
    "software_releases",
)
