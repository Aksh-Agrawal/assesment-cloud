"""Fresh disposable PostgreSQL database: migration grants and RLS, no production access."""

import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError


@pytest.mark.postgres
def test_workflow_restricted_role_permissions(tmp_path):
    raw = os.environ.get("WORKFLOW_TEST_ADMIN_URL") or os.environ.get("TEST_DATABASE_URL")
    if not raw:
        pytest.skip("TEST_DATABASE_URL not configured")
    url = make_url(raw)
    assert "test" in (url.database or "").lower()
    assert url.host in {"localhost", "127.0.0.1"}, "Restricted-role fixtures require a disposable local server"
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
        command.upgrade(config, "20261117_01")
        # Reproduce the existing server's read-only catalog grants. The additive
        # migrations are required to preserve them, rather than provision them.
        with engine.begin() as c:
            for table in ("content_versions", "question_packs", "question_sets"):
                c.execute(text(f"GRANT SELECT ON {table} TO assessment_backend"))
                c.execute(text(f"CREATE POLICY test_catalog_read ON {table} FOR SELECT TO assessment_backend USING(true)"))
        def authorization_snapshot():
            # Additive Phase 3/4 tables have their own assertions below. Every
            # pre-existing table, column grant, policy and trigger stays exact.
            additions = "('content_import_jobs','source_assets','learning_resources','resource_collections','assignment_submissions','assignment_submission_revisions','assignment_attachments','assignment_feedback','assignment_submission_assets','personal_study_tasks','resource_assets','resource_collection_items','resource_profiles','knowledge_concepts','concept_aliases','question_metadata','question_concept_mappings','concept_prerequisites')"
            with engine.connect() as connection:
                tables = connection.execute(text(
                    "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,c.relacl::text "
                    "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                    f"WHERE n.nspname='public' AND c.relkind='r' AND c.relname NOT IN {additions} ORDER BY c.relname"
                )).all()
                policies = connection.execute(text(
                    "SELECT tablename,policyname,roles::text,cmd,qual,with_check FROM pg_policies "
                    f"WHERE schemaname='public' AND tablename NOT IN {additions} ORDER BY tablename,policyname"
                )).all()
                columns = connection.execute(text(
                    "SELECT t.relname,a.attname,a.attacl::text FROM pg_attribute a "
                    "JOIN pg_class t ON t.oid=a.attrelid "
                    "JOIN pg_namespace n ON n.oid=t.relnamespace "
                    "WHERE n.nspname='public' AND t.relkind='r' AND a.attnum>0 "
                    f"AND NOT a.attisdropped AND t.relname NOT IN {additions} "
                    "AND NOT (t.relname='institute_assignments' AND a.attname IN ('assignment_type','accept_late','max_score','subject')) ORDER BY t.relname,a.attname"
                )).all()
                triggers = connection.execute(text(
                    "SELECT c.relname,t.tgname,pg_get_triggerdef(t.oid) "
                    "FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
                    "JOIN pg_namespace n ON n.oid=c.relnamespace "
                    f"WHERE n.nspname='public' AND NOT t.tgisinternal AND c.relname NOT IN {additions} ORDER BY c.relname,t.tgname"
                )).all()
                functions = connection.execute(text(
                    "SELECT pg_get_functiondef(p.oid),p.prosecdef,p.proacl::text "
                    "FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                    "WHERE n.nspname='public' AND p.proname='assessment_immutable_artifact'"
                )).all()
                return tables, policies, columns, triggers, functions

        baseline_authorization = authorization_snapshot()
        for revision in ("20261120_01", "20261120_02", "head"):
            command.upgrade(config, revision)
            assert authorization_snapshot() == baseline_authorization
        with engine.begin() as c:
            c.execute(text("GRANT USAGE ON SCHEMA public TO assessment_backend"))
            for table in ("content_import_jobs", "source_assets", "learning_resources"):
                assert c.execute(text(
                    "SELECT relrowsecurity FROM pg_class WHERE oid=CAST(:table AS regclass)"
                ), {"table": "public." + table}).scalar()
                for action in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    assert c.execute(text(
                        "SELECT has_table_privilege('assessment_backend',:table,:action)"
                    ), {"table": table, "action": action}).scalar()
                assert c.execute(text(
                    "SELECT count(*) FROM pg_policies WHERE tablename=:table "
                    "AND roles=ARRAY['assessment_backend']::name[]"
                ), {"table": table}).scalar() == 4
            import importlib
            phase4 = importlib.import_module("backend.alembic.versions.20261122_02_assignment_resources")
            phase5 = importlib.import_module("backend.alembic.versions.20261122_03_knowledge_concepts")
            for table in phase5.TABLES:
                assert c.execute(text("SELECT relrowsecurity FROM pg_class WHERE oid=CAST(:table AS regclass)"), {"table": "public." + table}).scalar()
                for action in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    allowed = table != "question_concept_mappings" or action in ("SELECT", "INSERT")
                    assert c.execute(text("SELECT has_table_privilege('assessment_backend',:table,:action)"), {"table": table, "action": action}).scalar() is allowed
                assert c.execute(text("SELECT count(*) FROM pg_policies WHERE tablename=:table AND roles=ARRAY['assessment_backend']::name[]"), {"table": table}).scalar() == (2 if table == "question_concept_mappings" else 4)
            for table in phase4.TABLES:
                assert c.execute(text("SELECT relrowsecurity FROM pg_class WHERE oid=CAST(:table AS regclass)"), {"table":"public."+table}).scalar()
                for action in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    allowed = table not in phase4.IMMUTABLE or action in ("SELECT", "INSERT")
                    assert c.execute(text("SELECT has_table_privilege('assessment_backend',:table,:action)"), {"table":table,"action":action}).scalar() is allowed
                assert c.execute(text("SELECT count(*) FROM pg_policies WHERE tablename=:table AND roles=ARRAY['assessment_backend']::name[]"), {"table":table}).scalar() == (2 if table in phase4.IMMUTABLE else 4)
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
                    "SELECT EXISTS(SELECT 1 FROM pg_class t JOIN pg_namespace n ON n.oid=t.relnamespace "
                    "WHERE n.nspname='public' AND t.relkind='r' "
                    "AND has_table_privilege(:role,t.oid,'SELECT'))"
                ), {"role": role}).scalar()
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
            from backend.app.db.models import (
                AdminUser,
                ContentVersion,
                LibrarySelection,
                ProfileDeviceLink,
                StudyProfile,
            )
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
                version_id = session.scalar(select(ContentVersion.id).where(ContentVersion.pack_id == pack_id))
                reviewer = AdminUser(email="runtime-curator@test.example", password_hash="unused",
                                     role="admin", active=True)
                session.add(reviewer)
                session.flush()
                reviewer_id = reviewer.id
                session.add(LibrarySelection(id=selection_id, student_account_id=account,
                    study_profile_id=profile_id, set_id=pack.set_id, status="active",
                    version_policy="latest_available", created_at=now, updated_at=now))
                session.add(ProfileDeviceLink(id=profile_link, student_account_id=account,
                    study_profile_id=profile_id, device_id=device_pk, local_profile_id="runtime",
                    status="active", created_at=now, updated_at=now))
                session.commit()
            c.execute(text("SET LOCAL ROLE assessment_backend"))
            # Run the actual Phase 5 services under RLS and runtime grants. Catalog
            # inspection alone cannot establish that their joins, locks and writes work.
            from types import SimpleNamespace

            from backend.app.services import concepts

            with Session(bind=c) as session:
                reviewer = SimpleNamespace(id=reviewer_id)
                basic, advanced = uuid4(), uuid4()
                for identity, slug in ((basic, "basic"), (advanced, "advanced")):
                    concepts.save_concept(session, identity, dict(namespace="runtime-fixture",
                        slug=slug, subject="Biology", chapter="Cells", name=slug.title(),
                        description=None, parent_id=None, status="active",
                        provenance="Synthetic runtime permission fixture", expected_revision=0), reviewer, now)
                updated = concepts.concept_view(concepts.require_concept(session, basic))
                updated.pop("id")
                updated["expected_revision"] = updated.pop("revision")
                updated["name"] = "Reviewed foundation"
                assert concepts.save_concept(session, basic, updated, reviewer, now)["revision"] == 2
                concepts.add_alias(session, basic, "Foundation", "Synthetic reviewed alias", reviewer)
                assert concepts.resolve_alias(session, "runtime-fixture", "Biology", "Cells",
                                              "foundation")["status"] == "resolved"
                concepts.save_prerequisite(session, basic, advanced, 0, True,
                                           "Synthetic reviewed dependency", reviewer, now)
                question = content["questions"][0]["id"]
                for revision, status in enumerate(("approved", "rejected", "approved")):
                    result = concepts.save_mapping(session, version_id, question, advanced, revision,
                                                   status, "Synthetic exact-version review", reviewer, now)
                    assert result["revision"] == revision + 1
                concepts.rebuild_version(session, version_id, now)
                assert concepts.mapped_questions(session, [version_id])[version_id, question][0]["id"] == advanced
                for statement in (
                    "UPDATE question_concept_mappings SET status='rejected'",
                    "DELETE FROM question_concept_mappings",
                ):
                    with pytest.raises(DBAPIError), session.begin_nested():
                        session.execute(text(statement))
                assert session.scalar(text("SELECT count(*) FROM question_concept_mappings")) == 3
            # Exercise new RLS policies with FK-backed rows, rather than only
            # inspecting grants as the migration owner.
            from backend.app.db.models import ContentImportJob, LearningResource, SourceAsset

            with Session(bind=c) as session:
                job = ContentImportJob(id=uuid4(), owner_account_id=account,
                    study_profile_id=profile_id, idempotency_key=uuid4().hex,
                    input_sha256="0" * 64, status="needs_review", draft={"questions": []},
                    created_at=now, updated_at=now)
                session.add(job)
                session.flush()
                asset = SourceAsset(id=uuid4(), job_id=job.id, owner_account_id=account,
                    original_filename="questions.csv", mime_type="text/csv", format="csv",
                    byte_size=1, sha256="0" * 64, storage_key="test-source.csv", position=0,
                    created_at=now)
                resource = LearningResource(id=uuid4(), job_id=job.id, owner_account_id=account,
                    study_profile_id=profile_id, title="Ungraded", data={}, created_at=now)
                session.add_all([asset, resource])
                session.flush()
                assert session.get(ContentImportJob, job.id).status == "needs_review"
                job.status, asset.retention_state, resource.title = "cancelled", "deleted", "Retained review"
                session.flush()
                session.expire_all()
                assert session.get(LearningResource, resource.id).title == "Retained review"
                session.delete(resource)
                session.delete(asset)
                session.flush()
                session.delete(job)
                session.flush()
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
