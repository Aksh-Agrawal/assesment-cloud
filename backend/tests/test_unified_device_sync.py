"""Real authenticated cloud routes plus the device reconciliation and SQLite cache."""
# ruff: noqa: E402
import json
import os
import sys
import time
from uuid import UUID, uuid4

import pytest

if not os.environ.get("DEVICE_REPO_PATH"):
    pytest.skip("Set DEVICE_REPO_PATH for device integration", allow_module_level=True)
sys.path.append(os.environ["DEVICE_REPO_PATH"])

import httpx
from app.api.client import DeviceApi
from app.assessment import AssessmentApplication
from app.auth.credentials import CredentialStore, DeviceCredential
from app.config import AppConfig
from app.core.models import Profile
from app.data.repo import Repository
from app.sync import service
from app.sync.scheduler import AutoSyncScheduler
from app.ui.controller import UIController
from app.ui.device import DeviceConsole
from sqlalchemy import select

from backend.app.db.models import AccountDeviceLink, Device
from backend.tests.conftest import DEVICE_UUID, TOKEN, issue_test_credential
from backend.tests.test_library import publish, select_pack
from backend.tests.test_practice import confirm, start
from backend.tests.test_student_identity import BASE, ORIGIN, create, register


@pytest.fixture
def setup_sync(client, tmp_path, monkeypatch):
    publish(client)
    account = register(client)
    profiles = [create(client, name) for name in ("A", "B", "C")]
    with client.app.state.session_factory() as session:
        device = session.scalar(select(Device).where(Device.device_id == DEVICE_UUID))
        session.add(AccountDeviceLink(id=uuid4(), account_id=UUID(account["id"]),
            device_id=device.id, status="active", created_at=client.app.state.clock()))
        session.commit()
    config = AppConfig(database_path=tmp_path / "pi.db", api_base_url="https://cloud.test",
        credential_path=tmp_path / "credential.json", content_download_directory=tmp_path)
    store = CredentialStore(config.credential_path)
    store.save(DeviceCredential(str(DEVICE_UUID), TOKEN))
    with Repository(config.database_path, device_id=str(DEVICE_UUID)):
        pass
    requests, faults = [], {}

    def bridge(request):
        requests.append((request.method, request.url.path, str(request.url.query)))
        fault = next((value for key, value in faults.items() if key in request.url.path), None)
        if callable(fault):
            fault = fault(request)
        if isinstance(fault, Exception):
            raise fault
        if fault:
            return httpx.Response(fault, json={"detail": {"code": "profile_not_available"}})
        response = client.request(request.method, str(request.url), content=request.content,
                                  headers=dict(request.headers))
        return httpx.Response(response.status_code, content=response.content, headers=response.headers)

    transport = httpx.MockTransport(bridge)
    monkeypatch.setattr(service, "DeviceApi", lambda config: DeviceApi(config, store=store, transport=transport))
    service.run_cycle(config, refresh=True)
    mappings = client.get("/api/v1/device-account", headers={"Authorization": "Bearer " + TOKEN}).json()["profiles"]
    return config, store, profiles, mappings, requests, faults


def deliver(client, profile, mapping):
    selection = select_pack(client, profile)
    path = BASE + "/profiles/" + profile["id"] + "/library/" + selection["id"]
    assert client.post(path + "/deliveries", headers=ORIGIN,
        json={"link_id": mapping["link_id"]}).status_code == 201
    return path


def test_remove_readd_offline_online_and_cached_reenable(client, setup_sync):
    config, _, profiles, mappings, requests, faults = setup_sync
    mapping = next(m for m in mappings if m["id"] == profiles[0]["id"])
    target = deliver(client, profiles[0], mapping)
    base = target.rsplit("/", 1)[0]
    local = mapping["local_profile_id"]
    service.run_cycle(config, refresh=True)
    downloads_before = sum("/packs/" in path for _, path, _ in requests)
    for complete in (True, False, True, False):
        assert client.delete(target, headers=ORIGIN).status_code == 200
        if complete:
            service.run_cycle(config, refresh=True)
            with Repository(config.database_path) as repo:
                assert repo.visible_question_sets(local) == ()
                assert repo.get_question_set("biology-cell-practice-01", 1)
        else:
            faults["/api/v1/device-account"] = httpx.ConnectError("offline")
            with pytest.raises(httpx.ConnectError):
                service.run_cycle(config, refresh=True)
        added = client.post(base, headers=ORIGIN, json={"set_id": "biology-cell-practice-01"})
        assert added.status_code == 201
        faults.clear()
        AutoSyncScheduler(config).tick()  # Automatic reconciliation toward latest intent.
        with Repository(config.database_path) as repo:
            assert repo.visible_question_sets(local)
            assert not repo.visible_question_sets("cloud-" + profiles[1]["id"])
        row = client.get(base).json()[0]
        assert row["status"] == "active" and row["deliveries"][0]["status"] == "installed"
    assert sum("/packs/" in path for _, path, _ in requests) == downloads_before


