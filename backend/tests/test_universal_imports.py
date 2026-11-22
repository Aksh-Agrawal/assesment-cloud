"""Phase 3 fixtures are created locally
never read environment database credentials."""

import asyncio
import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pymupdf
import pytest
from fastapi import HTTPException
from PIL import Image
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker

from backend.app.db.models import (
    Base,
    ContentImportJob,
    ContentVersion,
    LearningResource,
    QuestionPack,
    QuestionSet,
    SourceAsset,
    StudentAccount,
    StudyProfile,
)
from backend.app.services import import_jobs as jobs
from backend.app.services.document_import import (
    ImportFailure,
    extract,
    parse_text_pages,
    validate_file,
)
from backend.app.services.library_catalog import catalog_query
from backend.app.services.storage import LocalStorageBackend
from backend.tools.import_worker import isolated_extract, run_once
from shared.validator import validate_pack_bytes

MCQ = "1. What is 2 + 2?\nA. 3\nB. 4\nC. 5\nD. 6\nAnswer: B\n"
CSV = b"Question,Option A,Option B,Option C,Option D,Correct answer,Subject,Chapter\nWhat is 2+2?,3,4,5,6,B,Mathematics,Arithmetic\nMissing options?,1,,,,,,\n"


def pdf(pages):
    with pymupdf.open() as doc:
        for text in pages:
            doc.new_page().insert_text((40, 40), text)
        return doc.tobytes()


def office(entries):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        )
        for name, text in entries.items():
            archive.writestr(name, text)
    return out.getvalue()


def docx(text):
    from xml.sax.saxutils import escape

    return office(
        {
            "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            + "".join(
                "<w:p><w:r><w:t>" + escape(line) + "</w:t></w:r></w:p>"
                for line in text.splitlines()
            )
            + "</w:body></w:document>"
        }
    )


def xlsx():
    headers = ["Question", "Option A", "Option B", "Option C", "Option D", "Correct answer"]
    rows = [headers, ["2+2?", "3", "4", "5", "6", "B"]]
    cells = "".join(
        "<row>"
        + "".join(
            f'<c r="{chr(65 + i)}{rn}" t="inlineStr"><is><t>{value}</t></is></c>'
            for i, value in enumerate(row)
        )
        + "</row>"
        for rn, row in enumerate(rows, 1)
    )
    return office(
        {
            "xl/workbook.xml": "<workbook/>",
            "xl/worksheets/sheet1.xml": "<worksheet><sheetData>"
            + cells
            + "</sheetData></worksheet>",
        }
    )


def image(fmt="PNG"):
    out = io.BytesIO()
    Image.new("RGB", (100, 100), "white").save(out, format=fmt)
    return out.getvalue()


