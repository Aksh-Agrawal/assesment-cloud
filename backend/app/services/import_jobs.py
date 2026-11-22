"""Transactional import lifecycle, shared by account and QR capability routes."""

import hashlib
import json
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select, update

from backend.app.db.models import (
    ContentImportJob,
    LearningResource,
    SavedLibraryItem,
    SourceAsset,
    StudyProfile,
)
from backend.app.services.document_import import MAX_BYTES, candidate, validate_file


def profile_for(session, owner_id, profile_id):
    profile = session.scalar(
        select(StudyProfile).where(
            StudyProfile.id == profile_id,
            StudyProfile.account_id == owner_id,
            StudyProfile.status == "active",
        )
    )
    if profile is None:
        raise HTTPException(404, "Study profile not found")
    return profile


def create_job(
    session, storage, owner_id, profile_id, files, key, now, *, mobile_session_id=None, mapping=None
):
    profile = profile_for(session, owner_id, profile_id)
    if not key or len(key) > 100:
        raise HTTPException(422, "An upload retry key is required")
    if len(files) > 10 or sum(len(data) for _, data, _ in files) > MAX_BYTES:
        raise HTTPException(413, "Use up to 10 files totaling 20 MB or less")
    fingerprint = hashlib.sha256(
        json.dumps(
            [
                str(profile_id),
                str(mobile_session_id),
                mapping or {},
                [(name, hashlib.sha256(data).hexdigest(), role) for name, data, role in files],
            ],
            sort_keys=True,
        ).encode()
    ).hexdigest()
    existing = session.scalar(
        select(ContentImportJob).where(
            ContentImportJob.owner_account_id == owner_id, ContentImportJob.idempotency_key == key
        )
    )
    if existing:
        if existing.input_sha256 != fingerprint:
            raise HTTPException(409, "This retry key belongs to a different upload")
        return existing
    active = session.scalar(
        select(func.count())
        .select_from(ContentImportJob)
        .where(
            ContentImportJob.owner_account_id == owner_id,
            ContentImportJob.created_at > now - timedelta(hours=1),
        )
    )
    if active >= 20:
        raise HTTPException(
            429, "You have started 20 imports this hour. Resume a draft or try later."
        )
    checked = [(name, data, role, *validate_file(name, data)) for name, data, role in files]
    job = ContentImportJob(
        id=uuid4(),
        owner_account_id=owner_id,
        study_profile_id=profile_id,
        mobile_session_id=mobile_session_id,
        idempotency_key=key,
        input_sha256=fingerprint,
        status="queued" if files else "needs_review",
        parser_version="universal-1",
        retry_count=0,
        revision=1,
        draft={
            "metadata": {
                "title": "Imported questions",
                "subject": "General Practice",
                "chapter": "Imported Questions",
                "exam_context": profile.exam_context,
                "language": "",
                "source": "My upload",
            },
            "questions": []
            if files
            else [candidate(question_type="mcq", options=[{"key": k, "text": ""} for k in "ABCD"])],
        },
        warnings=[],
        settings={"mapping": mapping or {}},
        correction_count=0,
        created_at=now,
        updated_at=now,
    )
    session.add(job)
    session.flush()
    written = []
    try:
        for pos, (name, data, role, fmt, mime) in enumerate(checked):
            asset_id = uuid4()
            storage_key = "source-" + asset_id.hex + "." + fmt
            storage.put(storage_key, data)
            written.append(storage_key)
            session.add(
                SourceAsset(
                    id=asset_id,
                    job_id=job.id,
                    owner_account_id=owner_id,
                    original_filename=name,
                    mime_type=mime,
                    format=fmt,
                    byte_size=len(data),
                    sha256=hashlib.sha256(data).hexdigest(),
                    storage_key=storage_key,
                    position=pos,
                    role=role,
                    retention_state="retained",
                    created_at=now,
                )
            )
        session.commit()
    except Exception:
        session.rollback()
        for storage_key in written:
            try:
                storage.delete(storage_key)
            except Exception:
                pass  # Private unreferenced object; operator inventory cleanup is documented.
        raise HTTPException(
            503, "Your original file could not be saved. Retry this upload."
        ) from None
    return job


