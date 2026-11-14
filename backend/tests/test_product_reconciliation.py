"""Account ownership survives profile lifecycle changes without reusing old links."""

from uuid import UUID, uuid4

from sqlalchemy import update

from backend.app.db.models import DeviceCredential, ProfileDeviceLink
from backend.tests.conftest import DEVICE_UUID, TOKEN
from backend.tests.test_student_identity import BASE, ORIGIN, create, register


def test_cloud_rename_archive_restore_reconciles_exact_device_profile(client):
    register(client)
    profile = create(client)
    path = BASE + "/profiles/" + profile["id"]
    intent = client.post("/api/v1/pairing/request", json={"device_id": str(uuid4())}).json()
    assert client.post(BASE + "/devices/connect", headers=ORIGIN,
                       json={"code": intent["pairing_code"]}).status_code == 200
    [device] = client.get(BASE + "/devices").json()
    assert device["connection_state"] == "pairing"
    claim = client.post("/api/v1/pairing/" + intent["session_id"] + "/claim",
                        headers={"X-Pairing-Claim": intent["claim_secret"]}).json()
    auth = {"Authorization": "Bearer " + claim["credential"]}
    original = client.get("/api/v1/device-account", headers=auth).json()["profiles"][0]
    assert client.patch(path, headers=ORIGIN, json={"name": "Renamed"}).status_code == 200
    assert client.get("/api/v1/device-account", headers=auth).json()["profiles"][0]["name"] == "Renamed"
    assert client.post(path + "/archive", headers=ORIGIN).status_code == 200
    hidden = client.get("/api/v1/device-account", headers=auth).json()
    assert hidden["profiles"] == [] and hidden["profile_count"] == 0
    with client.app.state.session_factory() as session:
        assert session.get(ProfileDeviceLink, UUID(original["link_id"])).status == "revoked"
    assert client.post(path + "/restore", headers=ORIGIN).status_code == 200
    restored = client.get("/api/v1/device-account", headers=auth).json()["profiles"][0]
    assert restored["id"] == original["id"]
    assert restored["local_profile_id"] == original["local_profile_id"]
    assert restored["link_id"] != original["link_id"]
    assert client.get(BASE + "/devices").json()[0]["connection_state"] == "connected"
    with client.app.state.session_factory() as session:
        device_id = session.get(ProfileDeviceLink, UUID(restored["link_id"])).device_id
        session.execute(update(DeviceCredential).where(DeviceCredential.device_id == device_id)
                        .values(status="revoked"))
        session.commit()
    assert client.get(BASE + "/devices").json()[0]["connection_state"] == "verification_required"
    assert client.get("/api/v1/device-account", headers=auth).status_code == 401
    client.cookies.clear()
    register(client, "foreign-restore@example.test")
    assert client.post(path + "/restore", headers=ORIGIN).status_code == 404


def test_account_refresh_reuses_legacy_mapping_and_explicit_relink_is_stable(client):
    from sqlalchemy import select

    from backend.tests.test_profile_links import claim, intent

    account = register(client)
    profile = create(client)
    legacy = claim(client, intent(client, profile)["code"], "previous-local").json()
    ticket = client.post("/api/v1/pairing/request", json={"device_id": str(DEVICE_UUID)}).json()
    assert client.post(BASE + "/devices/connect", headers=ORIGIN,
                       json={"code": ticket["pairing_code"]}).status_code == 200
    headers = {"Authorization": "Bearer " + TOKEN}
    path = "/api/v1/device-account"
    state = client.get(path, headers=headers).json()
    assert state["account_id"] == account["id"]
    [visible] = state["profiles"]
    assert visible["local_profile_id"] == "previous-local"
    assert visible["link_id"] == legacy["link_id"]
    assert claim(client, intent(client, profile)["code"], "another-local").status_code == 409

    profile_path = BASE + "/profiles/" + profile["id"]
    assert client.delete(profile_path + "/links/" + legacy["link_id"], headers=ORIGIN).status_code == 200
    for _ in range(2):
        state = client.get(path, headers=headers).json()
        assert state["profiles"] == [] and state["profile_count"] == 1
    assert claim(client, intent(client, profile)["code"], "another-local").status_code == 409
    relinked = claim(client, intent(client, profile)["code"], "previous-local").json()
    assert relinked["link_id"] != legacy["link_id"]
    assert client.post("/api/v1/profile-links/unlink", headers=headers,
        json={"local_profile_id": "previous-local", "link_id": legacy["link_id"]}).json()["status"] == "revoked"
    assert client.get(path, headers=headers).json()["profiles"][0]["link_id"] == relinked["link_id"]
    with client.app.state.session_factory() as session:
        assert len(list(session.scalars(select(ProfileDeviceLink)))) == 2