@pytest.fixture
def ctx(tmp_path):
    engine = create_engine("sqlite:///" + (tmp_path / "imports.db").as_posix())

    @event.listens_for(engine, "connect")
    def fk(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    now = datetime.now(UTC)
    with factory() as session:
        a = StudentAccount(
            id=uuid4(),
            email="a@test",
            display_name="A",
            status="active",
            created_at=now,
            updated_at=now,
        )
        b = StudentAccount(
            id=uuid4(),
            email="b@test",
            display_name="B",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add_all([a, b])
        session.flush()
        p = StudyProfile(
            id=uuid4(),
            account_id=a.id,
            name="JEE",
            exam_context="JEE Main",
            status="active",
            created_at=now,
            updated_at=now,
        )
        p2 = StudyProfile(
            id=uuid4(),
            account_id=a.id,
            name="IAT",
            exam_context="IAT",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add_all([p, p2])
        session.commit()
        yield SimpleNamespace(
            session=session,
            factory=factory,
            engine=engine,
            now=now,
            a=a,
            b=b,
            p=p,
            p2=p2,
            storage=LocalStorageBackend(tmp_path / "private"),
            tmp=tmp_path,
        )
    engine.dispose()


def new(c, files=None, key=None):
    return jobs.create_job(
        c.session,
        c.storage,
        c.a.id,
        c.p.id,
        files if files is not None else [("questions.csv", CSV, "document")],
        key or uuid4().hex,
        c.now,
    )


def processed(c, **kwargs):
    job = new(c, **kwargs)
    assert run_once(c.factory, c.storage, extractor=extract)
    c.session.refresh(job)
    return job


def reviewed(c, job):
    draft = dict(job.draft)
    draft["questions"] = [dict(draft["questions"][0], reviewed=True)]
    return jobs.update_draft(c.session, job, job.revision, draft, c.now)


def test_text_pdf_and_source_pages():
    result = extract(
        "test.pdf",
        pdf([MCQ, "2. Explain photosynthesis in your own words. More text for this page."]),
    )
    assert len(result["questions"]) == 2
    assert result["questions"][0]["correct_key"] == "B"
    assert result["questions"][1]["source_page"] == 2
    assert result["questions"][1]["question_type"] == "descriptive"
    assert not result["questions"][0]["reviewed"]


def test_scanned_pdf_unavailable_and_configured(monkeypatch):
    monkeypatch.delenv("QUESTRAA_TESSERACT", raising=False)
    with pytest.raises(ImportFailure, match="Text recognition is unavailable"):
        extract("scan.pdf", pdf([""]))
    monkeypatch.setattr("backend.app.services.document_import.ocr_image", lambda data: MCQ)
    result = extract("scan.pdf", pdf([""]))
    assert result["questions"][0]["correct_key"] == "B"
    assert any("OCR" in w for w in result["warnings"])


@pytest.mark.parametrize(
    "name,data",
    [
        ("bad.pdf", b"%PDF-corrupt"),
        ("bad.docx", b"bad"),
        ("bad.xlsx", b"bad"),
        ("fake.png", b"not an image"),
    ],
)
def test_corrupt_formats(name, data):
    with pytest.raises(ImportFailure):
        extract(name, data)


def test_docx_paragraphs_and_tables():
    result = extract("paper.docx", docx(MCQ))
    assert len(result["questions"]) == 1
    assert result["questions"][0]["options"][1]["text"] == "4"
    assert result["questions"][0]["correct_key"] == "B"


@pytest.mark.parametrize("name,fmt", [("a.png", "PNG"), ("a.jpg", "JPEG"), ("a.webp", "WEBP")])
def test_images_validate_then_require_ocr(monkeypatch, name, fmt):
    data = image(fmt)
    assert validate_file(name, data)[1].startswith("image/")
    monkeypatch.delenv("QUESTRAA_TESSERACT", raising=False)
    with pytest.raises(ImportFailure) as error:
        extract(name, data)
    assert error.value.code == "OCR_UNAVAILABLE"
    monkeypatch.setattr("backend.app.services.document_import.ocr_image", lambda data: MCQ)
    assert extract(name, data)["questions"][0]["correct_key"] == "B"


def test_csv_aliases_mapping_and_invalid_rows_retained():
    result = extract("test.csv", CSV)
    assert len(result["questions"]) == 2
    assert result["questions"][1]["warnings"]
    result = extract(
        "test.csv",
        b"Stem,Pick1,Pick2,Pick3,Pick4,Key\nQuestion?,one,two,three,four,C\n",
        {
            "question_text": "Stem",
            **{f"option_{k.lower()}": f"Pick{i}" for i, k in enumerate("ABCD", 1)},
            "correct_key": "Key",
        },
    )
    assert result["questions"][0]["correct_key"] == "C"
    assert result["questions"][0]["question_text"] == "Question?"


def test_xlsx_inline_strings():
    result = extract("test.xlsx", xlsx())
    assert len(result["questions"]) == 1
    assert result["questions"][0]["correct_key"] == "B"


def test_spreadsheet_columns_and_first_workbook_sheet():
    with pytest.raises(ImportFailure, match="128"):
        extract("wide.csv", (",".join(f"h{i}" for i in range(129)) + "\n").encode())
    with pytest.raises(ImportFailure, match="unique heading"):
        extract("duplicate.csv", b"Question,Question\nOne,Two\n")
    with zipfile.ZipFile(io.BytesIO(xlsx())) as archive:
        entries = {name: archive.read(name) for name in archive.namelist() if name != "[Content_Types].xml"}
    entries["xl/workbook.xml"] = '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Questions" r:id="rId2"/><sheet name="Other" r:id="rId1"/></sheets></workbook>'
    entries["xl/_rels/workbook.xml.rels"] = '<Relationships><Relationship Id="rId2" Target="worksheets/sheet2.xml"/><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'
    entries["xl/worksheets/sheet2.xml"] = entries["xl/worksheets/sheet1.xml"].replace(b"2+2?", b"First workbook sheet?")
    assert extract("order.xlsx", office(entries))["questions"][0]["question_text"] == "First workbook sheet?"
    entries["xl/_rels/workbook.xml.rels"] = '<Relationships><Relationship Id="rId2" Target="https://external.invalid/file" TargetMode="External"/></Relationships>'
    with pytest.raises(ImportFailure, match="first worksheet"):
        extract("external.xlsx", office(entries))


def test_answer_keys_require_explicit_evidence():
    # The legacy parser accepts a broad 'Key' section; universal review must not
    # adopt an answer from unrelated document text.
    result = parse_text_pages([MCQ.replace("Answer: B", "") + "Key:\n1. C"], "paper.docx")
    assert result["questions"][0]["correct_key"] == ""
    assert not result["questions"][0]["reviewed"]


def test_ocr_adapter_invocation_and_timeout(monkeypatch):
    import subprocess
    import sys

    from backend.app.services.document_import import ocr_image

    monkeypatch.setenv("QUESTRAA_TESSERACT", sys.executable)
    def run(arguments, **options):
        assert arguments[0] == sys.executable
        assert arguments[2:] == ["stdout", "-l", "eng", "--psm", "3"]
        assert Path(arguments[1]).is_file()
        assert options["shell"] is False and options["timeout"] == 20
        assert options["env"]["OMP_THREAD_LIMIT"] == "1"
        return SimpleNamespace(stdout=MCQ.encode())
    monkeypatch.setattr(subprocess, "run", run)
    assert ocr_image(image()) == MCQ
    def timeout(*arguments, **options):
        raise subprocess.TimeoutExpired(arguments[0], options["timeout"])
    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ImportFailure) as error:
        ocr_image(image())
    assert error.value.code == "OCR_FAILED"


def test_json_canonical_backward_compatibility():
    data = Path("content/sample_biology.json").read_bytes()
    before = validate_pack_bytes(data)
    result = extract("pack.json", data)
    assert len(result["questions"]) == len(before.question_set.questions)
    assert result["questions"][0]["id"] == before.question_set.questions[0].id
    assert data == Path("content/sample_biology.json").read_bytes()


def test_missing_conflicting_duplicate_and_unmatched_keys():
    result = parse_text_pages(
        [MCQ.replace("Answer: B", "") + "\nAnswer Key:\n1. A\n1. B\n4. C"], "x"
    )
    assert result["questions"][0]["correct_key"] == ""
    assert any("Conflicting" in w for w in result["questions"][0]["warnings"])
    assert any("Unmatched" in w for w in result["warnings"])
    dup = parse_text_pages([MCQ + "\n" + MCQ], "x")
    assert len(dup["questions"]) == 2
    assert all(not q["correct_key"] for q in dup["questions"])
    assert len({q["id"] for q in dup["questions"]}) == 2


def test_numeric_math_and_empty():
    result = parse_text_pages(
        ["1. Find √4. Give a numeric answer.\nAnswer: 2\n\n2. Explain your reasoning."], "math.docx"
    )
    assert result["questions"][0]["question_type"] == "numeric"
    assert result["questions"][0]["correct_key"] == "2"
    assert any("mathematical" in w for w in result["questions"][0]["warnings"])
    assert parse_text_pages([""], "empty")["questions"] == []


@pytest.mark.parametrize(
    "name", ["../a.csv", "C:\\a.csv", "a/b.csv", "a\\b.csv", "a:evil.csv", ".hidden.csv"]
)
def test_unsafe_names(name):
    with pytest.raises(ImportFailure):
        validate_file(name, CSV)


def test_zip_traversal_entities_and_limits():
    with pytest.raises(ImportFailure):
        extract("bad.docx", office({"word/document.xml": "<a/>", "../evil": "oops"}))
    with pytest.raises(ImportFailure):
        extract(
            "bad.docx", office({"word/document.xml": '<!DOCTYPE a [<!ENTITY x "foo">]><a>&x;</a>'})
        )
    with pytest.raises(ImportFailure):
        validate_file("bad.csv", b"x" * (20 * 1024 * 1024 + 1))


def test_persist_restart_retry_identity_and_source_hash(ctx):
    c = ctx
    job = new(c, key="same")
    assert new(c, key="same").id == job.id
    assert job.status == "queued"
    assert run_once(c.factory, c.storage, extractor=extract)
    c.session.refresh(job)
    assert job.status == "needs_review" and len(job.draft["questions"]) == 2
    asset = jobs.assets_for(c.session, job)[0]
    assert hashlib.sha256(c.storage.get(asset.storage_key)).hexdigest() == asset.sha256
    with pytest.raises(HTTPException) as error:
        new(c, files=[("different.csv", CSV, "document")], key="same")
    assert error.value.status_code == 409


def test_worker_reclaims_expired_lease_and_cancel_wins(ctx):
    c = ctx
    job = new(c)
    job.status, job.lease_token, job.lease_until = (
        "processing",
        "dead",
        c.now - timedelta(seconds=1),
    )
    c.session.commit()
    assert run_once(c.factory, c.storage, extractor=extract)
    c.session.refresh(job)
    assert job.status == "needs_review"
    other = new(c)

    def cancelled_extract(*args):
        with c.factory() as s:
            row = s.get(ContentImportJob, other.id)
            row.status, row.lease_token = "cancelled", None
            s.commit()
        return extract(*args)

    assert run_once(c.factory, c.storage, extractor=cancelled_extract)
    c.session.refresh(other)
    assert other.status == "cancelled" and other.draft["questions"] == []


def test_storage_failure_never_reports_persistence(ctx):
    class Broken:
        def put(self, *args):
            raise OSError("private failure")

    c = ctx
    with pytest.raises(HTTPException) as error:
        jobs.create_job(
            c.session, Broken(), c.a.id, c.p.id, [("x.csv", CSV, "document")], "fail", c.now
        )
    assert error.value.status_code == 503
    assert c.session.scalar(select(func.count()).select_from(ContentImportJob)) == 0
    assert c.session.scalar(select(func.count()).select_from(SourceAsset)) == 0


def test_owner_profile_isolation_and_draft_resume(ctx):
    c = ctx
    job = processed(c)
    for owner, profile in [(c.b.id, c.p.id), (c.a.id, c.p2.id)]:
        with pytest.raises(HTTPException) as error:
            jobs.job_for(c.session, owner, job.id, profile)
        assert error.value.status_code == 404
    draft = json.loads(json.dumps(job.draft))
    draft["questions"][0]["question_text"] = "Edited"
    revision = job.revision
    jobs.update_draft(c.session, job, revision, draft, c.now)
    with c.factory() as another:
        assert (
            another.get(ContentImportJob, job.id).draft["questions"][0]["question_text"] == "Edited"
        )
    with pytest.raises(HTTPException):
        jobs.update_draft(c.session, job, revision, draft, c.now)


def test_review_publish_library_idempotency_and_exact_hash(ctx):
    c = ctx
    job = processed(c)
    with pytest.raises(HTTPException):
        jobs.publish_job(c.session, c.storage, job, c.now)
    reviewed(c, job)
    jobs.publish_job(c.session, c.storage, job, c.now)
    jobs.publish_job(c.session, c.storage, job, c.now)
    assert c.session.scalar(select(func.count()).select_from(QuestionSet)) == 1
    assert c.session.scalar(select(func.count()).select_from(QuestionPack)) == 1
    pack = c.session.scalar(select(QuestionPack))
    version = c.session.scalar(select(ContentVersion))
    data = c.storage.get(pack.storage_path)
    assert data == version.data
    assert validate_pack_bytes(data).sha256 == pack.sha256
    rows = c.session.execute(catalog_query(c.a.id, c.p.id, collection=True)).all()
    assert len(rows) == 1 and rows[0][0].set_id == job.result_set_id
    assert c.session.execute(catalog_query(c.b.id)).all() == []


def test_ungraded_resource_retains_original_and_cleanup_only_cancelled(ctx):
    c = ctx
    job = processed(c)
    jobs.publish_job(c.session, c.storage, job, c.now, resource=True)
    jobs.publish_job(c.session, c.storage, job, c.now, resource=True)
    assert c.session.scalar(select(func.count()).select_from(LearningResource)) == 1
    assert c.session.scalar(select(func.count()).select_from(QuestionPack)) == 0
    cancelled = new(c)
    cancelled.status, cancelled.updated_at = "cancelled", c.now - timedelta(days=8)
    c.session.commit()
    assert jobs.cleanup_cancelled(c.session, c.storage, c.now) == 1
    assert c.storage.get(jobs.assets_for(c.session, job)[0].storage_key) == CSV


def test_manual_builder_and_numeric_publication(ctx):
    c = ctx
    job = new(c, files=[])
    q = dict(
        job.draft["questions"][0],
        question_text="Find 2+2",
        question_type="numeric",
        options=[],
        correct_key="4",
        reviewed=True,
    )
    draft = {**job.draft, "questions": [q]}
    jobs.update_draft(c.session, job, job.revision, draft, c.now)
    jobs.publish_job(c.session, c.storage, job, c.now)
    pack = c.session.scalar(select(QuestionPack))
    assert pack.schema_version == 2
    assert (
        validate_pack_bytes(c.storage.get(pack.storage_path)).question_set.questions[0].correct_key
        == "4"
    )


def test_separate_answer_key_and_failed_partial_results(ctx):
    c = ctx
    job = processed(
        c,
        files=[
            ("paper.docx", docx(MCQ.replace("Answer: B", "")), "document"),
            ("key.docx", docx("Answer Key:\n1. B\n8. C"), "answer_key"),
        ],
    )
    assert job.draft["questions"][0]["correct_key"] == "B"
    assert any("uniquely" in w for w in job.warnings)
    failed = processed(
        c, files=[("good.csv", CSV, "document"), ("bad.pdf", b"%PDF-broken", "document")]
    )
    assert failed.status == "failed" and len(failed.draft["questions"]) == 2


def test_isolated_worker_process():
    result = isolated_extract("x.csv", CSV, {})
    assert len(result["questions"]) == 2


def test_http_upload_review_publish_and_cross_account(ctx):
    import subprocess
    import sys
    try:
        subprocess.run([sys.executable, "-c", "import asyncio; asyncio.run(asyncio.sleep(0))"],
                       timeout=5, check=True, capture_output=True)
    except (subprocess.SubprocessError, OSError):
        pytest.fail("HTTP prerequisite blocked: Python cannot initialize its event-loop socketpair in this environment.")
    from backend.app.config import Settings
    from backend.app.main import create_app
    from backend.app.services.student_auth import current_student

    c = ctx
    app = create_app(
        Settings(
            database_url=str(c.engine.url),
            content_storage_path=c.tmp / "private",
            web_origin="http://localhost:3000",
        )
    )
    app.dependency_overrides[current_student] = lambda: c.a
    base = f"/api/v1/student/profiles/{c.p.id}/imports"

    async def scenario():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", timeout=10
        ) as client:
            response = await client.post(
                base,
                headers={"Idempotency-Key": "http"},
                files={"files": ("paper.csv", CSV, "text/csv")},
            )
            assert response.status_code == 201, response.text
            job_id = response.json()["id"]
            assert run_once(c.factory, c.storage, extractor=extract)
            response = await client.get(base + "/" + job_id)
            assert response.status_code == 200
            data = response.json()
            draft = data["draft"]
            draft["questions"] = [dict(draft["questions"][0], reviewed=True)]
            response = await client.put(
                base + "/" + job_id, json={"revision": data["revision"], "draft": draft}
            )
            assert response.status_code == 200, response.text
            response = await client.post(
                base + "/" + job_id + "/publish", json={"revision": response.json()["revision"]}
            )
            assert response.status_code == 200, response.text
            app.dependency_overrides[current_student] = lambda: c.b
            response = await client.get(base + "/" + job_id)
            assert response.status_code == 404

    asyncio.run(asyncio.wait_for(scenario(), timeout=25))
    app.state.engine.dispose()


def qr_context(c):
    from backend.app.db.models import (
        AccountDeviceLink,
        Device,
        MobileUploadSession,
        ProfileDeviceLink,
    )
    from backend.app.services.auth import token_hash
    device = Device(device_id=uuid4(), display_name="Test Pi", status="active", created_at=c.now)
    c.session.add(device)
    c.session.flush()
    c.session.add(AccountDeviceLink(id=uuid4(), account_id=c.a.id, device_id=device.id, status="active", created_at=c.now))
    link = ProfileDeviceLink(id=uuid4(), student_account_id=c.a.id, study_profile_id=c.p.id, device_id=device.id,
            local_profile_id="test-local", status="active", created_at=c.now, updated_at=c.now)
    c.session.add(link)
    c.session.flush()
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(clock=lambda:c.now,
            storage=c.storage, auth_secret=b"test-secret-for-private-qr", settings=SimpleNamespace())))
    token = "test-capability"
    row = MobileUploadSession(id=uuid4(), token_hash=token_hash(request, "mobile-upload:"+token),
            student_account_id=c.a.id, study_profile_id=c.p.id, device_id=device.id, link_id=link.id,
            status="phone_connected", expires_at=c.now+timedelta(minutes=10), created_at=c.now)
    c.session.add(row)
    c.session.commit()
    job = jobs.create_job(c.session, c.storage, c.a.id, c.p.id, [("paper.csv", CSV, "document")], "qr-import", c.now, mobile_session_id=row.id)
    assert run_once(c.factory, c.storage, extractor=extract)
    c.session.refresh(job)
    return SimpleNamespace(request=request, token=token, row=row, job=job, device=device, link=link)


