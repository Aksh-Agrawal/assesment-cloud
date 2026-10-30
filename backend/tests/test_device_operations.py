from uuid import uuid4

from backend.tests.conftest import issue_test_credential
from backend.tests.test_library import link, publish, select_pack
from backend.tests.test_student_identity import BASE, ORIGIN, create, register


def test_removal_is_durable_authenticated_revision_bound_and_idempotent(client, auth_headers):
    publish(client)
    register(client)
    profile = create(client)
    mapping = link(client, profile)
    selection = select_pack(client, profile)
    base = BASE + "/profiles/" + profile["id"] + "/library"
    target = base + "/" + selection["id"]
    endpoint = "/api/v1/profile-content/" + mapping["link_id"]
    assert client.post(target + "/deliveries", headers=ORIGIN,
                       json={"link_id": mapping["link_id"]}).status_code == 201
    assert client.delete(target, headers=ORIGIN).status_code == 200
    pending = client.get(base).json()[0]
    assert pending["status"] == "removed"
    assert pending["deliveries"][0]["status"] == "removal_requested"
    operation = client.get(endpoint + "/operations", params={"local_profile_id": "p1"},
                           headers=auth_headers).json()["removals"][0]
    assert client.delete(target, headers=ORIGIN).status_code == 200
    again = client.get(endpoint + "/operations", params={"local_profile_id": "p1"},
                       headers=auth_headers).json()["removals"][0]
    assert again == operation
    url = endpoint + "/operations/" + operation["id"] + "/status"
    body = {"local_profile_id": "p1", "revision": operation["revision"], "status": "removed"}
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json={**body, "revision": operation["revision"] + 1}, headers=auth_headers).status_code == 409
    issue_test_credential(client.app, token="device_other.secret", device_uuid=uuid4())
    assert client.post(url, json=body, headers={"Authorization": "Bearer device_other.secret"}).status_code == 403
    assert client.post(url, json={**body, "status": "failed", "error_code": "LOCAL_RECONCILIATION_FAILED"},
                       headers=auth_headers).status_code == 200
    assert client.post(target + "/retry-removal", headers=ORIGIN).status_code == 200
    for status in ("device_seen", "removing", "removed", "removed", "device_seen"):
        response = client.post(url, json={**body, "status": status}, headers=auth_headers)
        assert response.status_code == 200, response.text
    assert response.json()["status"] == "removed"
    assert client.get(base).json() == []
    assert client.get(base + "/operations", params={"ids": selection["id"]}).json()[0]["deliveries"][0]["status"] == "removed"
    cookie = client.cookies.get("assessment_student_session")
    client.cookies.clear()
    register(client, "other@example.test")
    assert client.get(base + "/operations", params={"ids": selection["id"]}).status_code == 404
    client.cookies.clear()
    client.cookies.set("assessment_student_session", cookie)
    assert select_pack(client, profile)["id"] == selection["id"]
    assert client.post(target + "/deliveries", headers=ORIGIN,
                       json={"link_id": mapping["link_id"]}).status_code == 201
    assert client.post(url, json=body, headers=auth_headers).status_code == 409


def test_no_device_removal_completes_without_waiting(client):
    publish(client)
    register(client)
    profile = create(client)
    selection = select_pack(client, profile)
    base = BASE + "/profiles/" + profile["id"] + "/library"
    assert client.delete(base + "/" + selection["id"], headers=ORIGIN).status_code == 200
    assert client.get(base).json() == []
