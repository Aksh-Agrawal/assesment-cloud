"""Disposable local cloud + real paired device, offline assigned engine, sync and scope."""

# ruff: noqa: E402
import os
import sys

import pytest

if not os.environ.get("DEVICE_REPO_PATH"):
    pytest.skip("Set DEVICE_REPO_PATH for real device integration", allow_module_level=True)
sys.path.append(os.environ["DEVICE_REPO_PATH"])
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
from app.assessment import AssessmentApplication
from app.auth.credentials import CredentialStore
from app.auth.pairing import PairingClient
from app.auth.profile_links import ProfileLinkClient
from app.content.institute_work import InstituteContentClient, download_work, refresh_work
from app.core.models import Profile
from app.data.repo import Repository
from app.sync.client import SyncApiClient
from app.sync.payloads import build_upload_payload

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.services.pairing import approve_pairing
from backend.tests.test_end_to_end import LocalUvicorn
from backend.tests.test_institutes import BASE, S, assigned, complete, join, post, setup, teacher


def test_institute_group_to_offline_pi_result_and_membership_removal(tmp_path):
    app = create_app(
        Settings(
            database_url=f"sqlite:///{(tmp_path / 'cloud.db').as_posix()}",
            content_storage_path=tmp_path / "objects",
        )
    )
    server = LocalUvicorn(app)
    server.start()
    try:
        with httpx.Client(
            base_url=server.base_url, headers={"Origin": "http://localhost:3000"}
        ) as web:
            web.app = app
            _, p, other, i, y, pack = setup(web)
            m = join(web, i)
            a = assigned(web, i, m, pack, True)
            assert web.get(BASE + "/profiles/" + other["id"] + "/institute-work").json() == []
            web_result = complete(web, p, a)
            post(
                web,
                BASE + "/profiles/" + p["id"] + "/library",
                {"set_id": "biology-cell-practice-01"},
                201,
            )
            personal = complete(web, p)
            path = tmp_path / "pi.db"
            store = CredentialStore(tmp_path / "credential.json")
            with Repository(path) as repo:
                repo.create_profile(Profile("p1", "NEET"))
                repo.create_profile(Profile("p2", "Other"))
                device_id = repo.get_or_create_device_id()
            with PairingClient(server.base_url) as pairing:
                intent = pairing.request(device_id, "Institute Pi")
                with app.state.session_factory() as s:
                    approve_pairing(s, intent.code, now=datetime.now(UTC))
                pairing.claim(intent, store, device_id)
            intent = web.post(BASE + "/profiles/" + p["id"] + "/link-sessions").json()
            with ProfileLinkClient(server.base_url, auth_token=store.load_safe().token) as client:
                link = client.claim(intent["code"], "p1")
            with Repository(path) as repo:
                repo.apply_profile_link("p1", link)
                with InstituteContentClient(
                    server.base_url,
                    auth_token=store.load_safe().token,
                    local_profile_id="p1",
                    link_id=link["link_id"],
                ) as content:
                    items = refresh_work(repo, content, "p1", link["link_id"])
                    assert len(items) == 1 and items[0]["assignment_id"] == a["id"]
                    assert (
                        download_work(
                            repo,
                            content,
                            "p1",
                            link["link_id"],
                            a["id"],
                            temp_directory=tmp_path,
                            max_pack_bytes=10**6,
                        ).status.value
                        == "INSTALLED"
                    )
                assert repo.institute_work("p2") == []
                assert (
                    repo.visible_question_sets("p1") == ()
                    and repo.visible_question_sets("p2") == ()
                )
                wrong = web.get(
                    "/api/v1/institute-content/" + link["link_id"] + "/catalog",
                    params={"local_profile_id": "p2"},
                    headers={"Authorization": "Bearer " + store.load_safe().token},
                )
                assert wrong.status_code == 403
                # All remote clients are closed; assessment engine performs no network I/O.
                engine = AssessmentApplication(repo)
                attempt = engine.start_test(
                    "p1", "biology-cell-practice-01", 1, institute_assignment_id=a["id"]
                )
                engine.select_answer("A")
                engine.continue_unrated()
                engine.pause()
            with Repository(path) as repo:
                engine = AssessmentApplication(repo)
                assert engine.resume_attempt("p1").id == attempt.id
                engine.request_submit()
                engine.submit()
                payload = build_upload_payload(repo, attempt.id)
                assert payload["institute_assignment_id"] == a["id"]
                with SyncApiClient(server.base_url, auth_token=store.load_safe().token) as sync:
                    assert sync.upload_attempt(payload, attempt.id).status_code == 201
                    assert sync.upload_attempt(payload, attempt.id).status_code == 201
                history = web.get(BASE + "/profiles/" + p["id"] + "/history").json()["items"]
                assert len(history) == 3
                device_history = next(h for h in history if h["attempt_id"] == attempt.id)
                assert device_history["source"] == "device"
                assert device_history["study_profile_id"] == p["id"]
                assert device_history["set_id"] == payload["question_set"]["set_id"]
                assert device_history["version"] == payload["question_set"]["set_version"]
                assert device_history["institute_assignment_id"] == payload["institute_assignment_id"]
                assert device_history["result"]["score"] == payload["result"]["score"]
                from sqlalchemy import select

                from backend.app.db.models import Attempt
                with app.state.session_factory() as evidence:
                    saved = evidence.scalar(select(Attempt).where(Attempt.device_attempt_id == UUID(attempt.id)))
                    assert len(saved.responses) == len(payload["responses"])
                institute = [h for h in history if h["institute_assignment_id"] == a["id"]]
                assert len(institute) == 2 and {h["source"] for h in institute} == {"web", "device"}
                results = S + "/" + i["id"] + "/assignments/" + a["id"] + "/results"
                assert len(web.get(results).json()[0]["attempts"]) == 2
                assert web.get(results + "/" + attempt.id).status_code == 200
                assert web.get(results + "/" + personal["attempt_id"]).status_code == 404
                teacher(web, "y")
                assert web.get(results).status_code == 404
                assert web.get(S + "/" + i["id"] + "/members").status_code == 404
                teacher(web, "x")
                # A second real local completion remains offline until membership removal.
                repo.mark_attempt_syncing(attempt.id, started_at=datetime.now(UTC))
                repo.mark_attempt_synced(attempt.id, synced_at=datetime.now(UTC))
                late_engine = AssessmentApplication(repo)
                late = late_engine.start_test("p1", "biology-cell-practice-01", 1,
                                             institute_assignment_id=a["id"])
                late_engine.select_answer("B")
                late_engine.continue_unrated()
                late_engine.request_submit()
                late_engine.submit()
                late_payload = build_upload_payload(repo, late.id)
                assert (
                    web.delete(S + "/" + i["id"] + "/members/" + m["membership_id"]).status_code
                    == 200
                )
                with InstituteContentClient(
                    server.base_url,
                    auth_token=store.load_safe().token,
                    local_profile_id="p1",
                    link_id=link["link_id"],
                ) as content:
                    assert refresh_work(repo, content, "p1", link["link_id"]) == []
                assert repo.get_question_set("biology-cell-practice-01", 1) is not None
                assert repo.get_attempt_institute_context(attempt.id)["assignment_id"] == a["id"]
                assert web.get(results).json() == []
                assert web.get(results + "/" + attempt.id).status_code == 404
                assert len(web.get(BASE + "/profiles/" + p["id"] + "/history").json()["items"]) == 3
                assert web.get(BASE + "/profiles/" + p["id"] + "/library").status_code == 200
                # Previously accepted retry still acknowledges immutable evidence after removal.
                with SyncApiClient(server.base_url, auth_token=store.load_safe().token) as sync:
                    assert sync.upload_attempt(payload, attempt.id).status_code == 201
                    pending = dict(payload)
                    pending["attempt_id"] = str(uuid4())
                    from app.sync.errors import PermanentSyncError
                    with pytest.raises(PermanentSyncError):
                        sync.upload_attempt(pending, pending["attempt_id"])
                from app.sync.worker import SyncWorker
                from app.ui.controller import UIController
                with SyncApiClient(server.base_url, auth_token=store.load_safe().token) as sync:
                    outcome = SyncWorker(repo, sync).run_sync_once()
                assert outcome.permanent_failures == 1
                assert repo.get_attempt_sync_state(late.id).error_kind == "permanent"
                assert build_upload_payload(repo, late.id) == late_payload
                assert UIController(repo).sync_label == "Sync attention required"
                assert repo.sync_diagnostic_summary()["attention_required"] == 1
                assert len(web.get(BASE + "/profiles/" + p["id"] + "/history").json()["items"]) == 3
                assert web_result["institute_assignment_id"] == a["id"]
    finally:
        server.stop()
