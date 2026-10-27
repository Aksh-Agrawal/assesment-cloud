"""Opt-in live smoke test. Creates scoped disposable data; never resets a database.

Run from the repository root: python -m backend.tools.smoke_supabase
Loads the ignored .env.local, bootstraps a random operator password securely in
that same file if needed, and runs real HTTP requests against local Uvicorn.
"""

import getpass
import hashlib
import hmac
import json
import os
import secrets
import socket
import sys
import threading
import time
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import UUID, uuid4

import httpx
import uvicorn
from alembic import command
from alembic.config import Config
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError

from backend.app.config import Settings
from backend.app.db.models import (
    AdminSession,
    AdminUser,
    Assignment,
    Attempt,
    AttemptResponse,
    Chapter,
    ContentVersion,
    Device,
    DeviceCredential,
    PairingSession,
    QuestionPack,
    QuestionSet,
    Subject,
)
from backend.app.main import create_app
from backend.app.services.pairing import hash_secret
from backend.tests.conftest import payload as attempt_fixture
from backend.tools import create_admin


def load_environment(path):
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ[key.strip()] = value.strip().strip('"').strip("'")


def check(condition, label):
    if not condition:
        raise AssertionError(label)
    print(f"PASS: {label}", flush=True)


def main():
    path = Path(".env.local")
    load_environment(path)
    settings = replace(Settings.from_environment(), environment="development")
    if "zauazasjyylluogrxkjw" not in settings.database_url:
        raise SystemExit("Refusing live smoke against an unrecognized project")
    config = Config("backend/alembic.ini")
    config.attributes["database_url"] = settings.database_url
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.check(config)
    app = create_app(settings)
    factory = app.state.session_factory
    email = os.environ.get("ADMIN_BOOTSTRAP_EMAIL", "operator@assessment-cloud.local")
    password = os.environ.get("ADMIN_BOOTSTRAP_PASSWORD")
    with factory() as session:
        exists = session.scalar(select(AdminUser.id).where(AdminUser.email == email))
    if not exists:
        password = secrets.token_urlsafe(36)
        # Use the intended initialization tool without exposing a password in argv.
        with (
            patch.object(sys, "argv", ["create_admin", email]),
            patch.object(getpass, "getpass", return_value=password),
        ):
            create_admin.main()
        with path.open("a") as output:
            output.write(f"\nADMIN_BOOTSTRAP_EMAIL={email}\nADMIN_BOOTSTRAP_PASSWORD={password}\n")
    if not password:
        raise SystemExit("Existing bootstrap account needs its password in ignored local config")
    run = uuid4().hex
    set_id = "smoke-" + run
    device_uuids = [uuid4(), uuid4()]
    teacher_email = f"smoke-{run}@example.invalid"
    storage_keys = set()
    original_subjects = set()
    original_chapters = set()
    with factory() as session:
        original_subjects = set(session.scalars(select(Subject.id)))
        original_chapters = set(session.scalars(select(Chapter.id)))
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    if os.environ.get("SMOKE_WEB_URL"):
        sock.close()
        sock = socket.socket()
        sock.bind(("127.0.0.1", 8000))
        port = 8000
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    admin_session_hash = None
    try:
        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        check(server.started, "local FastAPI/Uvicorn started")
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            headers={"Origin": settings.web_origin},
            timeout=45,
        ) as client:
            root = "/api/v1/admin"
            if os.environ.get("SMOKE_WEB_URL"):
                original_request = client.request

                def through_web(method, url, **kwargs):
                    if str(url).startswith(root):
                        url = os.environ["SMOKE_WEB_URL"] + "/api/admin" + str(url)[len(root):]
                    return original_request(method, url, **kwargs)

                client.request = through_web
                print("Admin flow uses the running Next.js server proxy", flush=True)
            check(client.get("/health").status_code == 200, "health")
            check(client.get("/ready").status_code == 200, "database readiness and migration head")
            check(client.get(root + "/devices").status_code == 401, "admin route requires login")
            check(
                client.post(
                    root + "/auth/login", json={"email": email, "password": "wrong"}
                ).status_code
                == 401,
                "wrong admin password rejected",
            )
            check(
                client.post(
                    root + "/auth/login", json={"email": email, "password": password}
                ).status_code
                == 200,
                "bootstrap admin login",
            )
            admin_session_hash = hmac.new(
                app.state.auth_secret, client.cookies["assessment_session"].encode(), hashlib.sha256
            ).hexdigest()
            check(client.get(root + "/auth/me").json()["role"] == "admin", "protected admin route")
            teacher_password = secrets.token_urlsafe(32)
            check(
                client.post(
                    root + "/users",
                    json={"email": teacher_email, "password": teacher_password, "role": "teacher"},
                ).status_code
                == 201,
                "teacher creation through admin API",
            )
            with httpx.Client(
                base_url=str(client.base_url), headers={"Origin": settings.web_origin}, timeout=45
            ) as teacher:
                check(
                    teacher.post(
                        root + "/auth/login",
                        json={"email": teacher_email, "password": teacher_password},
                    ).status_code
                    == 200,
                    "teacher login",
                )
                check(
                    teacher.post(root + "/pairing/approve", json={"code": "123456"}).status_code
                    == 403,
                    "teacher role cannot approve pairing",
                )

            def pair(identity):
                response = client.post(
                    "/api/v1/pairing/request",
                    json={"device_id": str(identity), "device_name": "smoke-" + run},
                )
                check(response.status_code == 201, "pairing session created")
                pairing = response.json()
                with factory() as session:
                    persisted = session.get(PairingSession, UUID(pairing["session_id"]))
                    check(
                        persisted.claim_secret_hash == hash_secret(pairing["claim_secret"])
                        and persisted.code_hash == hash_secret(pairing["pairing_code"]),
                        "pairing secrets persisted only as hashes",
                    )
                check(
                    client.post(
                        root + "/pairing/approve", json={"code": pairing["pairing_code"]}
                    ).status_code
                    == 200,
                    "pairing approved",
                )
                response = client.post(
                    f"/api/v1/pairing/{pairing['session_id']}/claim",
                    headers={"X-Pairing-Claim": pairing["claim_secret"]},
                )
                check(response.status_code == 200, "device credential issued")
                token = response.json()["credential"]
                identifier, secret = token.removeprefix("device_").split(".", 1)
                with factory() as session:
                    credential = session.scalar(
                        select(DeviceCredential).where(DeviceCredential.credential_id == identifier)
                    )
                    check(
                        credential.secret_hash == hash_secret(secret)
                        and credential.secret_hash != secret,
                        "device secret hashed",
                    )
                    device_id = credential.device_id
                return {"Authorization": f"Bearer {token}"}, device_id

            headers, device_id = pair(device_uuids[0])
            other_headers, _ = pair(device_uuids[1])
            heartbeat = {
                "software_version": "smoke-1.0",
                "installed_pack_count": 2,
                "pending_attempt_count": 3,
                "free_storage_bytes": 10**12,
                "diagnostic_summary": "OK",
            }
            check(
                client.post(
                    "/api/v1/devices/heartbeat", json=heartbeat, headers=headers
                ).status_code
                == 200,
                "heartbeat accepted",
            )
            check(
                client.post(
                    "/api/v1/devices/heartbeat",
                    json={**heartbeat, "password": "forbidden"},
                    headers=headers,
                ).status_code
                == 422,
                "sensitive heartbeat fields rejected",
            )
            with factory() as session:
                device = session.get(Device, device_id)
                check(
                    all(getattr(device, key) == value for key, value in heartbeat.items())
                    and device.last_seen_at is not None
                    and device.last_heartbeat_at is not None,
                    "safe heartbeat fields persisted",
                )

            key = f"smoke-{run}.bin"
            storage_keys.add(key)
            data = secrets.token_bytes(256)
            app.state.storage.put(key, data)
            check(
                hashlib.sha256(app.state.storage.get(key)).digest()
                == hashlib.sha256(data).digest(),
                "private storage upload/download exact-byte hash",
            )
            app.state.storage.delete(key)
            # Previously downloaded URLs can remain in the CDN after deletion.
            # Verify absence against the authenticated object listing instead.
            listing = httpx.post(
                f"{settings.supabase_url}/storage/v1/object/list/{settings.supabase_storage_bucket}",
                headers=app.state.storage.headers,
                json={"prefix": "", "search": key, "limit": 100},
                timeout=30,
            )
            listing.raise_for_status()
            check(
                not any(item["name"] == key for item in listing.json()),
                "temporary storage object deleted",
            )
            storage_keys.remove(key)

            sample = json.loads(Path("content/sample_biology.json").read_bytes())
            sample["set"]["id"] = set_id
            # Subjects follow the device contract's Biology/Chemistry enumeration.
            # A unique chapter scopes cleanup without changing that contract.
            sample["set"]["chapter"] = "smoke-" + run

            def publish(version):
                sample["set"]["version"] = version
                data = json.dumps(sample).encode()
                check(
                    client.post(root + "/content/validate", content=data).status_code == 200,
                    "sample pack validates",
                )
                response = client.post(root + "/content/upload", content=data)
                check(response.status_code == 201, "draft metadata stored in PostgreSQL")
                row = response.json()
                catalogue = client.get("/api/v1/content/catalog", headers=headers).json()["packs"]
                check(
                    not any(p["set_id"] == set_id and p["version"] == version for p in catalogue),
                    "draft excluded from catalogue",
                )
                check(
                    client.post(f"{root}/content/versions/{row['id']}/validate").status_code == 200,
                    "stored pack validated",
                )
                storage_keys.add("pack-" + hashlib.sha256(data).hexdigest() + ".json")
                response = client.post(f"{root}/content/versions/{row['id']}/publish")
                check(
                    response.status_code == 200,
                    "content published to private Storage and PostgreSQL",
                )
                row = response.json()
                check(
                    row["sha256"] == hashlib.sha256(data).hexdigest(),
                    "published SHA-256 matches exact bytes",
                )
                check(
                    client.post(root + "/content/upload", content=data).status_code == 409,
                    "same content version cannot be replaced",
                )
                return row, data

            row, pack_data = publish(1)
            download = f"/api/v1/content/packs/{set_id}/1"
            check(
                client.get(download, headers=headers).status_code == 404,
                "unassigned content hidden",
            )
            check(
                client.post(
                    root + "/assignments",
                    json={"pack_id": row["pack_id"], "device_ids": [device_id]},
                ).status_code
                == 201,
                "device assignment",
            )
            catalogue = client.get("/api/v1/content/catalog", headers=headers).json()["packs"]
            entry = next(p for p in catalogue if p["set_id"] == set_id)
            check(
                entry["sha256"] == row["sha256"]
                and entry["version"] == 1
                and entry["size_bytes"] == len(pack_data),
                "device catalogue contract metadata",
            )
            check(
                client.get(download, headers=headers).content == pack_data,
                "authenticated assigned device private download",
            )
            check(client.get(download).status_code == 401, "unauthenticated download rejected")
            check(
                client.get(download, headers=other_headers).status_code == 404,
                "other device download rejected",
            )
            for endpoint in (
                f"/storage/v1/object/public/assessment-packs/pack-{row['sha256']}.json",
                f"/storage/v1/object/assessment-packs/pack-{row['sha256']}.json",
            ):
                response = httpx.get(settings.supabase_url + endpoint, timeout=30)
                check(
                    response.status_code in (400, 401, 403, 404),
                    "unauthenticated direct Storage download rejected",
                )

            attempt = attempt_fixture.__wrapped__()
            attempt_uuid = uuid4()
            attempt["attempt_id"] = str(attempt_uuid)
            attempt["device_id"] = str(device_uuids[0])
            attempt["question_set"].update(set_id=set_id, set_version=1)
            for index, response in enumerate(attempt["responses"]):
                response["question_id"] = sample["questions"][index]["id"]
            upload_headers = {
                **headers,
                "Idempotency-Key": str(attempt_uuid),
                "X-Attempt-Payload-Version": "1",
            }
            uploads = [
                client.put(f"/api/v1/attempts/{attempt_uuid}", json=attempt, headers=upload_headers)
                for _ in range(10)
            ]
            check(
                all(response.status_code == 201 for response in uploads)
                and uploads[0].json()["code"] == "accepted"
                and all(response.json()["code"] == "already_uploaded" for response in uploads[1:]),
                "attempt ingestion plus nine duplicate retries (ten submissions)",
            )
            with factory() as session:
                count = session.scalar(
                    select(func.count())
                    .select_from(Attempt)
                    .where(Attempt.device_attempt_id == attempt_uuid)
                )
                stored = session.scalar(
                    select(Attempt).where(Attempt.device_attempt_id == attempt_uuid)
                )
                responses = session.scalar(
                    select(func.count())
                    .select_from(AttemptResponse)
                    .where(AttemptResponse.attempt_id == stored.id)
                )
                check(
                    count == 1 and responses == len(attempt["responses"]),
                    "PostgreSQL query proves exactly one attempt and expected responses",
                )
            Path("backend/runtime/live-smoke-evidence.json").write_text(
                json.dumps(
                    {
                        "attempt_uuid": str(attempt_uuid),
                        "set_id": set_id,
                        "attempt_count": count,
                        "response_count": responses,
                        "submissions": 10,
                    }
                )
            )
            detail = client.get(f"{root}/results/{attempt_uuid}").json()
            check(
                detail["score"] == 3
                and detail["accuracy"] == 0.5
                and detail["correct"] == 1
                and detail["wrong"] == 0
                and detail["skipped"] == 1
                and detail["duration_ms"] == 120000
                and detail["confidence"] == {"sure": 1},
                "results score/accuracy/counts/duration/confidence",
            )
            check(
                any(
                    r["attempt_id"] == str(attempt_uuid)
                    for r in client.get(root + "/results").json()
                ),
                "attempt appears in Results API",
            )
            if os.environ.get("SMOKE_BROWSER_PAUSE") == "1":
                Path("backend/runtime/browser-smoke.json").write_text(json.dumps({
                    "set_id": set_id, "attempt_uuid": str(attempt_uuid),
                }))
                marker = Path("backend/runtime/continue-browser")
                print("Browser evidence ready; awaiting local marker", flush=True)
                for _ in range(1200):
                    if marker.exists():
                        marker.unlink()
                        break
                    time.sleep(1)
                else:
                    raise AssertionError("Browser smoke timed out")
            newer, _ = publish(2)
            with factory() as session:
                stored = session.scalar(
                    select(Attempt).where(Attempt.device_attempt_id == attempt_uuid)
                )
                check(
                    stored.question_set_version == 1,
                    "new publication preserves original attempt version",
                )
            for statement, parameters in (
                (
                    "UPDATE public.question_packs SET sha256 = :value WHERE id=:id",
                    {"value": "0" * 64, "id": row["pack_id"]},
                ),
                (
                    "UPDATE public.content_versions SET data = :value WHERE id=:id",
                    {"value": b"{}", "id": row["id"]},
                ),
                (
                    "UPDATE public.attempts SET question_set_version=2 WHERE device_attempt_id=:id",
                    {"id": attempt_uuid},
                ),
            ):
                with app.state.engine.connect() as connection:
                    transaction = connection.begin()
                    try:
                        connection.execute(text(statement), parameters)
                    except IntegrityError:
                        check(True, "database rejects immutable artifact/version mutation")
                    else:
                        raise AssertionError("Database permitted immutable mutation")
                    finally:
                        transaction.rollback()
            check(
                client.post(f"{root}/content/versions/{row['id']}/archive").status_code == 200,
                "archive published version",
            )
            check(
                client.get(download, headers=headers).status_code == 404, "archived download hidden"
            )
            check(
                not any(
                    p["set_id"] == set_id
                    for p in client.get("/api/v1/content/catalog", headers=headers).json()["packs"]
                ),
                "archived and unassigned new version excluded",
            )
            check(
                client.post(f"{root}/devices/{device_id}/revoke").status_code == 200,
                "device credential revoked",
            )
            check(
                client.get(download, headers=headers).status_code == 401,
                "revoked credential download rejected",
            )
            check(
                client.post(
                    "/api/v1/devices/heartbeat", json=heartbeat, headers=headers
                ).status_code
                == 401,
                "revoked heartbeat rejected",
            )
            new_headers, _ = pair(device_uuids[0])
            check(
                client.post(
                    "/api/v1/devices/heartbeat", json=heartbeat, headers=new_headers
                ).status_code
                == 200,
                "re-paired credential authenticates",
            )
            check(
                client.get("/api/v1/content/catalog", headers=headers).status_code == 401,
                "old credential remains revoked after re-pair",
            )
            # Pause only when explicitly requested, allowing independent connector verification.
            if os.environ.get("SMOKE_EVIDENCE_PAUSE") == "1":
                marker = Path("backend/runtime/continue-smoke")
                print(
                    "Evidence ready for connector verification; waiting for local marker.",
                    flush=True,
                )
                for _ in range(300):
                    if marker.exists():
                        marker.unlink()
                        break
                    time.sleep(1)
            client.post(root + "/auth/logout")
            print("LIVE SUPABASE APPLICATION SMOKE: PASS", flush=True)
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        # Reconnect after Uvicorn lifespan disposes its pool; exact IDs only.
        with factory() as session:
            if admin_session_hash:
                session.execute(
                    delete(AdminSession).where(AdminSession.token_hash == admin_session_hash)
                )
            storage_keys.update(
                "pack-" + value + ".json" for value in
                session.scalars(select(QuestionPack.sha256).where(QuestionPack.set_id == set_id))
            )
            subject_ids = list(
                session.scalars(select(Chapter.subject_id).where(Chapter.name == "smoke-" + run))
            )
            device_ids = select(Device.id).where(Device.device_id.in_(device_uuids))
            attempt_ids = select(Attempt.id).where(Attempt.question_set_id == set_id)
            pack_ids = select(QuestionPack.id).where(QuestionPack.set_id == set_id)
            session.execute(
                delete(AttemptResponse).where(AttemptResponse.attempt_id.in_(attempt_ids))
            )
            session.execute(delete(Attempt).where(Attempt.question_set_id == set_id))
            session.execute(delete(Assignment).where(Assignment.pack_id.in_(pack_ids)))
            session.execute(delete(ContentVersion).where(ContentVersion.set_id == set_id))
            session.execute(delete(QuestionPack).where(QuestionPack.set_id == set_id))
            session.execute(delete(QuestionSet).where(QuestionSet.set_id == set_id))
            session.execute(
                delete(Chapter).where(
                    Chapter.name == "smoke-" + run, Chapter.id.not_in(original_chapters)
                )
            )
            session.execute(
                delete(Subject).where(
                    Subject.id.in_(subject_ids),
                    Subject.id.not_in(original_subjects),
                    ~select(Chapter.id).where(Chapter.subject_id == Subject.id).exists(),
                )
            )
            session.execute(
                delete(DeviceCredential).where(DeviceCredential.device_id.in_(device_ids))
            )
            session.execute(delete(PairingSession).where(PairingSession.device_id.in_(device_ids)))
            session.execute(delete(Device).where(Device.device_id.in_(device_uuids)))
            teacher_ids = select(AdminUser.id).where(AdminUser.email == teacher_email)
            session.execute(delete(AdminSession).where(AdminSession.user_id.in_(teacher_ids)))
            session.execute(delete(AdminUser).where(AdminUser.email == teacher_email))
            session.commit()
        for key in storage_keys:
            app.state.storage.delete(key)
        app.state.engine.dispose()
        print(
            "Disposable smoke records and objects cleaned up; bootstrap admin retained.", flush=True
        )


if __name__ == "__main__":
    main()
