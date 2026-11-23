"""Real authenticated cloud routes plus the device reconciliation and SQLite cache."""
# ruff: noqa: E402
import json
import os
import sys
import time
from base64 import b64decode
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest

if not os.environ.get("DEVICE_REPO_PATH"):
    pytest.skip("Set DEVICE_REPO_PATH for device integration", allow_module_level=True)
sys.path.append(os.environ["DEVICE_REPO_PATH"])

import httpx
from app.api.client import DeviceApi
from app.assessment import AssessmentApplication
from app.auth.account_device import sync_account, unlink_relationship
from app.auth.credentials import CredentialStore, DeviceCredential
from app.config import AppConfig
from app.core.models import Confidence, Profile
from app.data.intelligence import load_intelligence
from app.data.repo import Repository, SyncStatus
from app.sync import service
from app.sync.payloads import build_upload_payload
from app.sync.scheduler import AutoSyncScheduler
from app.sync.worker import SyncWorker
from app.ui.controller import UIController
from app.ui.device import DeviceConsole
from sqlalchemy import select

from backend.app.db.models import AccountDeviceLink, Device
from backend.tests.conftest import DEVICE_UUID, TOKEN, issue_test_credential
from backend.tests.test_library import publish, select_pack
from backend.tests.test_practice import confirm, start
from backend.tests.test_student_identity import BASE, ORIGIN, PASSWORD, create, register
from shared.hashing import sha256_bytes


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
        credential_path=tmp_path / "credential.json", content_download_directory=tmp_path,
        media_directory=tmp_path / "figures")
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


def deliver(client, profile, mapping, set_id="biology-cell-practice-01"):
    selection = select_pack(client, profile, set_id=set_id)
    path = BASE + "/profiles/" + profile["id"] + "/library/" + selection["id"]
    assert client.post(path + "/deliveries", headers=ORIGIN,
        json={"link_id": mapping["link_id"]}).status_code == 201
    return path


def test_phase6_offline_restart_lost_ack_exact_replay_and_revoked_download(client, setup_sync):
    config, _, profiles, mappings, _, faults = setup_sync
    profile = profiles[0]
    mapping = next(item for item in mappings if item["id"] == profile["id"])
    local = mapping["local_profile_id"]
    deliver(client, profile, mapping)
    service.run_cycle(config, refresh=True)
    base = f"/api/v1/profile-content/{mapping['link_id']}"
    params = {"local_profile_id": local, "pack_schema": 2}
    headers = {"Authorization": "Bearer " + TOKEN}
    [pack] = client.get(base + "/catalog", params=params, headers=headers).json()["packs"]
    download = base + f"/packs/{pack['set_id']}/{pack['version']}"
    data = client.get(download, params=params, headers=headers).content
    assert sha256_bytes(data) == pack["sha256"] and len(data) == pack["size_bytes"]
    # Assessment completion uses installed SQLite content with no network cycle.
    with Repository(config.database_path) as repo:
        assessment = AssessmentApplication(repo)
        assessment.start_test(local, pack["set_id"], pack["version"])
        assessment.select_answer(assessment.current_question().correct_key)
        assessment.set_confidence(Confidence.SURE)
        assessment.request_submit()
        assessment.submit()
        identity = assessment.engine.attempt.id
        original = build_upload_payload(repo, identity)
        assert repo.get_attempt_sync_state(identity).status is SyncStatus.PENDING
    with Repository(config.database_path) as repo:
        assert repo.quick_check().ok
        assert build_upload_payload(repo, identity) == original

    def lose_committed_ack(request):
        result = client.put(str(request.url), content=request.content, headers=dict(request.headers))
        assert result.status_code == 201, result.text
        return httpx.ReadTimeout("Synthetic acknowledgement loss after cloud commit")

    faults["/api/v1/attempts/"] = lose_committed_ack
    now = datetime.now(UTC)
    with Repository(config.database_path) as repo, service.DeviceApi(config).attempts() as sync:
        first = SyncWorker(repo, sync, clock=lambda: now + timedelta(days=1)).run_sync_once()
        assert first.transient_failures == 1
        assert repo.get_attempt_sync_state(identity).status is SyncStatus.FAILED
        assert build_upload_payload(repo, identity) == original
        faults.clear()
        retried = SyncWorker(repo, sync, clock=lambda: now + timedelta(days=2)).run_sync_once()
        assert retried.synced == 1
        assert repo.get_attempt_sync_state(identity).status is SyncStatus.SYNCED
        replay = sync.upload_attempt(original, identity)
        # Both durable duplicate acknowledgements are supported by installed clients.
        assert replay.status_code in (200, 201)
    history_path = BASE + f"/profiles/{profile['id']}/history"
    [history] = client.get(history_path).json()["items"]
    assert history["attempt_id"] == identity
    analytics_path = BASE + f"/profiles/{profile['id']}/analytics/knowledge"
    evidence = client.get(analytics_path).json()["overall"]
    assert evidence["graded"] == 1 and evidence["quadrants"]["confident_correct"] == 1
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        assert [row["attempt_id"] for row in repo.completed_results(local)] == [identity]
    assert client.delete(BASE + f"/profiles/{profile['id']}/links/{mapping['link_id']}", headers=ORIGIN).status_code == 200
    assert client.get(download, params=params, headers=headers).status_code == 403
    assert client.get(history_path).json()["items"][0]["attempt_id"] == identity
    assert client.get(analytics_path).json()["overall"] == evidence


