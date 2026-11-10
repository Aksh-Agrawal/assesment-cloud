"""Collection membership and revision-bound latest intent through real cloud routes."""
import importlib
import json
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import func, select

from backend.app.db.models import LibrarySelection, ProfileContentDelivery, SavedLibraryItem
from backend.tests.test_library import link, publish, select_pack
from backend.tests.test_student_identity import BASE, ORIGIN, create, register


@pytest.fixture
def content(client, auth_headers):
    publish(client)
    register(client)
    profile = create(client)
    mapping = link(client, profile)
    selection = select_pack(client, profile)
    base = BASE + "/profiles/" + profile["id"] + "/library"
    target = base + "/" + selection["id"]
    selected = client.post(target + "/deliveries", headers=ORIGIN, json={"link_id": mapping["link_id"]}).json()
    return profile, mapping, selected, base, target


def ack_install(client, auth_headers, mapping, delivery, revision=None):
    return client.post("/api/v1/profile-content/" + mapping["link_id"] + "/status", headers=auth_headers,
        json={"local_profile_id": "p1", "set_id": "biology-cell-practice-01", "version": 1,
              "status": "installed", "revision": revision or delivery["revision"], "operation_id": delivery["id"]})


@pytest.mark.parametrize("complete_removal", [False, True])
def test_latest_add_supersedes_removal_and_stale_acks(client, auth_headers, content, complete_removal):
    _, mapping, selection, base, target = content
    first = selection["deliveries"][0]
    assert ack_install(client, auth_headers, mapping, first).status_code == 200
    removal = client.delete(target, headers=ORIGIN).json()["deliveries"][0]
    assert client.delete(target, headers=ORIGIN).json()["deliveries"][0]["revision"] == removal["revision"]
    endpoint = "/api/v1/profile-content/" + mapping["link_id"]
    removal_url = endpoint + "/operations/" + removal["id"] + "/status"
    removal_body = {"local_profile_id": "p1", "revision": removal["revision"], "status": "removed"}
    if complete_removal:
        assert client.post(removal_url, headers=auth_headers, json=removal_body).status_code == 200
    added = client.post(base, headers=ORIGIN, json={"set_id": "biology-cell-practice-01"})
    assert added.status_code == 201, added.text
    current = added.json()["deliveries"][0]
    assert current["operation"] == "install" and current["status"] == "queued"
    assert current["revision"] == removal["revision"] + 1
    assert client.post(base, headers=ORIGIN, json={"set_id": "biology-cell-practice-01"}).json()["deliveries"][0]["revision"] == current["revision"]
    assert client.post(removal_url, headers=auth_headers, json=removal_body).status_code == 409
    assert ack_install(client, auth_headers, mapping, first).status_code == 409
    # Revision-less old firmware cannot acknowledge a newer generation accidentally.
    assert client.post(endpoint + "/status", headers=auth_headers, json={
        "local_profile_id": "p1", "set_id": "biology-cell-practice-01", "version": 1, "status": "installed"}).status_code == 409
    manifest = client.get(endpoint + "/operations", params={"local_profile_id": "p1"}, headers=auth_headers).json()
    assert not manifest["removals"] and manifest["installations"][0]["revision"] == current["revision"]
    for _ in range(2):
        assert ack_install(client, auth_headers, mapping, current).status_code == 200
    assert client.get(base).json()[0]["deliveries"][0]["status"] == "installed"
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count(ProfileContentDelivery.id))) == 1
        assert session.scalar(select(func.count(LibrarySelection.id))) == 1


def test_collection_unsave_is_independent_official_and_private_content_survive(client, content):
    profile, _, _, base, _ = content
    path = BASE + "/collection/biology-cell-practice-01"
    assert client.put(path, headers=ORIGIN).json()["saved"]
    assert client.put(path, headers=ORIGIN).json()["saved"]
    assert len(client.get(BASE + "/library?saved=true").json()["items"]) == 1
    assert client.delete(path, headers=ORIGIN).json()["saved"] is False
    assert client.delete(path, headers=ORIGIN).json()["saved"] is False
    assert client.get(BASE + "/library?saved=true").json()["items"] == []
    assert client.get(BASE + "/library").json()["items"]
    assert client.get(base).json()[0]["status"] == "active"
    assert client.put(path, headers=ORIGIN).status_code == 200
    private_pack = json.loads(Path("content/sample_biology.json").read_bytes())
    private_pack["set"]["title"] = "IAT Biology private practice"
    uploaded = client.post(BASE + "/uploads", headers=ORIGIN, json=private_pack)
    assert uploaded.status_code == 201
    private_id = uploaded.json()["set_id"]
    assert client.get(BASE + "/library?category=iat").json()["items"] == []
    general = client.get(BASE + "/library?category=general").json()["items"]
    assert private_id in {pack["set_id"] for pack in general}
    private_path = BASE + "/collection/" + private_id
    assert client.put(private_path, headers=ORIGIN).status_code == 200
    assert client.delete(private_path, headers=ORIGIN).status_code == 200
    assert client.get(BASE + "/uploads/" + private_id).status_code == 200
    # A second account never sees saved membership or private uploads.
    client.cookies.clear()
    register(client, "collection-other@example.test")
    assert client.get(BASE + "/library?saved=true").json()["items"] == []
    assert client.get(BASE + "/profiles/" + profile["id"] + "/library").status_code == 404
    assert client.put(private_path, headers=ORIGIN).status_code == 404
    assert client.get(BASE + "/uploads/" + private_id).status_code == 404


def test_repair_existing_contradictory_rows_is_repeat_safe(client, content):
    _, _, selection, _, _ = content
    migration = importlib.import_module("backend.alembic.versions.20261031_01_collection_readd")
    with client.app.state.session_factory() as session:
        row = session.get(ProfileContentDelivery, UUID(selection["deliveries"][0]["id"]))
        row.operation, row.status = "remove", "removed"
        session.commit()
        original = row.revision
        migration.repair_existing(session.connection())
        session.expire_all()
        assert row.operation == "install" and row.status == "queued" and row.revision == original + 1
        migration.repair_existing(session.connection())
        session.expire_all()
        assert row.revision == original + 1
        session.commit()


def test_collection_migration_preserves_old_memberships(client, content):
    from alembic import command
    from alembic.config import Config

    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = client.app.state.settings.database_url
    # Test-owned SQLite metadata schema starts at the previous revision.
    with client.app.state.engine.begin() as connection:
        SavedLibraryItem.__table__.drop(connection)
    command.stamp(config, "94bde2efcab6")
    command.upgrade(config, "20261031_01")
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(SavedLibraryItem)) == 1
