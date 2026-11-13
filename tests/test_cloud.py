import base64
import hashlib
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from backend.app.config import Settings
from backend.app.db.models import AdminUser, Attempt, Device
from backend.app.main import create_app
from backend.app.services.auth import password_hash
from backend.app.services.storage import LocalStorageBackend, SupabaseStorageBackend
from backend.tests.conftest import issue_test_credential, upload_headers


@pytest.fixture(params=["sqlite", "postgres"])
def client(request, tmp_path):
    url = f"sqlite:///{(tmp_path / 'cloud.db').as_posix()}"
    if request.param == "postgres":
        url = os.environ.get("TEST_DATABASE_URL")
        if not url:
            pytest.skip("TEST_DATABASE_URL not configured")
        parsed = make_url(url)
        if (
            not parsed.drivername.startswith("postgresql")
            or "test" not in (parsed.database or "").lower()
        ):
            pytest.fail("Disposable PostgreSQL database name must contain test")
        config = Config("backend/alembic.ini")
        config.attributes["database_url"] = url
        command.downgrade(config, "base")
        command.upgrade(config, "head")
    app = create_app(Settings(database_url=url, content_storage_path=tmp_path / "objects"))
    with TestClient(app) as connection:
        issue_test_credential(app)
        yield connection


ROOT = "/api/v1/admin"
PASSWORD = "classroom-test-password"


def account(client, role="admin"):
    client.headers["Origin"] = "http://localhost:3000"
    email = f"{role}@example.test"
    with client.app.state.session_factory() as session:
        if not session.scalar(select(AdminUser).where(AdminUser.email == email)):
            session.add(AdminUser(email=email, role=role, password_hash=password_hash(PASSWORD)))
            session.commit()
    response = client.post(ROOT + "/auth/login", json={"email": email, "password": PASSWORD})
    assert response.status_code == 200
    assert "HttpOnly" in response.headers["set-cookie"]
    return response


def draft(client):
    data = Path("content/sample_biology.json").read_bytes()
    response = client.post(ROOT + "/content/upload", content=data)
    assert response.status_code == 201, response.text
    return response.json(), data


def publish(client, row):
    assert client.post(f"{ROOT}/content/versions/{row['id']}/validate").status_code == 200
    response = client.post(f"{ROOT}/content/versions/{row['id']}/publish")
    assert response.status_code == 200, response.text
    return response.json()


def test_login_roles_csrf_and_logout(client, auth_headers):
    assert client.get(ROOT + "/devices").status_code == 401
    assert client.get(ROOT + "/devices", headers=auth_headers).status_code == 401
    assert (
        client.post(
            ROOT + "/auth/login", json={"email": "missing@test", "password": "bad"}
        ).status_code
        == 401
    )
    account(client, "teacher")
    assert client.get(ROOT + "/auth/me").json()["role"] == "teacher"
    assert client.post(ROOT + "/pairing/approve", json={"code": "123456"}).status_code == 403
    assert (
        client.post(ROOT + "/users", json={"email": "x@test", "password": PASSWORD}).status_code
        == 403
    )
    assert (
        client.post(
            ROOT + "/content/subjects",
            json={"name": "Math"},
            headers={"Origin": "https://evil.test"},
        ).status_code
        == 403
    )
    assert (
        client.post(ROOT + "/auth/logout", headers={"Origin": "http://localhost:3000"}).status_code
        == 200
    )
    assert client.get(ROOT + "/auth/me").status_code == 401


