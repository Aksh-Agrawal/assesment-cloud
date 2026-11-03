"""End-to-end integration test for QR-based Mobile Quick Add Questions.

Verifies the entire lifecycle across Raspberry Pi client and Cloud:
1. Pi on Profile A requests quick add session (POST /api/v1/mobile-upload-sessions).
2. Backend derives authorization, generates token hash and short code.
3. Phone connects via QR link (GET /api/v1/mobile-upload/{token}). Pi observes PHONE_CONNECTED.
4. Phone uploads educational PDF (POST /api/v1/mobile-upload/{token}/upload).
5. PyMuPDF extracts questions, options, and answer keys. Session moves to NEEDS_REVIEW.
6. Phone reviews, modifies metadata/answers, and publishes (POST /api/v1/mobile-upload/{token}/publish).
7. Cloud saves QuestionSet, ContentVersion, QuestionPack, SavedLibraryItem, and LibrarySelection.
8. Verifies pack is added to Profile A's practice and strictly absent from Profile B.
9. ProfileContentDelivery created in state 'queued'.
10. Device queries /api/v1/profile-content/{link_id}/catalog, fetches pack bytes, verifies SHA256.
11. Device acknowledges installation via /api/v1/profile-content/{link_id}/status -> 'installed'.
12. Pi status polling confirms READY.
"""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.config import Settings
from backend.app.db.models import (
    AccountDeviceLink,
    Base,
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

DEVICE_UUID = UUID("11111111-1111-4111-8111-111111111111")
DEVICE_TOKEN = "device_testdev.secretkey123"


def _generate_educational_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    content = """
    Biology Assessment Test - Cell Structure & Function

    1. Which organelle is considered the powerhouse of the eukaryotic cell?
    (A) Ribosome
    (B) Mitochondria
    (C) Endoplasmic reticulum
    (D) Golgi apparatus
    Answer: B
    Explanation: Mitochondria generate most of the chemical energy needed by the cell.

    2. What is the primary function of plant chloroplasts?
    (A) Cellular respiration
    (B) Photosynthesis
    (C) Protein synthesis
    (D) Lipid storage
    Answer: B
    Explanation: Chloroplasts conduct photosynthesis using chlorophyll.
    """
    page.insert_text((50, 60), content)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


@pytest.fixture
def e2e_env(tmp_path: Path):
    db_path = tmp_path / "e2e_quick_add.db"
    database_url = f"sqlite:///{db_path.as_posix()}"
    app = create_app(
        Settings(
            database_url=database_url,
            content_storage_path=tmp_path / "content_storage",
            web_origin="http://localhost:3000",
        )
    )
    Base.metadata.create_all(app.state.engine)

    now = datetime.now(UTC)
    with app.state.session_factory() as session:
        # 1. Student Account
        account = StudentAccount(
            id=uuid4(),
            email="student_aksh@school.edu",
            display_name="Aksh",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(account)

        # 2. Study Profile A (Target Profile)
        profile_a = StudyProfile(
            id=uuid4(),
            account_id=account.id,
            name="Aksh NEET",
            exam_context="NEET",
            status="active",
            created_at=now,
            updated_at=now,
        )
        # 3. Study Profile B (Other Profile - Isolation Check)
        profile_b = StudyProfile(
            id=uuid4(),
            account_id=account.id,
            name="Aksh JEE",
            exam_context="JEE",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add_all([profile_a, profile_b])

        # 4. Device and Credentials
        device = Device(
            device_id=DEVICE_UUID,
            display_name="Assessment Device",
            status="active",
            created_at=now,
            paired_at=now,
        )
        session.add(device)
        session.flush()

        cred = DeviceCredential(
            device_id=device.id,
            credential_id="testdev",
            secret_hash=hash_secret("secretkey123"),
            status="active",
            created_at=now,
        )
        account_link = AccountDeviceLink(
            id=uuid4(),
            account_id=account.id,
            device_id=device.id,
            status="active",
            created_at=now,
        )
        profile_link_a = ProfileDeviceLink(
            id=uuid4(),
            student_account_id=account.id,
            study_profile_id=profile_a.id,
            device_id=device.id,
            local_profile_id="cloud-" + str(profile_a.id),
            status="active",
            created_at=now,
            updated_at=now,
        )
        profile_link_b = ProfileDeviceLink(
            id=uuid4(),
            student_account_id=account.id,
            study_profile_id=profile_b.id,
            device_id=device.id,
            local_profile_id="cloud-" + str(profile_b.id),
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add_all([cred, account_link, profile_link_a, profile_link_b])
        session.commit()

        env_data = {
            "app": app,
            "student_id": account.id,
            "profile_a_id": profile_a.id,
            "profile_b_id": profile_b.id,
            "device_id": device.id,
            "profile_link_a_id": profile_link_a.id,
            "local_profile_a": "cloud-" + str(profile_a.id),
        }

    with TestClient(app) as client:
        env_data["client"] = client
        yield env_data


def test_full_qr_quick_add_end_to_end_lifecycle(e2e_env):
    client: TestClient = e2e_env["client"]
    app = e2e_env["app"]
    auth_headers = {"Authorization": f"Bearer {DEVICE_TOKEN}"}

    # =========================================================================
    # Step 1: Raspberry Pi initiates Quick Add Session for Profile A
    # =========================================================================
    resp = client.post(
        "/api/v1/mobile-upload-sessions",
        headers=auth_headers,
        json={"local_profile_id": e2e_env["local_profile_a"]},
    )
    assert resp.status_code == 201, resp.text
    session_data = resp.json()

    session_id = session_data["session_id"]
    token = session_data["token"]
    short_code = session_data["short_code"]
    assert session_data["status"] == "WAITING_FOR_PHONE"
    assert session_data["profile_name"] == "Aksh NEET"
    assert len(token) >= 32
    assert len(short_code) == 9
    assert "-" in short_code

    # Verify session in DB: Raw token must NEVER be stored, only token_hash
    with app.state.session_factory() as session:
        db_sess = session.get(MobileUploadSession, UUID(session_id))
        assert db_sess is not None
        assert db_sess.token_hash != token
        assert len(db_sess.token_hash) == 64
        assert db_sess.short_code_hash is not None
        assert len(db_sess.short_code_hash) == 64
        assert db_sess.status == "waiting_for_phone"

    # =========================================================================
    # Step 2: Student scans QR code with phone (GET /api/v1/mobile-upload/{token})
    # =========================================================================
    phone_open_resp = client.get(f"/api/v1/mobile-upload/{token}")
    assert phone_open_resp.status_code == 200, phone_open_resp.text
    phone_info = phone_open_resp.json()
    assert phone_info["profile_name"] == "Aksh NEET"
    assert phone_info["status"] == "PHONE_CONNECTED"

    # Pi polls status: observes PHONE_CONNECTED
    pi_poll = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=auth_headers)
    assert pi_poll.status_code == 200
    assert pi_poll.json()["status"] == "PHONE_CONNECTED"

    # Also verify fallback short code resolution works
    code_resolve_resp = client.post("/api/v1/mobile-upload/resolve-code", json={"code": short_code})
    assert code_resolve_resp.status_code == 200
    active_token = code_resolve_resp.json()["token"]
    assert len(active_token) >= 32

    # =========================================================================
    # Step 3: Phone uploads structured educational PDF
    # =========================================================================
    pdf_bytes = _generate_educational_pdf()
    upload_resp = client.post(
        f"/api/v1/mobile-upload/{active_token}/upload",
        files={"file": ("cell_biology_test.pdf", pdf_bytes, "application/pdf")},
    )
    assert upload_resp.status_code == 200, upload_resp.text
    upload_result = upload_resp.json()
    assert upload_result["status"] == "NEEDS_REVIEW"
    assert len(upload_result["candidate_questions"]) == 2

    # Check question 1 parsing
    q1 = upload_result["candidate_questions"][0]
    assert "powerhouse" in q1["question_text"].lower()
    assert len(q1["options"]) == 4
    assert q1["correct_key"] == "B"

    # Pi polls status: observes NEEDS_REVIEW
    pi_poll = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=auth_headers)
    assert pi_poll.status_code == 200
    assert pi_poll.json()["status"] == "NEEDS_REVIEW"

    # =========================================================================
    # Step 4: Student confirms, reviews, and publishes pack on phone
    # =========================================================================
    publish_payload = {
        "title": "NEET Biology - Cell Powerhouse",
        "subject": "Biology",
        "chapter": "Cell Biology",
        "add_to_practice": True,
        "questions": [
            {
                "question_text": "Which organelle is considered the powerhouse of the eukaryotic cell?",
                "options": [
                    {"key": "A", "text": "Ribosome"},
                    {"key": "B", "text": "Mitochondria"},
                    {"key": "C", "text": "Endoplasmic reticulum"},
                    {"key": "D", "text": "Golgi apparatus"},
                ],
                "correct_key": "B",
                "explanation": "Mitochondria generate ATP.",
            },
            {
                "question_text": "What is the primary function of plant chloroplasts?",
                "options": [
                    {"key": "A", "text": "Cellular respiration"},
                    {"key": "B", "text": "Photosynthesis"},
                    {"key": "C", "text": "Protein synthesis"},
                    {"key": "D", "text": "Lipid storage"},
                ],
                "correct_key": "B",
                "explanation": "Chloroplasts conduct photosynthesis.",
            },
        ],
    }

    pub_resp = client.post(f"/api/v1/mobile-upload/{active_token}/publish", json=publish_payload)
    assert pub_resp.status_code == 200, pub_resp.text
    pub_result = pub_resp.json()
    assert pub_result["status"] in ("SYNCING_TO_DEVICE", "PUBLISHING", "READY")
    set_id = pub_result["set_id"]
    assert set_id is not None
    assert pub_result["question_count"] == 2

    # =========================================================================
    # Step 5: Verify Canonical Content Records & Strict Profile Isolation
    # =========================================================================
    with app.state.session_factory() as session:
        # 1. QuestionPack exists and is active
        qp = session.scalar(select(QuestionPack).where(QuestionPack.set_id == set_id))
        assert qp is not None
        assert qp.title == "NEET Biology - Cell Powerhouse"
        assert qp.subject == "Biology"
        assert qp.is_active is True
        assert qp.question_count == 2
        pack_sha256 = qp.sha256

        # 2. SavedLibraryItem exists for student account
        saved = session.scalar(
            select(SavedLibraryItem).where(
                SavedLibraryItem.account_id == e2e_env["student_id"],
                SavedLibraryItem.set_id == set_id,
            )
        )
        assert saved is not None

        # 3. LibrarySelection exists for Profile A
        sel_a = session.scalar(
            select(LibrarySelection).where(
                LibrarySelection.study_profile_id == e2e_env["profile_a_id"],
                LibrarySelection.set_id == set_id,
            )
        )
        assert sel_a is not None

        # 4. Strict Isolation: LibrarySelection MUST NOT exist for Profile B
        sel_b = session.scalar(
            select(LibrarySelection).where(
                LibrarySelection.study_profile_id == e2e_env["profile_b_id"],
                LibrarySelection.set_id == set_id,
            )
        )
        assert sel_b is None, "Pack must not leak to unselected StudyProfile B!"

        # 5. ProfileContentDelivery queued for Profile A's device link
        delivery = session.scalar(
            select(ProfileContentDelivery).where(
                ProfileContentDelivery.link_id == e2e_env["profile_link_a_id"],
                ProfileContentDelivery.selection_id == sel_a.id,
            )
        )
        assert delivery is not None
        assert delivery.status == "queued"
        delivery_id = delivery.id

    # =========================================================================
    # Step 6: Raspberry Pi Sync Pipeline Downloads & Installs Pack
    # =========================================================================
    link_id = str(e2e_env["profile_link_a_id"])

    # Pi checks profile-content catalog
    cat_resp = client.get(
        f"/api/v1/profile-content/{link_id}/catalog?local_profile_id={e2e_env['local_profile_a']}",
        headers=auth_headers,
    )
    assert cat_resp.status_code == 200
    catalog = cat_resp.json()
    assert any(p["set_id"] == set_id for p in catalog["packs"])

    # Pi downloads exact pack bytes
    pack_resp = client.get(
        f"/api/v1/profile-content/{link_id}/packs/{set_id}/1?local_profile_id={e2e_env['local_profile_a']}",
        headers=auth_headers,
    )
    assert pack_resp.status_code == 200
    pack_bytes = pack_resp.content

    # Pi verifies SHA256 matches
    downloaded_hash = sha256(pack_bytes).hexdigest()
    assert downloaded_hash == pack_sha256

    # Pi updates delivery status to "installed"
    status_update = client.post(
        f"/api/v1/profile-content/{link_id}/status",
        headers=auth_headers,
        json={
            "local_profile_id": e2e_env["local_profile_a"],
            "set_id": set_id,
            "version": 1,
            "status": "installed",
        },
    )
    assert status_update.status_code == 200

    # Verify cloud database recorded installation acknowledgment
    with app.state.session_factory() as session:
        deliv = session.get(ProfileContentDelivery, delivery_id)
        assert deliv.status == "installed"
        assert deliv.completed_at is not None

    # =========================================================================
    # Step 7: Pi Polling confirms READY with Pack Metadata
    # =========================================================================
    final_pi_poll = client.get(f"/api/v1/mobile-upload-sessions/{session_id}/status", headers=auth_headers)
    assert final_pi_poll.status_code == 200
    poll_body = final_pi_poll.json()
    assert poll_body["status"] in ("READY", "COMPLETED")
    assert poll_body["result_set_id"] == set_id
    assert poll_body["pack_title"] == "NEET Biology - Cell Powerhouse"
    assert poll_body["question_count"] == 2

    # Ensure idempotency: repeated publish returns existing result safely
    dup_pub = client.post(f"/api/v1/mobile-upload/{active_token}/publish", json=publish_payload)
    assert dup_pub.status_code == 200
    assert dup_pub.json()["already_published"] is True
    assert dup_pub.json()["set_id"] == set_id
