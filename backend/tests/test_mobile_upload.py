"""Comprehensive tests for QR mobile quick add sessions, upload, review, and publication."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import Settings
from backend.app.db.models import (
    AccountDeviceLink,
    ContentVersion,
    Device,
    DeviceCredential,
    LibrarySelection,
    MobileUploadSession,
    ProfileContentDelivery,
    ProfileDeviceLink,
    QuestionPack,
    QuestionSet,
    SavedLibraryItem,
    StudentAccount,
    StudyProfile,
)
from backend.app.main import create_app
from backend.app.services.pairing import hash_secret

DEVICE_UUID = UUID("22222222-2222-4222-8222-222222222222")
DEVICE_TOKEN = "device_testdev.secretkey123"


def _create_test_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 50), text)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture
def test_setup(tmp_path: Path):
    from backend.app.api.routes.mobile_upload import _RATE_LIMITS
    _RATE_LIMITS.clear()

    db_path = tmp_path / "test_mobile.db"
    database_url = f"sqlite:///{db_path.as_posix()}"
    app = create_app(
        Settings(
            database_url=database_url,
            content_storage_path=tmp_path / "content",
            web_origin="http://localhost:3000",
        )
    )
    from backend.app.db.models import Base
    Base.metadata.create_all(app.state.engine)

    now = datetime.now(UTC)
    with app.state.session_factory() as session:
        # Create student account
        account = StudentAccount(
            id=uuid4(),
            email="student@example.com",
            display_name="Aksh Test",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(account)

        # Create Profile A
        profile_a = StudyProfile(
            id=uuid4(),
            account_id=account.id,
            name="NEET Target 2026",
            exam_context="NEET",
            status="active",
            created_at=now,
            updated_at=now,
        )
        # Create Profile B (to verify profile isolation)
        profile_b = StudyProfile(
            id=uuid4(),
            account_id=account.id,
            name="Board Exams",
            exam_context="CBSE 12",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add_all([profile_a, profile_b])

        # Create Device & Credential
        device = Device(
            device_id=DEVICE_UUID,
            display_name="Assessment Device",
            status="active",
            created_at=now,
            paired_at=now,
        )
        session.add(device)
        session.flush()

        session.add(
            DeviceCredential(
                device_id=device.id,
                credential_id="testdev",
                secret_hash=hash_secret("secretkey123"),
                status="active",
                created_at=now,
            )
        )

        # Link Device to Account
        session.add(
            AccountDeviceLink(
                id=uuid4(),
                account_id=account.id,
                device_id=device.id,
                status="active",
                created_at=now,
            )
        )

        # Link Profile A to Device
        link_a = ProfileDeviceLink(
            id=uuid4(),
            student_account_id=account.id,
            study_profile_id=profile_a.id,
            device_id=device.id,
            local_profile_id="cloud-" + str(profile_a.id),
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(link_a)
        session.commit()

        context = {
            "account_id": account.id,
            "profile_a_id": profile_a.id,
            "profile_b_id": profile_b.id,
            "device_id": device.id,
            "link_a_id": link_a.id,
            "local_profile_id": "cloud-" + str(profile_a.id),
        }

    with TestClient(app) as client:
        yield client, context, app

    app.state.engine.dispose()


def test_session_lifecycle_and_security(test_setup):
    client, ctx, _ = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    # 1. Create session from Pi
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert "session_id" in data
    assert "token" in data
    assert "upload_url" in data
    assert "short_code" in data
    assert data["status"] == "WAITING_FOR_PHONE"
    assert "quick-add/" in data["upload_url"]

    session_id = data["session_id"]
    token = data["token"]
    short_code = data["short_code"]

    # 2. Pi polls status -> WAITING_FOR_PHONE
    poll_resp = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=headers)
    assert poll_resp.status_code == 200
    assert poll_resp.json()["status"] == "WAITING_FOR_PHONE"

    # 3. Phone opens QR link -> transitions to PHONE_CONNECTED
    mobile_resp = client.get(f"/api/v1/mobile-upload/{token}")
    assert mobile_resp.status_code == 200
    mobile_data = mobile_resp.json()
    assert mobile_data["status"] == "PHONE_CONNECTED"
    assert mobile_data["student_name"] == "Aksh Test"
    assert mobile_data["profile_name"] == "NEET Target 2026"
    assert "exam_context" in mobile_data

    # 4. Pi polls status again -> PHONE_CONNECTED
    poll_resp2 = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=headers)
    assert poll_resp2.json()["status"] == "PHONE_CONNECTED"

    # 5. Resolve short code fallback
    resolve_resp = client.post("/api/v1/mobile-upload/resolve-code", json={"code": short_code})
    assert resolve_resp.status_code == 200
    assert resolve_resp.json()["session_id"] == session_id


def test_qr_short_code_exchange_is_rate_limited_per_peer(test_setup):
    from backend.app.api.routes.mobile_upload import _RATE_LIMITS

    _RATE_LIMITS.clear()
    client, ctx, _ = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    created = client.post("/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]}, headers=headers)
    assert created.status_code == 201
    code = created.json()["short_code"]
    for _ in range(30):
        response = client.post("/api/v1/mobile-upload/resolve-code", json={"code": code})
        assert response.status_code == 200
    blocked = client.post("/api/v1/mobile-upload/resolve-code", json={"code": code})
    assert blocked.status_code == 429


def test_qr_capability_stops_after_profile_link_revocation(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    created = client.post("/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]}, headers=headers)
    assert created.status_code == 201
    token, session_id = created.json()["token"], created.json()["session_id"]
    with app.state.session_factory() as session:
        link_row = session.get(ProfileDeviceLink, ctx["link_a_id"])
        link_row.status = "revoked"
        link_row.revoked_at = datetime.now(UTC)
        session.commit()
    opened = client.get("/api/v1/mobile-upload/" + token)
    assert opened.status_code == 410
    assert opened.json()["detail"]["code"] == "SESSION_AUTHORIZATION_REVOKED"
    status = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=headers)
    assert status.status_code == 410


def test_invalid_and_expired_tokens(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    # Invalid token
    resp = client.get("/api/v1/mobile-upload/non-existent-token")
    assert resp.status_code == 404

    # Expired session
    create_resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    token = create_resp.json()["token"]
    sess_id = create_resp.json()["session_id"]

    # Manually expire the session in DB
    with app.state.session_factory() as session:
        row = session.get(MobileUploadSession, UUID(sess_id))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=10)
        session.commit()

    exp_resp = client.get(f"/api/v1/mobile-upload/{token}")
    assert exp_resp.status_code == 410
    assert "expired" in exp_resp.json()["detail"]["message"].lower()


def test_supersede_prior_sessions(test_setup):
    client, ctx, _ = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    # First session
    r1 = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    s1_id = r1.json()["session_id"]

    # Second session supersedes first
    r2 = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    s2_id = r2.json()["session_id"]
    assert s1_id != s2_id

    # Check s1 is cancelled
    s1_status = client.get(f"/api/v1/mobile-upload-sessions/{s1_id}/status", headers=headers)
    assert s1_status.json()["status"] == "CANCELLED"


def test_unauthorized_device_and_profile_isolation(test_setup):
    client, ctx, app = test_setup

    # 1. Unauthenticated device
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
    )
    assert resp.status_code == 401

    # 2. Unknown local profile
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": "cloud-unknown-profile"},
        headers=headers,
    )
    assert resp.status_code == 404


def test_manual_questions_review_and_publish(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    # Create session
    sess = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    ).json()
    token = sess["token"]
    session_id = sess["session_id"]

    # Submit manual question
    manual_payload = {
        "title": "Quick Genetics Test",
        "subject": "Biology",
        "chapter": "Genetics",
        "questions": [
            {
                "question_text": "What is the phenotypic ratio of a monohybrid cross?",
                "options": [
                    {"key": "A", "text": "3:1"},
                    {"key": "B", "text": "1:2:1"},
                    {"key": "C", "text": "9:3:3:1"},
                    {"key": "D", "text": "2:1"},
                ],
                "correct_key": "A",
                "explanation": "Mendel's monohybrid F2 generation produces 3 dominant to 1 recessive phenotype.",
            }
        ],
    }
    m_resp = client.post(f"/api/v1/mobile-upload/{token}/manual", json=manual_payload)
    assert m_resp.status_code == 200
    assert m_resp.json()["status"] == "NEEDS_REVIEW"

    # Publish questions
    pub_payload = {
        "title": "Quick Genetics Test",
        "subject": "Biology",
        "chapter": "Genetics",
        "questions": manual_payload["questions"],
        "add_to_practice": True,
    }
    pub_resp = client.post(f"/api/v1/mobile-upload/{token}/publish", json=pub_payload)
    assert pub_resp.status_code == 200
    pub_data = pub_resp.json()
    assert pub_data["status"] == "SYNCING_TO_DEVICE"
    set_id = pub_data["set_id"]
    assert set_id.startswith("student-")
    assert pub_data["question_count"] == 1

    # Verify canonical tables in database
    with app.state.session_factory() as session:
        # 1. QuestionSet
        qset = session.get(QuestionSet, set_id)
        assert qset is not None
        assert qset.title == "Quick Genetics Test"
        assert qset.owner_account_id == ctx["account_id"]

        # 2. QuestionPack
        pack = session.scalar(select(QuestionPack).where(QuestionPack.set_id == set_id))
        assert pack is not None
        assert pack.question_count == 1
        assert pack.is_active is True

        # 3. ContentVersion
        version = session.scalar(select(ContentVersion).where(ContentVersion.set_id == set_id))
        assert version is not None
        assert version.state == "PUBLISHED"

        # 4. My Library (saved_library_items)
        saved = session.get(SavedLibraryItem, (ctx["account_id"], set_id))
        assert saved is not None
        assert saved.status == "saved"

        # 5. Practice for Profile A (library_selections)
        sel_a = session.scalar(
            select(LibrarySelection).where(
                LibrarySelection.study_profile_id == ctx["profile_a_id"],
                LibrarySelection.set_id == set_id,
            )
        )
        assert sel_a is not None
        assert sel_a.status == "active"

        # Verify Profile B does NOT receive it
        sel_b = session.scalar(
            select(LibrarySelection).where(
                LibrarySelection.study_profile_id == ctx["profile_b_id"],
                LibrarySelection.set_id == set_id,
            )
        )
        assert sel_b is None

        # 6. Device Delivery (profile_content_deliveries)
        delivery = session.scalar(
            select(ProfileContentDelivery).where(
                ProfileContentDelivery.selection_id == sel_a.id,
                ProfileContentDelivery.link_id == ctx["link_a_id"],
            )
        )
        assert delivery is not None
        assert delivery.status == "queued"
        assert delivery.operation == "install"

    # Pi polls status -> SYNCING_TO_DEVICE
    poll_sync = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=headers)
    assert poll_sync.json()["status"] == "SYNCING_TO_DEVICE"
    assert poll_sync.json()["result_set_id"] == set_id

    # Pi acknowledges delivery as installed
    with app.state.session_factory() as session:
        d = session.scalar(select(ProfileContentDelivery).where(ProfileContentDelivery.selection_id == sel_a.id))
        d.status = "installed"
        session.commit()

    # Pi polls again -> transitions to READY
    poll_ready = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=headers)
    assert poll_ready.json()["status"] == "READY"

    # Idempotent re-publish from phone returns same pack without error
    repub = client.post(f"/api/v1/mobile-upload/{token}/publish", json=pub_payload)
    assert repub.status_code == 200
    assert repub.json()["set_id"] == set_id
    assert repub.json()["already_published"] is True


def test_pdf_upload_flow(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    sess = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    ).json()
    token = sess["token"]

    pdf_content = """
