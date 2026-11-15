"""Real device client, scoped catalogue/download, offline practice and immutable update."""
# ruff: noqa: E402
import os
import sys

import pytest

if not os.environ.get("DEVICE_REPO_PATH"):
    pytest.skip("Set DEVICE_REPO_PATH for real device-client integration", allow_module_level=True)
sys.path.append(os.environ["DEVICE_REPO_PATH"])

import json
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx
from app.assessment import AssessmentApplication
from app.auth.credentials import CredentialStore
from app.auth.pairing import PairingClient
from app.auth.profile_links import ProfileLinkClient
from app.content.client import ContentApiClient
from app.content.profile_library import download_for_profile, refresh_library
from app.core.models import Profile
from app.data.repo import Repository
from app.sync.client import SyncApiClient
from app.sync.payloads import build_upload_payload

from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.services.pairing import approve_pairing
from backend.tests.test_end_to_end import LocalUvicorn
from backend.tests.test_library import publish


def test_real_student_library_to_offline_pi_and_update(tmp_path: Path):
    app = create_app(Settings(database_url=f"sqlite:///{(tmp_path / 'cloud.db').as_posix()}",
                              content_storage_path=tmp_path / "objects"))
    server = LocalUvicorn(app)
    server.start()
    try:
        with httpx.Client(base_url=server.base_url, headers={"Origin": "http://localhost:3000"}) as web:
            web.app = app
            assert web.post("/api/v1/student/auth/register", json={
                "email": "library-student@test", "password": "long-test-password",
                "display_name": "Student A"}).status_code == 201
            profile = web.post("/api/v1/student/profiles",
                               json={"name": "NEET", "exam_context": "NEET"}).json()
            path, store = tmp_path / "pi.db", CredentialStore(tmp_path / "credential.json")
            with Repository(path) as repo:
                repo.create_profile(Profile("p1", "NEET Practice"))
                repo.create_profile(Profile("p2", "Unrelated"))
                device_id = repo.get_or_create_device_id()
            with PairingClient(server.base_url) as pairing:
                intent = pairing.request(device_id, "Library Pi")
                with app.state.session_factory() as session:
                    approve_pairing(session, intent.code, now=datetime.now(UTC))
                pairing.claim(intent, store, device_id)
            intent = web.post("/api/v1/student/profiles/" + profile["id"] + "/link-sessions").json()
            with ProfileLinkClient(server.base_url, auth_token=store.load_safe().token) as linking:
                result = linking.claim(intent["code"], "p1")
            published, data = publish(web)
            assert web.get("/api/v1/student/library").json()["items"]
            selected = web.post("/api/v1/student/profiles/" + profile["id"] + "/library",
                               json={"set_id": "biology-cell-practice-01"}).json()
            web_id = str(uuid4())
            web_base = "/api/v1/student"
            draft = web.post(web_base + "/profiles/" + profile["id"] + "/practice/start",
                json={"attempt_id": web_id, "set_id": "biology-cell-practice-01"}).json()
            progress = deepcopy(draft["progress"])
            progress["responses"][0].update(selected_key=json.loads(data)["questions"][0]["correct_key"],
                                           confidence="sure", marked_review=True)
            progress["phase"] = "submit_confirm"
            saved = web.patch(web_base + "/practice/" + web_id, json={
                "revision": 0, "mutation_id": str(uuid4()), "progress": progress}).json()
            web_result = web.post(web_base + "/practice/" + web_id + "/submit",
                                  json={"revision": saved["revision"]})
            assert web_result.status_code == 200, web_result.text
            assert web_result.json()["source"] == "web"
            assert len(web.get(web_base + "/profiles/" + profile["id"] + "/history").json()["items"]) == 1
            assert web.post("/api/v1/student/profiles/" + profile["id"] + "/library/" +
                selected["id"] + "/deliveries", json={"link_id": result["link_id"]}).status_code == 201
            with Repository(path) as repo:
                repo.apply_profile_link("p1", result)
                with ContentApiClient(server.base_url, auth_token=store.load_safe().token,
                                      local_profile_id="p1", link_id=result["link_id"]) as content:
                    packs = refresh_library(repo, content, "p1", result["link_id"])
                    downloaded = download_for_profile(repo, content, "p1", result["link_id"], packs[0],
                        temp_directory=tmp_path, max_pack_bytes=10**6)
                    assert downloaded.status.value == "INSTALLED"
                assert repo.get_question_set_persistence("biology-cell-practice-01", 1).content_hash == published["sha256"]
                assert repo.visible_question_sets("p2") == ()
            # Reopen locally, with no transport or network client involved in practice.
            with Repository(path) as repo:
                assessment = AssessmentApplication(repo)
                attempt = assessment.start_test("p1", "biology-cell-practice-01", 1)
                assessment.select_answer("A")
                assessment.continue_unrated()
                assessment.pause()
                order = repo.get_attempt_question_order(attempt.id)
            publish(web, version=2)
            with Repository(path) as repo, ContentApiClient(server.base_url,
                    auth_token=store.load_safe().token, local_profile_id="p1",
                    link_id=result["link_id"]) as content:
                packs = refresh_library(repo, content, "p1", result["link_id"])
                assert packs[0].version == 2
                assert download_for_profile(repo, content, "p1", result["link_id"], packs[0],
                    temp_directory=tmp_path, max_pack_bytes=10**6).status.value == "INSTALLED"
                assert AssessmentApplication(repo).resume_attempt("p1").set_version == 1
                assert repo.get_attempt_question_order(attempt.id) == order
                assert repo.visible_question_sets("p2") == ()
                resumed = AssessmentApplication(repo)
                assert resumed.resume_attempt("p1").set_version == 1
                resumed.go_to_question(0)
                for index in range(20):
                    resumed.select_answer(resumed.current_question().correct_key)
                    resumed.continue_unrated()
                    if index < 19:
                        resumed.next_question()
                resumed.request_submit()
                resumed.submit()
                assert web.delete("/api/v1/student/profiles/" + profile["id"] + "/library/" +
                                  selected["id"]).status_code == 200
                assert refresh_library(repo, content, "p1", result["link_id"]) == ()
                assert repo.visible_question_sets("p1") == ()
                assert repo.get_question_set("biology-cell-practice-01", 1) is not None
                payload = build_upload_payload(repo, attempt.id)
                with SyncApiClient(server.base_url, auth_token=store.load_safe().token) as sync:
                    assert sync.upload_attempt(payload, attempt.id).status_code == 201
                    assert sync.upload_attempt(payload, attempt.id).status_code == 201
                history_path = web_base + "/profiles/" + profile["id"] + "/history"
                history = web.get(history_path).json()["items"]
                assert len(history) == 2
                assert {h["source"] for h in history} == {"web", "device"}
                assert {h["attempt_id"] for h in history} == {web_id, attempt.id}
                assert web.get(web_base + "/history/" + web_id).json()["version"] == 1
                assert web.get(web_base + "/history/" + attempt.id).json()["version"] == 1
                web.delete(web_base + "/profiles/" + profile["id"] + "/links/" + result["link_id"])
                assert len(web.get(history_path).json()["items"]) == 2
                # A legacy upload is retained without becoming part of owned history.
                legacy = deepcopy(payload)
                legacy.pop("ownership")
                legacy["attempt_id"] = str(uuid4())
                with SyncApiClient(server.base_url, auth_token=store.load_safe().token) as sync:
                    sync.upload_attempt(legacy, legacy["attempt_id"])
                assert len(web.get(history_path).json()["items"]) == 2
                web.post(web_base + "/auth/logout")
                web.post(web_base + "/auth/register", json={
                    "email": "history-b@test", "password": "long-test-password", "display_name": "B"})
                assert web.get(history_path).status_code == 404
                assert web.get(web_base + "/history/" + web_id).status_code == 404
                assert web.get(web_base + "/history/" + attempt.id).status_code == 404
    finally:
        server.stop()