def test_unlink_retries_restart_and_switch_accounts_without_moving_attempts(client, setup_sync):
    config, store, profiles, mappings, requests, faults = setup_sync
    first, second = mappings[:2]
    local = first["local_profile_id"]
    deliver(client, next(profile for profile in profiles if profile["id"] == first["id"]), first)
    service.run_cycle(config, refresh=True)

    with Repository(config.database_path) as repo:
        assessment = AssessmentApplication(repo)
        completed = assessment.start_test(local, "biology-cell-practice-01", 1)
        assessment.select_answer("A")
        assessment.continue_unrated()
        assessment.request_submit()
        assessment.submit()
        partial = AssessmentApplication(repo).start_test(local, "biology-cell-practice-01", 1)
        responses = repo.get_attempt_responses(completed.id)
        pending = repo.get_attempt_sync_state(completed.id)
        assert pending.status is SyncStatus.PENDING
        repo.set_setting("last_active_profile_id", local)
        transport = service.DeviceApi(config).transport

        faults["/profile-links/unlink"] = 403
        with pytest.raises(RuntimeError, match="Server unavailable"):
            unlink_relationship(config, store, repo, scope="profile", profile_id=local, transport=transport)
        assert repo.get_profile(local).link_state == "linked"
        assert repo.get_setting("unlink_message").startswith("Could not confirm")
        faults["/profile-links/unlink"] = httpx.ConnectError("offline")
        assert unlink_relationship(config, store, repo, scope="profile", profile_id=local,
                                   transport=transport) == "pending"
        assert repo.get_profile(local).link_state == "linked"

    faults.clear()
    requests.clear()
    service.run_cycle(config, refresh=True)
    assert not any(completed.id in path for _, path, _ in requests)
    with Repository(config.database_path) as repo:
        assert repo.get_setting("pending_unlink") is None
        assert repo.get_setting("last_active_profile_id") is None
        assert repo.get_attempt(partial.id).status.value == "in_progress"
        assert repo.get_attempt_responses(completed.id) == responses
        assert repo.get_attempt_sync_state(completed.id) == pending
        assert {p.id for p in UIController(repo, startup=True).profiles} == {
            p["local_profile_id"] for p in mappings[1:]
        }
        faults["/device-account/disconnect"] = 503
        with pytest.raises(httpx.HTTPStatusError):
            unlink_relationship(config, store, repo, scope="account", transport=transport)
        assert repo.get_student_account_context()["cloud_account_id"] == first["account_id"]
        assert store.load_safe()

    headers = {"Authorization": "Bearer " + TOKEN}

    def lose_disconnect_response(request):
        response = client.post(str(request.url), headers=headers)
        assert response.json() == {"status": "disconnected"}
        return httpx.ReadTimeout("response lost after commit")

    faults["/device-account/disconnect"] = lose_disconnect_response
    with Repository(config.database_path) as repo:
        assert unlink_relationship(config, store, repo, scope="account", transport=transport) == "pending"
        assert store.load_safe()
        assert repo.get_student_account_context()
    faults.clear()
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        assert repo.get_student_account_context() is None
        assert repo.get_setting("account_profiles") is None
        assert repo.get_setting("pending_unlink") is None
        assert UIController(repo, startup=True).profiles == ()
        assert repo.get_attempt_sync_state(completed.id) == pending
        assert not store.load_safe()

    client.cookies.clear()
    other = register(client, "account-b@example.test")
    other_profile = create(client, "Account B learner")
    intent = client.post("/api/v1/pairing/request", json={"device_id": str(DEVICE_UUID)}).json()
    assert client.post(BASE + "/devices/connect", headers=ORIGIN,
                       json={"code": intent["pairing_code"]}).status_code == 200
    claim = client.post(f"/api/v1/pairing/{intent['session_id']}/claim",
                        headers={"X-Pairing-Claim": intent["claim_secret"]}).json()
    store.save(DeviceCredential(str(DEVICE_UUID), claim["credential"]))
    assert client.post("/api/v1/device-account/disconnect", headers=headers,
                       params={"account_id": first["account_id"]}).json() == {"status": "disconnected"}
    wrong_account = client.post("/api/v1/device-account/disconnect",
        headers={"Authorization": "Bearer " + claim["credential"]}, params={"account_id": first["account_id"]})
    assert wrong_account.status_code == 403
    assert client.post("/api/v1/profile-links/unlink", json={"local_profile_id": second["local_profile_id"],
        "link_id": second["link_id"]}, headers={"Authorization": "Bearer " + claim["credential"]}).status_code == 403
    with Repository(config.database_path) as repo:
        for _ in range(2):
            sync_account(config, store, repo, transport=transport)
        [visible] = UIController(repo, startup=True).profiles
        assert visible.cloud_profile_id == other_profile["id"]
        assert visible.cloud_account_id == other["id"]
        assert len(repo.list_profiles()) == 4
        assert repo.get_attempt(completed.id).profile_id == local
        assert repo.get_attempt_sync_state(completed.id) == pending
        assert not repo.get_sync_eligible_attempts(now=datetime.now(UTC), limit=10, max_attempts=3)
        assert repo.quick_check().ok