def test_loop_a_publish_assign_filter_private_download_and_archive(client, auth_headers):
    account(client)
    row, data = draft(client)
    assert client.post(f"{ROOT}/content/versions/{row['id']}/publish").status_code == 409
    row = publish(client, row)
    assert row["sha256"] == hashlib.sha256(data).hexdigest()
    assert client.get("/api/v1/content/catalog", headers=auth_headers).json()["packs"] == []
    pack_url = f"/api/v1/content/packs/{row['set_id']}/{row['version']}"
    assert client.get(pack_url, headers=auth_headers).status_code == 404
    assert (
        client.post(
            ROOT + "/assignments", json={"pack_id": row["pack_id"], "device_ids": [1]}
        ).status_code
        == 201
    )
    catalog = client.get("/api/v1/content/catalog", headers=auth_headers).json()["packs"]
    assert len(catalog) == 1
    issue_test_credential(client.app, token="device_second.other-secret", device_uuid=uuid4())
    other = {"Authorization": "Bearer device_second.other-secret"}
    assert client.get("/api/v1/content/catalog", headers=other).json()["packs"] == []
    assert client.get(pack_url, headers=other).status_code == 404
    assert set(catalog[0]) == {
        "set_id",
        "version",
        "title",
        "subject",
        "chapter",
        "question_count",
        "size_bytes",
        "sha256",
        "published_at",
    }
    assert client.get(pack_url).status_code == 401
    assert client.get(pack_url, headers=auth_headers).content == data
    assert (
        client.get("/api/v1/device/content/catalog", headers=auth_headers).json()["packs"]
        == catalog
    )
    assert client.post(ROOT + "/content/upload", content=data).status_code == 409
    assert client.post(f"{ROOT}/content/versions/{row['id']}/validate").status_code == 409
    assignment = client.get(ROOT + "/assignments").json()[0]
    assert client.delete(f"{ROOT}/assignments/{assignment['id']}").status_code == 200
    assert client.get(pack_url, headers=auth_headers).status_code == 404
    assert (
        client.post(
            ROOT + "/assignments", json={"pack_id": row["pack_id"], "all_devices": True}
        ).status_code
        == 201
    )
    assert client.get(pack_url, headers=auth_headers).status_code == 200
    assert client.post(f"{ROOT}/content/versions/{row['id']}/archive").status_code == 200
    assert client.get(pack_url, headers=auth_headers).status_code == 404


def test_loop_b_uuid_idempotency_and_results(client, auth_headers, payload):
    attempt = payload["attempt_id"]
    headers = upload_headers(auth_headers, attempt)
    for _ in range(3):
        response = client.put(f"/api/v1/attempts/{attempt}", json=payload, headers=headers)
        assert response.status_code in (200, 201)
        assert response.json()["attempt_id"] == attempt
    with client.app.state.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(Attempt)) == 1
    account(client)
    rows = client.get(ROOT + "/results").json()
    assert len(rows) == 1
    detail = client.get(f"{ROOT}/results/{attempt}").json()
    assert detail["score"] == 3 and detail["correct"] == 1 and detail["skipped"] == 1
    assert len(detail["responses"]) == 2
    assert client.get(ROOT + "/dashboard").json()["recent_attempts"] == 1


def test_pairing_heartbeat_revocation_and_derived_online(client):
    account(client)
    pairing = client.post(
        "/api/v1/pairing/request", json={"device_id": str(uuid4()), "device_name": "Classroom"}
    ).json()
    assert (
        client.post(ROOT + "/pairing/approve", json={"code": pairing["pairing_code"]}).status_code
        == 200
    )
    credential = client.post(
        f"/api/v1/pairing/{pairing['session_id']}/claim",
        headers={"X-Pairing-Claim": pairing["claim_secret"]},
    ).json()["credential"]
    headers = {"Authorization": f"Bearer {credential}"}
    body = {
        "software_version": "1.0.0",
        "installed_pack_count": 2,
        "pending_attempt_count": 3,
        "free_storage_bytes": 10**12,
        "diagnostic_summary": "OK",
    }
    assert client.post("/api/v1/devices/heartbeat", json=body).status_code == 401
    assert (
        client.post(
            "/api/v1/device/heartbeat",
            json={**body, "diagnostic_summary": "secret text"},
            headers=headers,
        ).status_code
        == 422
    )
    assert client.post("/api/v1/devices/heartbeat", json=body, headers=headers).json() == {
        "status": "accepted"
    }
    row = next(d for d in client.get(ROOT + "/devices").json() if d["display_name"] == "Classroom")
    assert row["online"] and row["free_storage_bytes"] == 10**12
    with client.app.state.session_factory() as session:
        session.get(Device, row["id"]).last_seen_at = datetime.now(UTC) - timedelta(hours=1)
        session.commit()
    assert not client.get(f"{ROOT}/devices/{row['id']}").json()["online"]
    assert client.post(f"{ROOT}/devices/{row['id']}/revoke").status_code == 200
    assert client.post("/api/v1/devices/heartbeat", json=body, headers=headers).status_code == 401


def test_invalid_pack_report_and_upload_limit(client):
    account(client)
    assert client.post(ROOT + "/content/validate", content=b"{}").status_code == 422
    assert (
        client.post(ROOT + "/content/upload", content=b"x" * (25 * 1024 * 1024 + 1)).status_code
        == 413
    )


