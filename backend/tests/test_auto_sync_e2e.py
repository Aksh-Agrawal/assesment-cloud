"""Real scheduler/service/device SQLite against authenticated cloud routes."""
# ruff: noqa: E402
import os
import sys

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

from backend.tests.conftest import TOKEN
from backend.tests.test_library import link, publish, select_pack
from backend.tests.test_student_identity import BASE, ORIGIN, create, register


def test_automatic_add_offline_removal_restart_manual_and_profile_history(client, tmp_path, monkeypatch):
    publish(client)
    register(client)
    profile_a, profile_b = create(client), create(client, "B")
    mapping_a, mapping_b = link(client, profile_a, "p1"), link(client, profile_b, "p2")
    selections = []
    for profile, mapping in ((profile_a, mapping_a), (profile_b, mapping_b)):
        selection = select_pack(client, profile)
        url = BASE + "/profiles/" + profile["id"] + "/library/" + selection["id"]
        assert client.post(url + "/deliveries", headers=ORIGIN,
                           json={"link_id": mapping["link_id"]}).status_code == 201
        selections.append(url)
    config = AppConfig(database_path=tmp_path / "pi.db", api_base_url="https://cloud.test",
                       credential_path=tmp_path / "credential.json", content_download_directory=tmp_path)
    store = CredentialStore(config.credential_path)
    store.save(DeviceCredential("device", TOKEN))
    offline = [False]
    requests = []
    lose_ack = [False]
    def bridge(request):
        requests.append(request.url.path)
        if offline[0]:
            raise httpx.ConnectError("offline", request=request)
        response = client.request(request.method, str(request.url), content=request.content,
                                  headers=dict(request.headers))
        if lose_ack[0] and "/operations/" in request.url.path and b'"removed"' in request.content:
            lose_ack[0] = False
            raise httpx.ConnectError("ack lost", request=request)
        return httpx.Response(response.status_code, content=response.content, headers=response.headers)
    monkeypatch.setattr(service, "DeviceApi", lambda config: DeviceApi(config, store=store,
                                                    transport=httpx.MockTransport(bridge)))
    with Repository(config.database_path) as repo:
        for local, mapping in (("p1", mapping_a), ("p2", mapping_b)):
            repo.create_profile(Profile(local, local))
            repo.apply_profile_link(local, mapping)
    now = [0.0]
    scheduler = AutoSyncScheduler(config, clock=lambda: now[0], jitter=lambda: 0)
    scheduler.tick()  # No manual sync; default cycle downloads both profiles within budget.
    with Repository(config.database_path) as repo:
        assert repo.visible_question_sets("p1") and repo.visible_question_sets("p2")
        assessment = AssessmentApplication(repo)
        assessment.start_test("p1", "biology-cell-practice-01", 1)
        assessment.request_submit()
        assessment.submit()
        completed = assessment.engine.attempt.id
        partial = assessment.start_test("p1", "biology-cell-practice-01", 1)
        repo.set_setting("automatic_sync", "0")
    # Exclude upload fixture from this sync test; partial/history remain durable locally.
    with Repository(config.database_path) as repo:
        repo._connection.execute("UPDATE attempts SET sync_status='synced' WHERE id=?", (completed,))
    assert client.get(selections[0].rsplit("/", 1)[0]).json()[0]["deliveries"][0]["status"] == "installed"
    assert client.delete(selections[0], headers=ORIGIN).status_code == 200
    now[0] = 30
    scheduler.tick()  # Auto disabled: no reconciliation.
    with Repository(config.database_path) as repo:
        assert repo.visible_question_sets("p1")
        repo.set_setting("automatic_sync", "1")
    offline[0] = True
    now[0] = 60
    scheduler.tick()
    assert client.get(selections[0].rsplit("/", 1)[0]).json()[0]["deliveries"][0]["status"] == "removal_requested"
    offline[0] = False
    lose_ack[0] = True
    now[0] = scheduler.next_due
    scheduler.tick()
    # Crash/restart and repeat are safe even if the server received an ACK whose response was lost.
    restarted = AutoSyncScheduler(config, clock=lambda: now[0], jitter=lambda: 0)
    restarted.tick()
    with Repository(config.database_path) as repo:
        assert repo.visible_question_sets("p1") == ()
        assert repo.visible_question_sets("p2")
        assert repo.get_attempt(partial.id).status.value == "abandoned"
        assert repo.get_attempt(completed).status.value == "completed"
        assert repo.get_question_set("biology-cell-practice-01", 1)
        assert repo.quick_check().ok
        repo.set_setting("automatic_sync", "0")
    assert client.get(selections[0].rsplit("/", 1)[0]).json() == []
    assert client.delete(selections[1], headers=ORIGIN).status_code == 200
    service.run_cycle(config, refresh=True)  # Same operation as Settings Sync Now, even disabled.
    assert client.get(selections[1].rsplit("/", 1)[0]).json() == []
    assert any(path.endswith("/operations") for path in requests)
