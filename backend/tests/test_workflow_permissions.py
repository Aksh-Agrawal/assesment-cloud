"""Fresh disposable PostgreSQL database: migration grants and RLS, no production access."""

import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError


@pytest.mark.postgres
def test_workflow_restricted_role_permissions():
    raw = os.environ.get("WORKFLOW_TEST_ADMIN_URL") or os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("TEST_DATABASE_URL not configured")
    url = make_url(raw)
    assert "test" in (url.database or "").lower()
    if url.drivername == "postgresql":
        url = url.set(drivername="postgresql+psycopg")
    dbname = "workflow_test_" + uuid4().hex[:12]
    control = create_engine(url, isolation_level="AUTOCOMMIT")
    created_role = False
    created_browser_roles = []
    with control.connect() as c:
        if not c.execute(
            text("SELECT rolcreaterole AND rolcreatedb FROM pg_roles WHERE rolname=current_user")
        ).scalar():
            pytest.skip(
                "Restricted-role test requires disposable WORKFLOW_TEST_ADMIN_URL with CREATEROLE/CREATEDB"
            )
        if not c.execute(
            text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='assessment_backend')")
        ).scalar():
            c.execute(text("CREATE ROLE assessment_backend NOLOGIN NOSUPERUSER NOBYPASSRLS"))
            created_role = True
        assert not c.execute(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname='assessment_backend'")
        ).scalar()
        for browser_role in ("anon", "authenticated"):
            if not c.execute(
                text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=:role)"),
                {"role": browser_role},
            ).scalar():
                c.execute(text(f"CREATE ROLE {browser_role} NOLOGIN NOSUPERUSER NOBYPASSRLS"))
                created_browser_roles.append(browser_role)
        c.execute(text(f'CREATE DATABASE "{dbname}"'))
    target = url.set(database=dbname)
    engine = create_engine(target)
    try:
        config = Config("backend/alembic.ini")
        config.attributes["database_url"] = target.render_as_string(hide_password=False)
        command.upgrade(config, "head")
        with engine.begin() as c:
            c.execute(text("GRANT USAGE ON SCHEMA public TO assessment_backend"))
            assert c.execute(
                text(
                    "SELECT relrowsecurity FROM pg_class WHERE oid='public.account_device_links'::regclass"
                )
            ).scalar()
            assert (
                c.execute(
                    text(
                        "SELECT count(*) FROM pg_policies WHERE tablename='account_device_links' AND roles=ARRAY['assessment_backend']::name[]"
                    )
                ).scalar()
                == 3
            )
            assert c.execute(
                text(
                    "SELECT has_table_privilege('assessment_backend','account_device_links','SELECT,INSERT,UPDATE')"
                )
            ).scalar()
            assert not c.execute(
                text(
                    "SELECT has_table_privilege('assessment_backend','account_device_links','DELETE')"
                )
            ).scalar()
            # Production baseline grants for accounts precede the additive updated_at grant.
            c.execute(text("GRANT SELECT ON student_accounts TO assessment_backend"))
            c.execute(
                text(
                    "CREATE POLICY test_account_read ON student_accounts FOR SELECT TO assessment_backend USING(true)"
                )
            )
            c.execute(
                text(
                    "CREATE POLICY test_account_update ON student_accounts FOR UPDATE TO assessment_backend USING(true) WITH CHECK(true)"
                )
            )
            account, device, link = uuid4(), uuid4(), uuid4()
            c.execute(
                text(
                    "INSERT INTO student_accounts VALUES (:id,'permissions@test','Student','active',now(),now())"
                ),
                {"id": account},
            )
            device_pk = c.execute(
                text(
                    "INSERT INTO devices(device_id,status,created_at) VALUES (:id,'active',now()) RETURNING id"
                ),
                {"id": device},
            ).scalar()
            c.execute(text("SET LOCAL ROLE assessment_backend"))
            c.execute(
                text(
                    "INSERT INTO account_device_links(id,account_id,device_id,status,created_at) VALUES (:id,:account,:device,'active',now())"
                ),
                {"id": link, "account": account, "device": device_pk},
            )
            assert (
                c.execute(
                    text("SELECT status FROM account_device_links WHERE id=:id"), {"id": link}
                ).scalar()
                == "active"
            )
            c.execute(
                text(
                    "UPDATE account_device_links SET status='revoked',revoked_at=now() WHERE id=:id"
                ),
                {"id": link},
            )
            c.execute(
                text("UPDATE student_accounts SET updated_at=now() WHERE id=:id"), {"id": account}
            )
            c.execute(text("RESET ROLE"))
            for role in ("anon", "authenticated"):
                if c.execute(
                    text("SELECT EXISTS(SELECT 1 FROM pg_roles WHERE rolname=:role)"),
                    {"role": role},
                ).scalar():
                    assert not c.execute(
                        text("SELECT has_table_privilege(:role,'account_device_links','SELECT')"),
                        {"role": role},
                    ).scalar()
                    with pytest.raises(DBAPIError):
                        with c.begin_nested():
                            c.execute(text(f"SET LOCAL ROLE {role}"))
                            c.execute(text("SELECT * FROM account_device_links"))
    finally:
        engine.dispose()
        with control.connect() as c:
            c.execute(text(f'DROP DATABASE "{dbname}" WITH (FORCE)'))
            if created_role:
                c.execute(text("DROP ROLE assessment_backend"))
            for browser_role in created_browser_roles:
                c.execute(text(f"DROP ROLE {browser_role}"))
        control.dispose()