def test_local_storage_and_mock_private_supabase(tmp_path):
    local = LocalStorageBackend(tmp_path)
    local.put("pack.json", b"exact bytes")
    assert local.get("pack.json") == b"exact bytes"
    for key in ("../escape", "/absolute", "a/b", "C:\\secret"):
        with pytest.raises(ValueError):
            local.put(key, b"bad")
    objects = {}

    def handler(request):
        assert request.headers["authorization"] == "Bearer mock-service-key"
        if request.method == "POST":
            objects[request.url.path] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            assert request.url.path == "/storage/v1/object/assessment-packs"
            for key in json.loads(request.content)["prefixes"]:
                objects.pop(f"{request.url.path}/{key}", None)
            return httpx.Response(200, json=[])
        return (
            httpx.Response(200, content=objects[request.url.path])
            if request.url.path in objects
            else httpx.Response(400, json={"code": "NoSuchKey", "statusCode": "404"})
        )

    remote = SupabaseStorageBackend(
        "https://storage.example.test",
        "mock-service-key",
        "assessment-packs",
        transport=httpx.MockTransport(handler),
    )
    local.delete("pack.json")
    local.delete("pack.json")
    with pytest.raises(FileNotFoundError):
        local.get("pack.json")
    for key in ("../escape", "/absolute", "a/b"):
        with pytest.raises(ValueError):
            local.delete(key)
        with pytest.raises(ValueError):
            remote.delete(key)
    remote.put("pack.json", b"exact bytes")
    assert remote.get("pack.json") == b"exact bytes"
    with pytest.raises(FileNotFoundError):
        remote.get("missing.json")
    remote.delete("pack.json")
    remote.delete("pack.json")
    with pytest.raises(FileNotFoundError):
        remote.get("pack.json")


def test_signed_software_release(client, auth_headers):
    account(client)
    key = Ed25519PrivateKey.generate()
    object.__setattr__(
        client.app.state.settings,
        "release_public_keys",
        json.dumps({"test-key": base64.b64encode(key.public_key().public_bytes_raw()).decode()}),
    )
    artifact = b"test update bytes"
    manifest = {
        "schema_version": 1,
        "signing_key_id": "test-key",
        "release": {
            "version": "1.2.0",
            "channel": "stable",
            "created_at": "2026-10-27T00:00:00Z",
            "min_supported_version": "0.1.0",
            "required_db_schema": 1,
            "notes": "Test release",
        },
        "artifact": {
            "filename": "assessment-1.2.0.tar.gz",
            "size_bytes": len(artifact),
            "sha256": hashlib.sha256(artifact).hexdigest(),
        },
        "compatibility": {"platform": "linux", "architecture": "aarch64"},
    }
    canonical = json.dumps(
        manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()
    envelope = {
        "manifest": manifest,
        "signature": base64.b64encode(key.sign(canonical)).decode(),
        "artifact_base64": base64.b64encode(artifact).decode(),
    }
    response = client.post(ROOT + "/releases", json=envelope)
    assert response.status_code == 201, response.text
    assert (
        client.get("/api/v1/device-updates/latest", headers=auth_headers).json()["manifest"]
        == manifest
    )
    assert (
        client.get("/api/v1/device-updates/1.2.0/artifact", headers=auth_headers).content
        == artifact
    )
    assert client.post(ROOT + "/releases", json=envelope).status_code == 409
    envelope["signature"] = base64.b64encode(b"invalid").decode()
    assert client.post(ROOT + "/releases", json=envelope).status_code == 422


def test_chunked_upload_is_bounded(client):
    account(client)
    object.__setattr__(client.app.state.settings, "max_upload_bytes", 16)

    def chunks():
        yield b"{" * 10
        yield b"x" * 10

    response = client.post(ROOT + "/content/upload", content=chunks())
    assert response.status_code == 413


def test_supabase_secret_key_uses_apikey_without_jwt_authorization():
    methods = []

    def handler(request):
        assert request.headers["apikey"] == "sb_secret_test-only"
        assert "authorization" not in request.headers
        methods.append(request.method)
        return httpx.Response(200, content=b"exact bytes")

    storage = SupabaseStorageBackend(
        "https://storage.example.test",
        "sb_secret_test-only",
        "assessment-packs",
        transport=httpx.MockTransport(handler),
    )
    storage.put("pack.json", b"exact bytes")
    assert storage.get("pack.json") == b"exact bytes"
    storage.delete("pack.json")
    assert methods == ["POST", "GET", "DELETE"]