def assets_for(session, job):
    return session.scalars(
        select(SourceAsset)
        .where(SourceAsset.job_id == job.id, SourceAsset.owner_account_id == job.owner_account_id)
        .order_by(SourceAsset.position)
    ).all()


def job_for(session, owner_id, job_id, profile_id=None, mobile_session_id=None):
    query = select(ContentImportJob).where(
        ContentImportJob.id == job_id, ContentImportJob.owner_account_id == owner_id
    )
    if profile_id is not None:
        query = query.where(ContentImportJob.study_profile_id == profile_id)
    if mobile_session_id is not None:
        query = query.where(ContentImportJob.mobile_session_id == mobile_session_id)
    job = session.scalar(query.with_for_update())
    if job is None:
        raise HTTPException(404, "Import not found")
    profile_for(session, owner_id, job.study_profile_id)
    return job


def question_errors(q):
    errors = []
    if not q.get("question_text", "").strip():
        errors.append("Enter the question text.")
    kind = q.get("question_type")
    if kind == "descriptive":
        errors.append("Descriptive questions can be saved as an ungraded learning resource.")
    elif kind == "mcq":
        opts = q.get("options", [])
        if [o.get("key") for o in opts] != list("ABCD") or any(
            not o.get("text", "").strip() for o in opts
        ):
            errors.append("Complete all four options A–D.")
        if q.get("correct_key") not in "ABCD" or len(q.get("correct_key", "")) != 1:
            errors.append("Choose the correct answer.")
    elif kind == "numeric":
        import re

        if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)", q.get("correct_key", "")):
            errors.append("Enter the verified numeric answer.")
    else:
        errors.append("Choose a supported question type.")
    if not q.get("reviewed"):
        errors.append("Confirm that you reviewed this question and answer.")
    if q.get("media_ids"):
        errors.append(
            "Attached images are retained in resources. Image-dependent tests are not supported by this importer yet."
        )
    return errors


def view(session, job):
    resource = session.scalar(select(LearningResource).where(LearningResource.job_id == job.id))
    return {
        "id": str(job.id),
        "profile_id": str(job.study_profile_id),
        "status": job.status,
        "revision": job.revision,
        "draft": job.draft,
        "warnings": job.warnings,
        "error_code": job.error_code,
        "error_message": job.error_message,
        "result_set_id": job.result_set_id,
        "resource_id": str(resource.id) if resource else None,
        "retry_count": job.retry_count,
        "duration_ms": job.duration_ms,
        "validation": {q["id"]: question_errors(q) for q in job.draft.get("questions", [])},
        "assets": [
            {
                "id": str(a.id),
                "filename": a.original_filename,
                "mime_type": a.mime_type,
                "role": a.role,
                "position": a.position,
                "retained": a.retention_state == "retained",
            }
            for a in assets_for(session, job)
        ],
    }


def update_draft(session, job, revision, draft, now):
    if job.status not in {"needs_review", "failed"}:
        raise HTTPException(409, "Wait for processing, or open a draft that has not been published")
    if len(json.dumps(draft)) > 4_000_000:
        raise HTTPException(413, "This draft is too large")
    ids = [q["id"] for q in draft["questions"]]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "Question identities must be unique")
    changed = session.execute(
        update(ContentImportJob)
        .where(ContentImportJob.id == job.id, ContentImportJob.revision == revision)
        .values(
            draft=draft,
            revision=revision + 1,
            correction_count=job.correction_count + 1,
            updated_at=now,
        )
    )
    if not changed.rowcount:
        raise HTTPException(409, "This draft changed elsewhere. Reload before saving.")
    session.commit()
    session.refresh(job)
    return job


