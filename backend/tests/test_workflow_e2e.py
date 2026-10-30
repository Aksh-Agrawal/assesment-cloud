"""New self-service setup through real device clients, offline practice and history."""

import json
import os
import sys
from pathlib import Path
from uuid import uuid4

import pytest

if not os.environ.get("DEVICE_REPO_PATH"):
    pytest.skip("Set DEVICE_REPO_PATH", allow_module_level=True)
sys.path.append(os.environ["DEVICE_REPO_PATH"])
import httpx
from app.assessment import AssessmentApplication
from app.auth.account_device import sync_account
from app.auth.credentials import CredentialStore
from app.auth.pairing import PairingClient
from app.config import AppConfig
from app.content.client import ContentApiClient
from app.content.profile_library import download_for_profile, refresh_library
from app.core.models import Profile
from app.data.repo import Repository
from app.sync.client import SyncApiClient
from app.sync.payloads import build_upload_payload
from app.ui.controller import UIController
from app.ui.router import UIScreen

from backend.app.config import Settings
from backend.app.main import create_app
from backend.tests.test_end_to_end import LocalUvicorn
from backend.tools.seed_demo_library import seed


def test_new_account_device_samples_private_upload_offline_resume_history(tmp_path):
    cloud = create_app(
        Settings(
            database_url=f"sqlite:///{(tmp_path / 'cloud.db').as_posix()}",
            content_storage_path=tmp_path / "objects",
        )
    )
    server = LocalUvicorn(cloud)
    server.start()
    try:
        with httpx.Client(
            base_url=server.base_url, headers={"Origin": "http://localhost:3000"}
        ) as web:
            base = "/api/v1/student"
            assert (
                web.post(
                    base + "/auth/register",
                    json={
                        "email": "e2e@test",
                        "password": "long-test-password",
                        "display_name": "Aksh",
                    },
                ).status_code
                == 201
            )
            profiles = [
                web.post(base + "/profiles", json={"name": n, "exam_context": n}).json()
                for n in ("NEET", "JEE", "UPSC")
            ]
            assert (
                web.post(
                    base + "/profiles", json={"name": "fourth", "exam_context": "x"}
                ).status_code
                == 409
            )
            path, store = tmp_path / "pi.db", CredentialStore(tmp_path / "credentials.json")
            config = AppConfig(api_base_url=server.base_url)
            with Repository(path) as repo:
                repo.create_profile(Profile("legacy", "Legacy Student"))
                device_id = repo.get_or_create_device_id()
            with PairingClient(server.base_url) as pairing:
                intent = pairing.request(device_id, "Assessment Pi")
                assert (
                    web.post(base + "/devices/preview", json={"code": intent.code}).status_code
                    == 200
                )
                assert (
                    web.post(base + "/devices/connect", json={"code": intent.code}).status_code
                    == 200
                )
                pairing.claim(intent, store, device_id)
            with cloud.state.session_factory() as session:
                seed(session, cloud.state.storage)
                seed(session, cloud.state.storage)
            assert len(web.get(base + "/library").json()["items"]) == 4
            source = json.loads(Path("content/sample_set_1.json").read_text())
            upload = web.post(base + "/uploads", json=source)
            assert upload.status_code == 201, upload.text
            sid = upload.json()["set_id"]
            with Repository(path) as repo:
                data = sync_account(config, store, repo)
                assert len(data["profiles"]) == 3
                assert repo.get_profile("legacy").ownership_state == "legacy_unclaimed"
                c = UIController(repo, startup=True)
                c.finish_splash()
                assert c.screen is UIScreen.PROFILE
                assert len(c.profiles) == 3
                assert all(p.id != "legacy" for p in c.profiles)
                assert not any("Create" in ch.label for ch in c.choices)
            # Restart database/controller with no network action: cached picker.
            with Repository(path) as repo:
                c = UIController(repo, startup=True)
                c.finish_splash()
                assert c.screen is UIScreen.PROFILE and len(c.profiles) == 3
            pid = profiles[0]["id"]
            for set_id in ("demo-sample-1", sid):
                selection = web.post(
                    base + "/profiles/" + pid + "/library", json={"set_id": set_id}
                ).json()
                linked = next(p for p in data["profiles"] if p["id"] == pid)
                local_id, link_id = linked["local_profile_id"], linked["link_id"]
                assert (
                    web.post(
                        base + "/profiles/" + pid + "/library/" + selection["id"] + "/deliveries",
                        json={"link_id": link_id},
                    ).status_code
                    == 201
                )
                with (
                    Repository(path) as repo,
                    ContentApiClient(
                        server.base_url,
                        auth_token=store.load_safe().token,
                        local_profile_id=local_id,
                        link_id=link_id,
                    ) as client,
                ):
                    packs = refresh_library(repo, client, local_id, link_id)
                    pack = next(p for p in packs if p.set_id == set_id)
                    assert (
                        download_for_profile(
                            repo,
                            client,
                            local_id,
                            link_id,
                            pack,
                            temp_directory=tmp_path,
                            max_pack_bytes=10**6,
                        ).status.value
                        == "INSTALLED"
                    )
                    assert repo.visible_question_sets(data["profiles"][1]["local_profile_id"]) == ()
                delivery_state = web.get(base + "/profiles/" + pid + "/library").json()
                received = next(s for s in delivery_state if s["set_id"] == set_id)
                assert received["deliveries"][0]["status"] == "installed"
                # Assessment has no HTTP client. Reopen to prove offline resume.
                with Repository(path) as repo:
                    app = AssessmentApplication(repo)
                    attempt = app.start_test(local_id, set_id, 1)
                    app.select_answer(app.current_question().correct_key)
                    app.continue_unrated()
                    app.pause()
                with Repository(path) as repo:
                    app = AssessmentApplication(repo)
                    app.resume_attempt(local_id)
                    for i in range(5):
                        app.go_to_question(i)
                        app.select_answer(app.current_question().correct_key)
                        app.continue_unrated()
                    app.request_submit()
                    app.submit()
                    payload = build_upload_payload(repo, attempt.id)
                    with SyncApiClient(
                        server.base_url, auth_token=store.load_safe().token
                    ) as client:
                        assert client.upload_attempt(payload, attempt.id).status_code == 201
                aid = str(uuid4())
                draft = web.post(
                    base + "/profiles/" + pid + "/practice/start",
                    json={"attempt_id": aid, "set_id": set_id},
                ).json()
                progress = draft["progress"]
                progress["phase"] = "submit_confirm"
                saved = web.patch(
                    base + "/practice/" + aid,
                    json={"revision": 0, "mutation_id": str(uuid4()), "progress": progress},
                ).json()
                assert (
                    web.post(
                        base + "/practice/" + aid + "/submit", json={"revision": saved["revision"]}
                    ).status_code
                    == 200
                )
            history = web.get(base + "/profiles/" + pid + "/history").json()["items"]
            assert len(history) == 4
            assert {h["source"] for h in history} == {"web", "device"}
            assert {h["content_origin"] for h in history} == {"published", "student_created"}
    finally:
        server.stop()