def test_qr_scope_expiry_revocation_and_cancel(ctx):
    from backend.app.api.routes.imports import list_mobile_imports, read_mobile_import
    c = ctx
    qr = qr_context(c)
    assert read_mobile_import(qr.token, qr.job.id, qr.request, c.session)["id"] == str(qr.job.id)
    unrelated = new(c)
    listing = list_mobile_imports(qr.token, qr.request, c.session, offset=0, limit=20)
    assert [j["id"] for j in listing["items"]] == [str(qr.job.id)]
    assert str(unrelated.id) not in str(listing)
    with pytest.raises(HTTPException) as error:
        read_mobile_import(qr.token, unrelated.id, qr.request, c.session)
    assert error.value.status_code == 404
    qr.row.expires_at = c.now - timedelta(seconds=1)
    c.session.commit()
    with pytest.raises(HTTPException) as error:
        read_mobile_import(qr.token, qr.job.id, qr.request, c.session)
    assert error.value.status_code == 410
    qr.row.expires_at, qr.row.status = c.now + timedelta(minutes=10), "cancelled"
    c.session.commit()
    with pytest.raises(HTTPException) as error:
        read_mobile_import(qr.token, qr.job.id, qr.request, c.session)
    assert error.value.status_code == 410
    qr.row.status = "needs_review"
    qr.link.status, qr.link.revoked_at = "revoked", c.now
    c.session.commit()
    with pytest.raises(HTTPException) as error:
        read_mobile_import(qr.token, qr.job.id, qr.request, c.session)
    assert error.value.status_code == 410