def test_readd_during_final_removal_ack_recovers_without_redownload(client, setup_sync):
    config, _, profiles, mappings, requests, faults = setup_sync
    mapping = next(m for m in mappings if m["id"] == profiles[0]["id"])
    target = deliver(client, profiles[0], mapping)
    base = target.rsplit("/", 1)[0]
    service.run_cycle(config, refresh=True)
    initial_downloads = sum("/packs/" in path for _, path, _ in requests)
    assert client.delete(target, headers=ORIGIN).status_code == 200
    def race(request):
        if b'"removed"' in request.content:
            faults.clear()
            assert client.post(base, headers=ORIGIN, json={"set_id": "biology-cell-practice-01"}).status_code == 201
        return None
    faults["/operations/"] = race
    first = service.run_cycle(config, refresh=True)
    assert first.stage_failures  # Obsolete ACK cannot certify current intent.
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        assert repo.visible_question_sets(mapping["local_profile_id"])
    assert client.get(base).json()[0]["deliveries"][0]["status"] == "installed"
    assert sum("/packs/" in path for _, path, _ in requests) == initial_downloads


def test_add_remove_browser_down_pi_up_dedupe_isolation_and_update_404(client, setup_sync):
    config, _, profiles, mappings, _, _ = setup_sync
    mapping = next(m for m in mappings if m["id"] == profiles[0]["id"])
    target = deliver(client, profiles[0], mapping)
    draft = confirm(client, start(client, profiles[0]))
    completed = client.post(BASE + "/practice/" + draft["attempt_id"] + "/submit",
        headers=ORIGIN, json={"revision": draft["revision"]})
    assert completed.status_code == 200
    now = [0.0]
    scheduler = AutoSyncScheduler(config, clock=lambda: now[0], jitter=lambda: 0)
    scheduler.tick()  # Automatic add and browser history down-sync.
    local = mapping["local_profile_id"]
    with Repository(config.database_path) as repo:
        assert repo.visible_question_sets(local)
        assert not repo.visible_question_sets("cloud-" + profiles[1]["id"])
        assert repo.get_attempt(draft["attempt_id"]) is None  # Never fake a native attempt.
        assert len(repo.completed_results(local)) == 1
        app = AssessmentApplication(repo)
        app.start_test(local, "biology-cell-practice-01", 1)
        app.request_submit()
        app.submit()
        pi_id = app.engine.attempt.id
        repo.set_setting("automatic_sync", "0")
    for _ in range(10):
        result = service.run_cycle(config, refresh=True)  # Manual sync even with auto off.
        assert not (result.stage_failures or result.authentication_failures or result.permanent_failures)
    with Repository(config.database_path) as repo:
        assert len(repo.completed_results(local)) == 2
        assert repo.completed_results("cloud-" + profiles[1]["id"]) == []
        ctrl = UIController(repo, startup=True)
        ctrl.profile_index = next(i for i, p in enumerate(ctrl.profiles) if p.id == local)
        assert len(ctrl.history_items) == 2  # Pi upload down-sync does not duplicate local history.
        assert repo.get_setting("last_update_check") == "No update available"
        assert repo.get_setting("connectivity_sync") == "Up to date"
    history = client.get(BASE + "/profiles/" + profiles[0]["id"] + "/history").json()["items"]
    assert {row["attempt_id"] for row in history} == {pi_id, draft["attempt_id"]}
    assert client.get(target.rsplit("/", 1)[0]).json()[0]["deliveries"][0]["status"] == "installed"
    assert client.delete(target, headers=ORIGIN).status_code == 200
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        assert not repo.visible_question_sets(local)
        assert repo.get_question_set("biology-cell-practice-01", 1)
        assert repo.get_attempt(pi_id).status.value == "completed"
    assert client.get(target.rsplit("/", 1)[0]).json() == []


