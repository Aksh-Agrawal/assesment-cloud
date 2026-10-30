"""Real HTTP cross-repository student linking and owned attempt sync."""
# ruff: noqa: E402
import os
import sys

import pytest

if not os.environ.get("DEVICE_REPO_PATH"):
    pytest.skip("Set DEVICE_REPO_PATH for device integration", allow_module_level=True)
sys.path.append(os.environ["DEVICE_REPO_PATH"])

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx
from app.auth.credentials import CredentialStore
from app.auth.pairing import PairingClient
from app.auth.profile_links import ProfileLinkClient
from app.core.models import Profile
from app.data.repo import Repository
from app.sync.client import SyncApiClient
from app.sync.payloads import build_upload_payload
from sqlalchemy import func, select

from backend.app.config import Settings
from backend.app.db.models import Attempt
from backend.app.main import create_app
from backend.app.services.pairing import approve_pairing
from backend.tests.test_end_to_end import PROFILE_ID, LocalUvicorn, complete_offline_assessment


def test_real_student_device_link_restart_and_owned_sync(tmp_path: Path):
    application = create_app(Settings(database_url=f"sqlite:///{(tmp_path / 'cloud.db').as_posix()}"))
    server = LocalUvicorn(application)
    server.start()
    try:
        with httpx.Client(base_url=server.base_url, headers={"Origin": "http://localhost:3000"}) as web:
            account = web.post("/api/v1/student/auth/register", json={
                "email": "student-a@example.test", "password": "test-password-long",
                "display_name": "Student A",
            }).json()
            profile = web.post("/api/v1/student/profiles", json={"name": "NEET", "exam_context": "NEET"}).json()
            path = tmp_path / "pi.db"
            with Repository(path) as repo:
                repo.create_profile(Profile(PROFILE_ID, "NEET Practice"))
                repo.create_profile(Profile("other", "Other local"))
                device_id = repo.get_or_create_device_id()
            store = CredentialStore(tmp_path / "credential.json")
            with PairingClient(server.base_url) as pairing:
                intent = pairing.request(device_id, "Test Pi")
                with application.state.session_factory() as session:
                    approve_pairing(session, intent.code, now=datetime.now(UTC))
                pairing.claim(intent, store, device_id)
            code = web.post("/api/v1/student/profiles/" + profile["id"] + "/link-sessions").json()
            with ProfileLinkClient(server.base_url, auth_token=store.load_safe().token) as client:
                linked = client.claim(code["code"], PROFILE_ID)
            with Repository(path) as repo:
                repo.apply_profile_link(PROFILE_ID, linked)
                repo.cache_profile_library(PROFILE_ID, linked["link_id"],
                    [{"set_id": "biology-cell-practice-01", "version": 1}])
                assert repo.get_profile("other").ownership_state == "legacy_unclaimed"
            # Reopen the real SQLite repository before running the existing full assessment flow.
            with Repository(path) as repo:
                assert repo.get_profile(PROFILE_ID).cloud_account_id == account["id"]
                attempt_id = complete_offline_assessment(repo)
                payload = build_upload_payload(repo, attempt_id)
                assert payload["ownership"]["study_profile_id"] == profile["id"]
                with SyncApiClient(server.base_url, auth_token=store.load_safe().token) as sync:
                    assert sync.upload_attempt(payload, attempt_id).status_code == 201
                    assert sync.upload_attempt(payload, attempt_id).status_code == 201
            with application.state.session_factory() as session:
                assert session.scalar(select(func.count(Attempt.id))) == 1
                attempt = session.scalar(select(Attempt))
                assert attempt.study_profile_id == UUID(profile["id"])
                assert attempt.ownership_state == "owned"
            with ProfileLinkClient(server.base_url, auth_token=store.load_safe().token) as client:
                revoked = client.unlink(PROFILE_ID, linked["link_id"])
            with Repository(path) as repo:
                repo.apply_profile_link(PROFILE_ID, revoked)
                assert repo.get_profile(PROFILE_ID).link_state == "unlinked"
                assert repo.get_attempt_ownership(attempt_id)["link_id"] == linked["link_id"]
            with application.state.session_factory() as session:
                assert session.scalar(select(Attempt)).study_profile_id == UUID(profile["id"])
            web.post("/api/v1/student/auth/logout")
            web.post("/api/v1/student/auth/register", json={
                "email": "student-b@example.test", "password": "test-password-long",
                "display_name": "Student B",
            })
            assert web.get("/api/v1/student/profiles/" + profile["id"]).status_code == 404
            assert web.get("/api/v1/student/profiles/" + profile["id"] + "/links").status_code == 404
            assert web.get("/api/v1/admin/results").status_code == 401
    finally:
        server.stop()