def test_qr_publish_practice_web_and_pi_exact_bytes(ctx):
    from backend.app.api.dependencies import AuthenticatedDevice
    from backend.app.api.routes.imports import (
        PublishInput,
        mobile_deliver,
        mobile_practice,
        publish_mobile_import,
    )
    from backend.app.api.routes.library import Acknowledge, acknowledge, profile_download
    from backend.app.api.routes.mobile_upload import session_status
    from backend.app.api.routes.practice import Start, start
    from backend.app.db.models import ProfileContentDelivery
    c = ctx
    qr = qr_context(c)
    actor = AuthenticatedDevice(database_id=qr.device.id, device_id=str(qr.device.device_id))
    assert session_status(qr.row.id, qr.request, c.session, actor)["status"] == "NEEDS_REVIEW"
    reviewed(c, qr.job)
    body = PublishInput(revision=qr.job.revision)
    first = publish_mobile_import(qr.token, qr.job.id, body, qr.request, c.session)
    again = publish_mobile_import(qr.token, qr.job.id, body, qr.request, c.session)
    assert first["result_set_id"] == again["result_set_id"]
    assert not c.session.scalars(select(ProfileContentDelivery)).all()
    mobile_practice(qr.token, qr.job.id, qr.request, c.session)
    web = start(c.p.id, Start(attempt_id=uuid4(), set_id=qr.job.result_set_id), qr.request, c.session, c.a)
    assert web["set_id"] == qr.job.result_set_id
    assert mobile_deliver(qr.token, qr.job.id, qr.request, c.session)["status"] == "queued"
    mobile_deliver(qr.token, qr.job.id, qr.request, c.session)
    assert c.session.scalar(select(func.count()).select_from(ProfileContentDelivery)) == 1
    actor = AuthenticatedDevice(database_id=qr.device.id, device_id=str(qr.device.device_id))
    pack = c.session.scalar(select(QuestionPack).where(QuestionPack.set_id == qr.job.result_set_id))
    response = profile_download(qr.link.id, pack.set_id, 1, "test-local", qr.request, c.session, actor, pack_schema=2)
    assert hashlib.sha256(response.body).hexdigest() == pack.sha256
    assert session_status(qr.row.id, qr.request, c.session, actor)["status"] == "SYNCING_TO_DEVICE"
    acknowledge(qr.link.id, Acknowledge(local_profile_id="test-local", set_id=pack.set_id, version=1, status="installed"), qr.request, c.session, actor)
    assert session_status(qr.row.id, qr.request, c.session, actor)["status"] == "READY"