def test_device_figure_and_delayed_recovery(client, setup_sync):
    config, _, profiles, mappings, _, faults = setup_sync
    profile = profiles[0]
    mapping = next(m for m in mappings if m["id"] == profile["id"])
    local = mapping["local_profile_id"]
    now = datetime.now(UTC)
    png = b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jE9sAAAAASUVORK5CYII="
    )
    digest = sha256_bytes(png)
    path = config.media_directory / "media" / f"{digest}.png"
    pack = json.loads(Path("content/sample_biology.json").read_bytes())
    question = pack["questions"][0]
    pack["set"]["id"] = "pi-figure-recovery"
    pack["questions"] = [dict(question, media_ref=f"media/{digest}.png")]
    publish(client, pack=pack)
    delivery = deliver(client, profile, mapping, pack["set"]["id"])
    faults["/figures/"] = httpx.ConnectError("offline during figure transfer")
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        assert not repo.get_question_set(pack["set"]["id"], 1)
    assert not path.exists()
    faults.clear()
    client.app.state.storage.put(f"figure-{digest}.png", png)
    service.run_cycle(config, refresh=True)
    assert path.read_bytes() == png
    assert client.get(delivery.rsplit("/", 1)[0]).json()[0]["deliveries"][0]["status"] == "installed"

    def answer(set_id, choice, confidence, started):
        with Repository(config.database_path) as repo:
            app = AssessmentApplication(repo, wall_clock=lambda: started)
            app.start_test(local, set_id, 1)
            app.select_answer(choice)
            app.set_confidence(confidence)
            app.request_submit()
            app.submit()
            return app.engine.attempt.id

    mistake = answer(pack["set"]["id"], "B", Confidence.SURE, now)
    service.run_cycle(config, refresh=True)
    analytics = BASE + f"/profiles/{profile['id']}/analytics"
    [waiting] = client.get(analytics).json()["recovery"]
    assert waiting["status"] == "waiting"
    assert waiting["mistake_attempt_id"] == mistake
    send = f"{analytics}/recovery/{waiting['id']}/send-to-pi"
    assert client.post(send, headers=ORIGIN).status_code == 409

    pack["set"]["id"] = "pi-fresh-recovery"
    pack["questions"] = [dict(question, id="new-cell-theory", question_text="How are new cells formed?")]
    publish(client, pack=pack)
    # Phase 5 deliberately limits fresh recovery candidates to selected Practice content.
    select_pack(client, profile, set_id=pack["set"]["id"])
    later = now + timedelta(days=7, seconds=1)
    client.app.state.clock = lambda: later
    assert client.post(BASE + "/auth/login", headers=ORIGIN, json={
        "email": "a@example.com", "password": PASSWORD,
    }).status_code == 200
    [ready] = client.get(analytics).json()["recovery"]
    assert ready["can_send_to_pi"]
    assert client.post(send, headers=ORIGIN).status_code == 409
    queued = client.post(send, headers=ORIGIN, params={"stage": ready["stage"]})
    assert queued.status_code == 201, queued.text
    service.run_cycle(config, refresh=True)
    retest = answer(queued.json()["set_id"], "A", Confidence.NOT_SURE, later)
    service.run_cycle(config, refresh=True)
    [recovered] = client.get(analytics).json()["recovery"]
    assert recovered["status"] == "recovered"
    assert recovered["verified_attempt_id"] == retest
    assert [(item["confidence"], item["is_correct"]) for item in recovered["confidence_history"]] == [
        ("sure", False), ("not_sure", True),
    ]


    pack["set"]["id"] = "pi-retention-fresh-fixture"
    pack["questions"] = [dict(question, id="new-cell-theory-retention",
                              question_text="What must already exist before a new cell is formed?")]
    publish(client, pack=pack)
    select_pack(client, profile, set_id=pack["set"]["id"])
    day_three = later + timedelta(days=3)
    client.app.state.clock = lambda: day_three
    assert client.post(BASE + "/auth/login", headers=ORIGIN, json={
        "email": "a@example.com", "password": PASSWORD,
    }).status_code == 200
    [review] = client.get(analytics).json()["retention"]
    assert review["day"] == 3 and review["status"] == "due"
    queued = client.post(send, headers=ORIGIN, params={"stage": review["stage"]})
    assert queued.status_code == 201, queued.text
    set_id = queued.json()["set_id"]
    service.run_cycle(config, refresh=True)
    on_pi = load_intelligence(config.database_path, local, 5)
    assert on_pi["retention"][0]["can_open_pack"]
    retention_attempt = answer(set_id, "A", Confidence.SURE, day_three)
    pending = load_intelligence(config.database_path, local, 5)
    assert pending["pending"] and pending["retention"][0]["pending_completion"]

    for _ in range(2):
        service.run_cycle(config, refresh=True)
    [state] = client.get(analytics).json()["retention"]
    assert state["day"] == 7
    assert [item["attempt_id"] for item in state["history"]] == [retention_attempt]
    on_pi = load_intelligence(config.database_path, local, 5)
    assert on_pi["retention"][0]["day"] == 7
    assert len(on_pi["retention"][0]["history"]) == 1 and not on_pi["pending"]
    cloud = client.get(analytics + "/knowledge", params={"window": 5}).json()
    assert on_pi["knowledge"]["overall"]["quadrants"] == cloud["overall"]["quadrants"]

    path = f"/api/v1/profile-content/{mapping['link_id']}/analytics/checks"
    auth = {"Authorization": "Bearer " + TOKEN}
    assert client.get(path, headers=auth, params={"local_profile_id": local}).status_code == 200
    foreign = next(row for row in mappings if row["id"] != mapping["id"])
    assert client.get(path, headers=auth, params={"local_profile_id": foreign["local_profile_id"]}).status_code == 403


