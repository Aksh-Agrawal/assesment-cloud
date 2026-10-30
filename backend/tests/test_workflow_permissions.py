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
def test_workflow_restricted_role_permissions(tmp_path):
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
            # Changing the existing status constraint must retain delivery RLS/ACLs.
            assert c.execute(text(
                "SELECT relrowsecurity FROM pg_class WHERE oid='public.profile_content_deliveries'::regclass"
            )).scalar()
            for role in ("anon", "authenticated"):
                assert not c.execute(text(
                    "SELECT has_table_privilege(:role,'profile_content_deliveries','SELECT')"
                ), {"role": role}).scalar()
                assert not c.execute(text(
                    "SELECT has_table_privilege(:role,'saved_library_items','SELECT')"
                ), {"role": role}).scalar()
            assert c.execute(text("SELECT relrowsecurity FROM pg_class WHERE oid='public.saved_library_items'::regclass")).scalar()
            assert c.execute(text(
                "SELECT count(*) FROM pg_policies WHERE tablename='profile_content_deliveries'"
            )).scalar() > 0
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
            # Exercise real FK-backed delivery rows as the restricted runtime role.
            import json
            from datetime import UTC, datetime
            from pathlib import Path

            from sqlalchemy.orm import Session

            from backend.app.api.routes.uploads import save_pack
            from backend.app.db.models import LibrarySelection, ProfileDeviceLink, StudyProfile
            from backend.app.services.storage import LocalStorageBackend

            profile_id, selection_id, profile_link, delivery_id = (uuid4() for _ in range(4))
            now = datetime.now(UTC)
            with Session(bind=c) as session:
                session.add(StudyProfile(id=profile_id, account_id=account, name="NEET",
                    exam_context="NEET", status="active", created_at=now, updated_at=now))
                content = json.loads(Path("content/sample_set_1.json").read_text(encoding="utf-8"))
                pack = save_pack(session, LocalStorageBackend(tmp_path / "objects"), content, now)
                pack_id = pack.id
                set_id = pack.set_id
                session.add(LibrarySelection(id=selection_id, student_account_id=account,
                    study_profile_id=profile_id, set_id=pack.set_id, status="active",
                    version_policy="latest_available", created_at=now, updated_at=now))
                session.add(ProfileDeviceLink(id=profile_link, student_account_id=account,
                    study_profile_id=profile_id, device_id=device_pk, local_profile_id="runtime",
                    status="active", created_at=now, updated_at=now))
                session.commit()
            c.execute(text("SET LOCAL ROLE assessment_backend"))
            c.execute(text("INSERT INTO saved_library_items(account_id,set_id,status,created_at,updated_at) "
                           "VALUES(:account,:set_id,'saved',now(),now())"),
                      {"account": account, "set_id": set_id})
            assert c.execute(text("UPDATE saved_library_items SET status='removed' WHERE account_id=:account "
                                  "RETURNING status"), {"account": account}).scalar() == "removed"
            c.execute(text("INSERT INTO profile_content_deliveries(id,selection_id,link_id,status,created_at,updated_at) "
                           "VALUES (:id,:selection,:link,'queued',now(),now())"),
                      {"id": delivery_id, "selection": selection_id, "link": profile_link})
            assert c.execute(text("SELECT status FROM profile_content_deliveries WHERE id=:id"),
                             {"id": delivery_id}).scalar() == "queued"
            for stage in ("device_seen", "downloading", "downloaded", "installed"):
                assert c.execute(text("UPDATE profile_content_deliveries SET status=:state, "
                                      "acknowledged_pack_id=:pack WHERE id=:id RETURNING status"),
                                 {"id": delivery_id, "state": stage, "pack": pack_id}).scalar() == stage
            c.execute(text("UPDATE profile_content_deliveries SET operation='remove',revision=revision+1 "
                           "WHERE id=:id"), {"id": delivery_id})
            for stage in ("removal_requested", "device_seen", "removing", "failed", "removed"):
                assert c.execute(text("UPDATE profile_content_deliveries SET status=:state WHERE id=:id "
                                      "RETURNING status"), {"id": delivery_id, "state": stage}).scalar() == stage
            with pytest.raises(DBAPIError):
                with c.begin_nested():
                    c.execute(text("DELETE FROM profile_content_deliveries WHERE id=:id"), {"id": delivery_id})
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
                    with pytest.raises(DBAPIError):
                        with c.begin_nested():
                            c.execute(text(f"SET LOCAL ROLE {role}"))
                            c.execute(text("SELECT * FROM profile_content_deliveries"))
    finally:
        engine.dispose()
        with control.connect() as c:
            c.execute(text(f'DROP DATABASE "{dbname}" WITH (FORCE)'))
            if created_role:
                c.execute(text("DROP ROLE assessment_backend"))
            for browser_role in created_browser_roles:
                c.execute(text(f"DROP ROLE {browser_role}"))
        control.dispose()