def test_device_self_service_installs_an_offline_pack(tmp_path):
    """Exercise the real device HTTP contract against the real FastAPI app in process."""
    from fastapi.testclient import TestClient

    from backend.tests.conftest import TOKEN, issue_test_credential
    from backend.tests.test_library import link
    from backend.tests.test_student_identity import create, register

    cloud = create_app(Settings(database_url=f"sqlite:///{(tmp_path / 'bank-cloud.db').as_posix()}",
                                content_storage_path=tmp_path / "bank-objects"))
    with TestClient(cloud, base_url="https://cloud.test") as web:
        issue_test_credential(cloud)
        register(web)
        owner = create(web)
        mapping = link(web, owner)
        published, _ = publish(web)

        def serve(request):
            response = web.request(request.method, request.url.raw_path.decode("ascii"),
                                   headers=request.headers, content=request.content)
            return httpx.Response(response.status_code, headers=response.headers, content=response.content)

        pi_database = tmp_path / "bank-pi.db"
        with Repository(pi_database) as repo:
            repo.create_profile(Profile("p1", "Student"))
            repo.create_profile(Profile("p2", "Other Student"))
            repo.apply_profile_link("p1", mapping)
            with ContentApiClient("https://cloud.test", auth_token=TOKEN, local_profile_id="p1",
                                  link_id=mapping["link_id"], transport=httpx.MockTransport(serve)) as client:
                packs, following = client.browse_question_banks(search="cell")
                assert following is None and len(packs) == 1
                assert repo.visible_question_sets("p1") == ()
                pack = client.request_question_bank(packs[0])
                install = {"temp_directory": tmp_path / "downloads", "max_pack_bytes": 10**6}
                assert download_for_profile(repo, client, "p1", mapping["link_id"],
                                            pack, **install).status.value == "INSTALLED"
                assert download_for_profile(repo, client, "p1", mapping["link_id"],
                                            pack, **install).status.value == "ALREADY_PRESENT"
                assert repo.get_question_set_persistence(pack.set_id, pack.version).content_hash == published["sha256"]
                assert repo.visible_question_sets("p2") == ()
        with Repository(pi_database) as repo:
            assessment = AssessmentApplication(repo)
            assert assessment.start_test("p1", pack.set_id, pack.version).set_version == pack.version
            assert repo.list_question_set_versions(pack.set_id) == (pack.version,)
    cloud.state.engine.dispose()