def test_numerical_pack_offline_and_upload(client, setup_sync):
    config, _, profiles, mappings, _, _ = setup_sync
    profile = profiles[0]
    mapping = next(m for m in mappings if m["id"] == profile["id"])
    local = mapping["local_profile_id"]
    pack = json.loads(Path("content/sample_biology.json").read_bytes())
    pack["schema_version"] = 2
    pack["set"].update(id="pi-jee-numeric", subject="JEE Main Mathematics")
    pack["questions"] = [dict(pack["questions"][0], question_text="Give the value of x.",
                              options=[], correct_key="-2.50")]
    publish(client, pack=pack)
    deliver(client, profile, mapping, pack["set"]["id"])
    old = client.get(f"/api/v1/profile-content/{mapping['link_id']}/catalog",
                     params={"local_profile_id": local}, headers={"Authorization": "Bearer " + TOKEN})
    assert old.status_code == 200 and old.json()["packs"] == []
    service.run_cycle(config, refresh=True)
    with Repository(config.database_path) as repo:
        app = AssessmentApplication(repo)
        app.start_test(local, "pi-jee-numeric", 1)
        with pytest.raises(ValueError, match="Enter a valid answer"):
            app.select_answer("A")
        app.select_answer("-2.500")
        app.set_confidence(Confidence.SURE)
        app.request_submit()
        app.submit()
        attempt_id = app.engine.attempt.id
        assert repo.get_attempt(attempt_id).score == 4
    result = service.run_cycle(config, refresh=True)
    assert not (result.permanent_failures or result.stage_failures)
    review = client.get(BASE + "/history/" + attempt_id).json()
    assert review["result"]["score"] == 4
    [answer] = review["review"]
    assert (answer["selected_key"], answer["correct_key"], answer["is_correct"]) == ("-2.500", "-2.50", True)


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
        [web_history] = repo.completed_results(local)
        assert web_history["attempt_id"] == draft["attempt_id"]
        assert web_history["review_available"] is True
        assert web_history["review"]
        assert web_history["review"][0]["question_text"]
        assert web_history["review"][0]["correct_key"]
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
        # Reopening SQLite keeps detail and stable UUID reconciliation intact.
    with Repository(config.database_path) as repo:
        [web_history] = [item for item in repo.completed_results(local)
                         if item["source"] == "web"]
        assert web_history["attempt_id"] == draft["attempt_id"]
        assert web_history["review"][0]["correct_key"]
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