def test_archive_cached_profile_restore_and_no_repeated_requests(client, setup_sync):
    config, _, profiles, mappings, requests, _ = setup_sync
    # Existing device: three currently authorized profiles and an old fourth cache row.
    old_profile, old_link = str(uuid4()), str(uuid4())
    old_local = "cloud-" + old_profile
    with Repository(config.database_path) as repo:
        repo.create_profile(Profile(old_local, "Old profile"))
        repo.apply_profile_link(old_local, {"status": "linked", "link_id": old_link,
            "student_account_id": mappings[0]["account_id"], "study_profile_id": old_profile,
            "local_profile_id": old_local, "account_display_name": "Student", "study_profile_name": "Old"})
    requests.clear()
    service.run_cycle(config, refresh=True)
    assert not any(old_link in path for _, path, _ in requests)
    with Repository(config.database_path) as repo:
        assert repo.get_profile(old_local).link_state == "unlinked"
        assert sum(p.link_state == "linked" for p in repo.list_profiles()) == 3
    mapping = next(m for m in mappings if m["id"] == profiles[0]["id"])
    deliver(client, profiles[0], mapping)
    service.run_cycle(config, refresh=True)
    local = mapping["local_profile_id"]
    with Repository(config.database_path) as repo:
        app = AssessmentApplication(repo)
        app.start_test(local, "biology-cell-practice-01", 1)
        app.request_submit()
        app.submit()
        pi_id = app.engine.attempt.id
    service.run_cycle(config, refresh=True)
    url = BASE + "/profiles/" + profiles[0]["id"]
    assert client.post(url + "/archive", headers=ORIGIN).status_code == 200
    assert client.get("/api/v1/profile-content/" + mapping["link_id"] + "/history",
        params={"local_profile_id": local}, headers={"Authorization": "Bearer " + TOKEN}).status_code == 403
    requests.clear()
    for _ in range(2):
        service.run_cycle(config, refresh=True)
    assert not any(mapping["link_id"] in path for _, path, _ in requests)
    with Repository(config.database_path) as repo:
        assert repo.get_profile(local).link_state == "unlinked"
        assert not repo.visible_question_sets(local)
        assert repo.get_attempt(pi_id).status.value == "completed"
        assert repo.get_setting("connectivity_sync") == "Up to date"
    assert client.post(url + "/restore", headers=ORIGIN).status_code == 200
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        assert repo.get_profile(local).link_state == "linked"
        assert repo.get_attempt(pi_id).status.value == "completed"


def test_scoped_403_is_retired_valid_profiles_continue_and_global_auth_is_distinct(client, setup_sync):
    config, _, profiles, mappings, requests, faults = setup_sync
    mapping = next(m for m in mappings if m["id"] == profiles[0]["id"])
    other = next(m for m in mappings if m["id"] == profiles[1]["id"])
    deliver(client, profiles[1], other)
    denied = "/api/v1/profile-content/" + mapping["link_id"]
    faults[denied] = 403
    requests.clear()
    service.run_cycle(config, refresh=True)
    assert sum(denied in path for _, path, _ in requests) == 1
    requests.clear()
    service.run_cycle(config, refresh=True)
    assert not any(mapping["link_id"] in path for _, path, _ in requests)
    with Repository(config.database_path) as repo:
        assert repo.get_profile(mapping["local_profile_id"]).link_state == "unlinked"
        assert repo.visible_question_sets(other["local_profile_id"])
        assert repo.get_setting("connectivity_sync") == "Up to date"
    for status in (401, 403, 503):
        faults["/api/v1/device-account"] = status
        with pytest.raises(httpx.HTTPStatusError):
            service.run_cycle(config, refresh=True)
        with Repository(config.database_path) as repo:
            assert repo.get_setting("connectivity_sync") == ("Authentication required" if status < 500 else "Failed")
    faults.clear()
    service.run_cycle(config, refresh=True)  # Lock releases after every failure; cached identity recovers.
    with Repository(config.database_path) as repo:
        assert repo.get_setting("connectivity_sync") == "Up to date"


def test_history_failure_partial_worker_recovers_and_authorization_is_exact(client, setup_sync):
    config, store, _, mappings, _, faults = setup_sync
    mapping = mappings[0]
    url = "/api/v1/profile-content/" + mapping["link_id"] + "/history"
    assert client.get(url, params={"local_profile_id": "wrong"},
        headers={"Authorization": "Bearer " + TOKEN}).status_code == 403
    issue_test_credential(client.app, token="device_other.secret", device_uuid=uuid4())
    assert client.get(url, params={"local_profile_id": mapping["local_profile_id"]},
        headers={"Authorization": "Bearer device_other.secret"}).status_code == 403
    faults["/history"] = 503
    result = service.run_cycle(config, refresh=True)
    assert result.stage_failures
    with Repository(config.database_path) as repo:
        assert repo.get_setting("connectivity_sync") == "Partially synced"
        assert json.loads(repo.get_setting("last_full_sync"))["stages"]["content"] == "OK"
    faults.clear()
    faults["/api/v1/device-account"] = 503
    console = DeviceConsole(config.database_path, config=config, credentials=store)
    console.start("sync")
    deadline = time.monotonic() + 10
    while not console.future.done() and time.monotonic() < deadline:
        time.sleep(.01)
    assert console.poll() and not console.busy  # Original nonexistent import left Future pending.
    faults.clear()
    console.start("sync")
    while not console.future.done() and time.monotonic() < deadline:
        time.sleep(.01)
    assert console.poll() and not console.busy
    with Repository(config.database_path) as repo:
        assert repo.get_setting("connectivity_sync") == "Up to date"