Cell Biology Test

1. Which organelle synthesizes proteins?
(A) Ribosome
(B) Mitochondria
(C) Vacuole
(D) Lysosome
Answer: A
Explanation: Ribosomes are the sites of protein translation.
    """
    pdf_bytes = _create_test_pdf(pdf_content)

    upload_resp = client.post(
        f"/api/v1/mobile-upload/{token}/upload",
        files={"file": ("cell_biology.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 200
    data = upload_resp.json()
    assert data["status"] == "NEEDS_REVIEW"
    assert len(data["candidate_questions"]) == 1
    assert data["candidate_questions"][0]["correct_key"] == "A"
    assert data["candidate_questions"][0]["needs_answer"] is False

    # Publish
    pub_payload = {
        "title": "Cell Biology Test",
        "subject": "Biology",
        "chapter": "Cell Structure",
        "questions": data["candidate_questions"],
        "add_to_practice": True,
    }
    pub_resp = client.post(f"/api/v1/mobile-upload/{token}/publish", json=pub_payload)
    assert pub_resp.status_code == 200
    assert pub_resp.json()["status"] == "SYNCING_TO_DEVICE"


def test_pdf_upload_scanned_error(test_setup):
    client, ctx, _ = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    sess = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    ).json()
    token = sess["token"]

    # Blank page / image PDF
    doc = pymupdf.open()
    doc.new_page()
    scanned_bytes = doc.tobytes()
    doc.close()

    resp = client.post(
        f"/api/v1/mobile-upload/{token}/upload",
        files={"file": ("scanned.pdf", scanned_bytes, "application/pdf")},
    )
    assert resp.status_code == 422
    assert "scanned PDF" in resp.json()["detail"]["message"]
    assert "OCR processing is not currently available" in resp.json()["detail"]["message"]


def test_historical_revoked_link_and_stale_local_id_chooses_active(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    now = datetime.now(UTC)

    with app.state.session_factory() as session:
        # Add a revoked historical link pointing to profile_a with a stale local id
        stale_id = "550e8400-e29b-41d4-a716-446655440000"
        revoked_link = ProfileDeviceLink(
            id=uuid4(),
            student_account_id=ctx["account_id"],
            study_profile_id=ctx["profile_a_id"],
            device_id=ctx["device_id"],
            local_profile_id=stale_id,
            status="revoked",
            created_at=now - timedelta(days=2),
            updated_at=now - timedelta(days=1),
            revoked_at=now - timedelta(days=1),
        )
        session.add(revoked_link)
        session.commit()

    # When Pi requests with stale_id, it reconciles to the canonical active link for profile_a
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": "550e8400-e29b-41d4-a716-446655440000"},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["profile_name"] == "NEET Target 2026"
    assert data["upload_url"].startswith("http://localhost:3000/quick-add/")


def test_archived_profile_cannot_create_session(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    with app.state.session_factory() as session:
        # Archive profile_a
        prof_a = session.get(StudyProfile, ctx["profile_a_id"])
        prof_a.status = "archived"
        session.commit()

    # Attempt to create session for profile_a
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "PROFILE_NOT_ACTIVE"


def test_revoked_profile_link_returns_profile_not_linked(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    now = datetime.now(UTC)

    with app.state.session_factory() as session:
        # Revoke the link for profile_a
        link_a = session.get(ProfileDeviceLink, ctx["link_a_id"])
        link_a.status = "revoked"
        link_a.revoked_at = now
        session.commit()

    # Attempt to create session for profile_a
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 404
    assert resp.json()["detail"]["code"] == "PROFILE_NOT_LINKED"


def test_active_account_missing_table_returns_storage_unavailable(test_setup):
    from unittest.mock import patch

    from sqlalchemy.exc import OperationalError
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    with patch("backend.app.api.routes.mobile_upload.update", side_effect=OperationalError("relation does not exist", {}, None)):
        resp = client.post(
            "/api/v1/mobile-upload-sessions",
            json={"local_profile_id": ctx["local_profile_id"]},
            headers=headers,
        )
        assert resp.status_code == 503
        assert resp.json()["detail"]["code"] == "QR_SESSION_STORAGE_UNAVAILABLE"



def test_url_generation_development_default(test_setup):
    client, ctx, app = test_setup
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["upload_url"].startswith("http://localhost:3000/quick-add/")
    token = data["token"]
    assert data["upload_url"] == f"http://localhost:3000/quick-add/{token}"


def test_url_generation_production_like(test_setup):
    from dataclasses import replace
    client, ctx, app = test_setup
    app.state.settings = replace(
        app.state.settings,
        public_frontend_url="https://startup-cloud-1.onrender.com",
    )
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    token = data["token"]
    assert data["upload_url"] == f"https://startup-cloud-1.onrender.com/quick-add/{token}"
    assert "//quick-add" not in data["upload_url"]


def test_url_generation_trailing_slash_normalization(test_setup):
    from dataclasses import replace
    client, ctx, app = test_setup
    app.state.settings = replace(
        app.state.settings,
        public_frontend_url="https://startup-cloud-1.onrender.com/",
    )
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    token = data["token"]
    assert data["upload_url"] == f"https://startup-cloud-1.onrender.com/quick-add/{token}"
    assert not data["upload_url"].startswith("https://startup-cloud-1.onrender.com//")


def test_production_environment_rejects_localhost():
    from backend.app.config import Settings
    with pytest.raises(ValueError, match="must use https://"):
        Settings(
            database_url="sqlite://",
            environment="production",
            public_frontend_url="http://localhost:3000",
        )


def test_validate_frontend_url_rules():
    from backend.app.config import validate_frontend_url

    # Dev default
    assert validate_frontend_url("", environment="development") == "http://localhost:3000"
    assert validate_frontend_url("http://localhost:3000/", environment="development") == "http://localhost:3000"

    # Prod valid
    assert validate_frontend_url("https://startup-cloud-1.onrender.com/", environment="production") == "https://startup-cloud-1.onrender.com"
    assert validate_frontend_url("https://portal.domain.edu", environment="production") == "https://portal.domain.edu"

    # Prod rejects empty
    with pytest.raises(ValueError, match="required in production"):
        validate_frontend_url("", environment="production")

    # Prod rejects http/localhost/loopback
    with pytest.raises(ValueError, match="must use https://"):
        validate_frontend_url("http://localhost:3000", environment="production")

    with pytest.raises(ValueError, match="cannot be localhost or loopback"):
        validate_frontend_url("https://localhost:3000", environment="production")

    with pytest.raises(ValueError, match="cannot be localhost or loopback"):
        validate_frontend_url("https://127.0.0.1:8080", environment="production")

    # Malformed URL
    with pytest.raises(ValueError, match="Invalid PUBLIC_FRONTEND_URL"):
        validate_frontend_url("not_a_valid_url", environment="development")

def _create_test_session(client, ctx):
    headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        json={"local_profile_id": ctx["local_profile_id"]},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def test_download_sample_json(test_setup):
    from shared.validator import validate_pack_bytes

    client, ctx, app = test_setup
    resp = client.get("/api/v1/mobile-upload/sample-json")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/json"
    assert "sample_question_pack.json" in resp.headers.get("content-disposition", "")

    content_bytes = resp.content
    validated = validate_pack_bytes(content_bytes)
    assert validated.schema_version == 1
    assert len(validated.question_set.questions) == 3
    assert validated.question_set.subject == "Biology"


def test_upload_valid_json_pack(test_setup):
    client, ctx, app = test_setup
    sample_resp = client.get("/api/v1/mobile-upload/sample-json")
    assert sample_resp.status_code == 200

    session_info = _create_test_session(client, ctx)
    token = session_info["token"]

    resp = client.post(
        f"/api/v1/mobile-upload/{token}/upload",
        files={"file": ("biology_pack.json", sample_resp.content, "application/json")},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "NEEDS_REVIEW"
    assert data["format"] == "json_pack"
    assert data["is_valid_pack"] is True
    assert data["summary"]["question_count"] == 3
    assert data["summary"]["subject"] == "Biology"
    assert len(data["candidate_questions"]) == 3
    assert all(q["needs_answer"] is False for q in data["candidate_questions"])


def test_upload_invalid_json_syntax(test_setup):
    client, ctx, app = test_setup
    session_info = _create_test_session(client, ctx)
    token = session_info["token"]
    malformed_bytes = b"{\ninvalid_json: 123"

    resp = client.post(
        f"/api/v1/mobile-upload/{token}/upload",
        files={"file": ("broken.json", malformed_bytes, "application/json")},
    )
    assert resp.status_code == 422
    data = resp.json()
    detail = data.get("detail", data)
    assert detail["code"] == "JSON_INVALID"
    assert "couldn't read this JSON file" in detail["message"]


def test_upload_invalid_json_pack_schema(test_setup):
    import json
    client, ctx, app = test_setup
    session_info = _create_test_session(client, ctx)
    token = session_info["token"]

    bad_pack = {
        "schema_version": 1,
        "set": {
            "id": "bad-pack-01",
            "version": 1,
            "title": "Bad Pack",
            "subject": "Physics",
            "chapter": "Motion",
            "marking": {"correct": 4, "wrong": -1, "skip": 0},
        },
        "questions": [
            {
                "id": "q1",
                "position": 1,
                "question_text": "What is speed?",
                "options": [
                    {"key": "A", "text": "Scalar"},
                    {"key": "B", "text": "Vector"},
                    {"key": "C", "text": "Tensor"},
                    {"key": "D", "text": "None"},
                ],
                "correct_key": "Z",
            }
        ],
    }

    resp = client.post(
        f"/api/v1/mobile-upload/{token}/upload",
        files={"file": ("invalid_schema.json", json.dumps(bad_pack).encode("utf-8"), "application/json")},
    )
    assert resp.status_code == 422
    data = resp.json()
    detail = data.get("detail", data)
    assert detail["code"] == "PACK_SCHEMA_INVALID"
    assert "formatted_errors" in detail
    assert any("correct_key" in err for err in detail["formatted_errors"])


def test_publish_uploaded_json_pack(test_setup):
    client, ctx, app = test_setup
    sample_resp = client.get("/api/v1/mobile-upload/sample-json")
    session_info = _create_test_session(client, ctx)
    token = session_info["token"]
    session_id = session_info["session_id"]

    upload_resp = client.post(
        f"/api/v1/mobile-upload/{token}/upload",
        files={"file": ("biology_pack.json", sample_resp.content, "application/json")},
    )
    assert upload_resp.status_code == 200
    upload_data = upload_resp.json()

    publish_payload = {
        "title": upload_data["metadata_suggestion"]["title"],
        "subject": upload_data["metadata_suggestion"]["subject"],
        "chapter": upload_data["metadata_suggestion"]["chapter"],
        "questions": upload_data["candidate_questions"],
        "add_to_practice": True,
    }
    pub_resp = client.post(f"/api/v1/mobile-upload/{token}/publish", json=publish_payload)
    assert pub_resp.status_code == 200
    pub_data = pub_resp.json()
    assert pub_data["status"] == "SYNCING_TO_DEVICE"
    assert pub_data["question_count"] == 3

    with app.state.session_factory() as session:
        session_row = session.get(MobileUploadSession, UUID(session_id))
        assert session_row.status == "syncing_to_device"
        assert session_row.result_set_id is not None

        qset = session.get(QuestionSet, session_row.result_set_id)
        assert qset is not None
        assert qset.owner_account_id == ctx["account_id"]

        saved = session.get(SavedLibraryItem, (ctx["account_id"], session_row.result_set_id))
        assert saved is not None
        assert saved.status == "saved"

        selection = session.scalar(
            select(LibrarySelection).where(
                LibrarySelection.study_profile_id == ctx["profile_a_id"],
                LibrarySelection.set_id == session_row.result_set_id,
            )
        )
        assert selection is not None

        delivery = session.scalar(
            select(ProfileContentDelivery).where(
                ProfileContentDelivery.selection_id == selection.id,
                ProfileContentDelivery.link_id == ctx["link_a_id"],
            )
        )
        assert delivery is not None
        assert delivery.status == "queued"
        assert delivery.operation == "install"