def test_additive_migration_retains_prior_rows(ctx):
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    from backend.tests.test_database_stabilization import seed_evidence, snapshot
    c = ctx
    target = 'sqlite:///' + (c.tmp / 'migration.db').as_posix()
    config = Config('backend/alembic.ini')
    config.attributes['database_url'] = target
    command.upgrade(config, '20261120_02')
    engine = create_engine(target)
    tables = seed_evidence(engine)
    before = snapshot(engine, tables)
    command.upgrade(config, 'head')
    command.check(config)
    assert before == snapshot(engine, tables)
    assert {'source_assets', 'content_import_jobs', 'learning_resources'} <= set(inspect(engine).get_table_names())
    command.downgrade(config, '20261120_02')
    assert before == snapshot(engine, tables)
    engine.dispose()


def test_postgres_readiness_requires_import_schema():
    from unittest.mock import MagicMock

    from backend.app.api.routes.health import readiness

    engine = MagicMock()
    connection = engine.connect.return_value.__enter__.return_value
    connection.dialect.name = "postgresql"
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    for revision, status in (("20261120_02", 503), ("20261122_01", 503), ("20261122_02", 503), ("20261122_03", 200)):
        connection.execute.return_value.scalar_one.return_value = revision
        assert readiness(request).status_code == status