def publish_job(session, storage, job, now, *, resource=False, revision=None):
    from backend.app.api.routes.uploads import save_pack
    from shared.validator import PackValidationError, validate_pack_bytes

    if job.status in {"published", "resource"}:
        if (job.status == "resource") != resource:
            raise HTTPException(409, "This import was already saved in a different format")
        return job
    if job.status not in {"needs_review", "failed"} or (
        revision is not None and revision != job.revision
    ):
        raise HTTPException(409, "Save the latest review draft before publishing")
    draft = job.draft
    meta = draft["metadata"]
    if not meta.get("title", "").strip():
        raise HTTPException(422, "Enter a title")
    if resource:
        session.add(
            LearningResource(
                id=uuid4(),
                job_id=job.id,
                owner_account_id=job.owner_account_id,
                study_profile_id=job.study_profile_id,
                title=meta["title"],
                data=draft,
                created_at=now,
            )
        )
        job.status = "resource"
    else:
        errors = {q["id"]: question_errors(q) for q in draft["questions"] if question_errors(q)}
        if not draft["questions"] or errors:
            raise HTTPException(
                422,
                {
                    "message": "Review every question and verify all answer keys before publishing.",
                    "questions": errors,
                },
            )
        questions = []
        for i, q in enumerate(draft["questions"]):
            value = {k: q[k] for k in ("id", "question_text", "correct_key", "difficulty")}
            value.update(
                position=i + 1,
                topic=q.get("topic") or meta.get("chapter") or "Imported Questions",
                options=q["options"] if q["question_type"] == "mcq" else [],
                media_ref=None,
            )
            if q.get("explanation", "").strip():
                value["explanation"] = q["explanation"].strip()
            questions.append(value)
        # Deterministic identity prevents duplicate publication even across transaction retries.
        set_id = "student-import-" + job.id.hex
        pack = {
            "schema_version": 2
            if any(q["question_type"] == "numeric" for q in draft["questions"])
            else 1,
            "set": {
                "id": set_id,
                "version": 1,
                "title": meta["title"],
                "subject": meta.get("subject") or "General Practice",
                "chapter": meta.get("chapter") or "Imported Questions",
                "marking": meta.get("marking") or {"correct": 4, "wrong": -1, "skip": 0},
            },
            "questions": questions,
        }
        try:
            validate_pack_bytes(json.dumps(pack, ensure_ascii=False).encode())
        except PackValidationError as error:
            raise HTTPException(
                422,
                {
                    "message": "This review needs correction.",
                    "errors": [{"path": i.path, "message": i.message} for i in error.issues],
                },
            ) from None
        save_pack(session, storage, pack, now, owner_id=job.owner_account_id)
        session.add(
            SavedLibraryItem(
                account_id=job.owner_account_id,
                set_id=set_id,
                status="saved",
                created_at=now,
                updated_at=now,
            )
        )
        job.result_set_id, job.status = set_id, "published"
    job.updated_at = now
    job.revision += 1
    session.commit()
    return job


def cleanup_cancelled(session, storage, now):
    """Explicit worker maintenance; never delete originals referenced by a publication/resource."""
    jobs = session.scalars(
        select(ContentImportJob).where(
            ContentImportJob.status == "cancelled",
            ContentImportJob.updated_at < now - timedelta(days=7),
        )
    ).all()
    removed = 0
    for job in jobs:
        if job.result_set_id or session.scalar(
            select(LearningResource.id).where(LearningResource.job_id == job.id)
        ):
            continue
        for asset in assets_for(session, job):
            from backend.app.db.models import (
                AssignmentAttachment,
                ResourceAsset,
                SubmissionRevisionAsset,
            )
            if any(session.scalar(select(model.asset_id).where(model.asset_id == asset.id).limit(1))
                   for model in (ResourceAsset, SubmissionRevisionAsset, AssignmentAttachment)):
                continue
            if asset.retention_state == "retained":
                storage.delete(asset.storage_key)
                asset.retention_state = "deleted"
                removed += 1
    session.commit()
    return removed
