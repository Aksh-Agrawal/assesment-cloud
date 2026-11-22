"""Private resources reuse SourceAsset; references grant no implicit access."""

import hashlib
import json
from datetime import timedelta
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

from fastapi import HTTPException
from sqlalchemy import delete, exists, func, or_, select, update

from backend.app.db.models import (
    ContentImportJob,
    LearningResource,
    ResourceAsset,
    ResourceCollection,
    ResourceCollectionItem,
    ResourceProfile,
    SourceAsset,
)
from backend.app.services.document_import import (
    MAX_BYTES,
    ImportFailure,
    safe_filename,
    validate_file,
)
from backend.app.services.import_jobs import profile_for
from backend.app.services.pairing import _aware

CONTRACT = json.loads((Path(__file__).resolve().parents[3] / "schemas/learning-content.json").read_text())


def resource_for(session, owner_id, resource_id, *, active=False):
    row = session.scalar(select(LearningResource).where(
        LearningResource.id == resource_id, LearningResource.owner_account_id == owner_id,
    ).with_for_update())
    if row is None or (active and row.status != "active"):
        raise HTTPException(404, "Resource not found")
    return row


def source_for(session, asset_id, *, owner_id=None, staff_id=None):
    if (owner_id is None) == (staff_id is None):
        raise HTTPException(403, "An authenticated file owner is required")
    row = session.get(SourceAsset, asset_id)
    if row is None or row.retention_state != "retained" or (
        owner_id is not None and row.owner_account_id != owner_id
    ) or (staff_id is not None and row.owner_staff_id != staff_id):
        raise HTTPException(404, "File not found")
    if row.job_id:
        job = session.get(ContentImportJob, row.job_id)
        if job.status == "cancelled":
            raise HTTPException(409, "This source belongs to a cancelled import")
    return row


def store_source(session, storage, name, data, key, now, *, owner_id=None, staff_id=None):
    if not key or len(key) > 100:
        raise HTTPException(422, "A file retry key is required")
    try:
        if name.lower().endswith((".txt", ".md")):
            safe_filename(name)
            if not data or len(data) > MAX_BYTES:
                raise ImportFailure("FILE_SIZE", "Choose a non-empty file under 20 MB")
            text = data.decode("utf-8-sig")
            if "\x00" in text:
                raise ValueError()
            fmt, mime = name.rsplit(".", 1)[-1].lower(), "text/plain"
        else:
            fmt, mime = validate_file(name, data)
    except (ImportFailure, UnicodeError, ValueError) as error:
        raise HTTPException(422, getattr(error, "message", "Use a supported UTF-8 educational document")) from None
    if fmt == "pdf":
        import pymupdf
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass or not 0 < len(document) <= 80:
                    raise ValueError()
        except Exception:
            raise HTTPException(422, "Use an unlocked, readable PDF with 1–80 pages") from None
    sha = hashlib.sha256(data).hexdigest()
    query = select(SourceAsset).where(SourceAsset.upload_key == key)
    query = query.where(SourceAsset.owner_account_id == owner_id) if owner_id else query.where(SourceAsset.owner_staff_id == staff_id)
    existing = session.scalar(query)
    if existing:
        if existing.sha256 != sha or existing.original_filename != name:
            raise HTTPException(409, "This retry key was used for a different file")
        return existing
    recent = select(func.count()).select_from(SourceAsset).where(SourceAsset.upload_key.is_not(None), SourceAsset.created_at > now-timedelta(hours=1))
    recent = recent.where(SourceAsset.owner_account_id == owner_id) if owner_id else recent.where(SourceAsset.owner_staff_id == staff_id)
    if session.scalar(recent) >= 100:
        raise HTTPException(429, "You have uploaded 100 files this hour. Reuse saved files or try later.")
    asset = SourceAsset(id=uuid4(), owner_account_id=owner_id, owner_staff_id=staff_id,
        upload_key=key, original_filename=name, format=fmt, mime_type=mime,
        byte_size=len(data), sha256=sha, storage_key="source-" + uuid4().hex + "." + fmt,
        position=0, role="document", retention_state="retained", created_at=now)
    try:
        storage.put(asset.storage_key, data)
        session.add(asset)
        session.commit()
    except Exception:
        session.rollback()
        try:
            storage.delete(asset.storage_key)
        except Exception:
            pass
        raise HTTPException(503, "Your file could not be saved. Retry with the same file.") from None
    return asset


def asset_view(asset):
    return dict(id=str(asset.id), filename=asset.original_filename, mime_type=asset.mime_type,
                byte_size=asset.byte_size, created_at=_aware(asset.created_at))


def resource_sources(session, row):
    # Phase 3 resources retain their job relationship; no file copy or duplicate registry.
    return session.scalars(select(SourceAsset).where(
        SourceAsset.retention_state == "retained",
        or_(SourceAsset.id.in_(select(ResourceAsset.asset_id).where(ResourceAsset.resource_id == row.id)),
            SourceAsset.job_id == row.job_id if row.job_id else False),
    ).order_by(SourceAsset.position, SourceAsset.id)).all()


def resource_view(session, row, *, detail=False):
    metadata = row.metadata_json if row.updated_at is not None else row.data.get("metadata", {})
    metadata = {k: v for k, v in metadata.items() if k in {"exam", "subject", "chapter", "topic", "language", "tags"} and isinstance(v, str)}
    value = dict(id=str(row.id), job_id=str(row.job_id) if row.job_id else None,
        content_type="learning_resource", pi_compatible=False, visibility="private",
        title=row.title, description=row.description, resource_type=row.resource_type,
        status=row.status, revision=row.revision, metadata=metadata,
        created_at=_aware(row.created_at), updated_at=_aware(row.updated_at) if row.updated_at else None,
        question_count=len(row.data.get("questions", [])))
    if detail:
        value.update(files=[asset_view(a) for a in resource_sources(session, row)],
            profile_ids=sorted({str(p) for p in session.scalars(select(ResourceProfile.profile_id).where(ResourceProfile.resource_id == row.id))} | ({str(row.study_profile_id)} if row.study_profile_id else set())),
            collection_ids=[str(c) for c in session.scalars(select(ResourceCollectionItem.collection_id).where(ResourceCollectionItem.resource_id == row.id))],
            notes=row.data.get("notes", row.data.get("source_text", "")), processing_state="saved")
    return value


def save_resource(session, owner_id, body, now, row=None):
    for pid in body.profile_ids:
        profile_for(session, owner_id, pid)
    assets = [source_for(session, aid, owner_id=owner_id) for aid in dict.fromkeys(body.asset_ids)]
    if sum(a.byte_size for a in assets) > MAX_BYTES:
        raise HTTPException(413, "Keep resource attachments under 20 MB total")
    if row is None:
        identity = uuid5(NAMESPACE_URL, f"questraa-resource:{owner_id}:{body.request_key}") if body.request_key else uuid4()
        fingerprint = hashlib.sha256(json.dumps(body.model_dump(mode="json", exclude={"revision"}), sort_keys=True).encode()).hexdigest()
        previous = session.get(LearningResource, identity)
        if previous:
            if previous.owner_account_id != owner_id or previous.data.get("creation_sha256") != fingerprint:
                raise HTTPException(409, "This resource retry key belongs to different content. Refresh your resources.")
            return resource_view(session, previous, detail=True)
        row = LearningResource(id=identity, owner_account_id=owner_id, title=body.title,
            data={"questions": [], "notes": body.notes, "creation_sha256": fingerprint}, created_at=now, revision=1,
            description=body.description, resource_type=body.resource_type,
            metadata_json=body.metadata, status="active", updated_at=now,
            study_profile_id=body.profile_ids[0] if body.profile_ids else None)
        session.add(row)
        session.flush()
    else:
        changed = session.execute(update(LearningResource).where(
            LearningResource.id == row.id, LearningResource.revision == body.revision,
        ).values(title=body.title, description=body.description, resource_type=body.resource_type,
                 metadata_json=body.metadata, status=body.status, revision=body.revision + 1,
                 study_profile_id=body.profile_ids[0] if body.profile_ids else None,
                 data={**row.data, "notes": body.notes}, updated_at=now))
        if changed.rowcount != 1:
            raise HTTPException(409, "Resource changed elsewhere. Reload before saving.")
    session.execute(delete(ResourceProfile).where(ResourceProfile.resource_id == row.id))
    session.add_all([ResourceProfile(resource_id=row.id, profile_id=pid) for pid in set(body.profile_ids)])
    # Explicit attachments may be reorganized, but original import files remain retained.
    session.execute(delete(ResourceAsset).where(ResourceAsset.resource_id == row.id))
    session.add_all([ResourceAsset(resource_id=row.id, asset_id=a.id) for a in assets])
    session.commit()
    session.refresh(row)
    return resource_view(session, row, detail=True)


def list_resources(session, owner_id, *, profile_id=None, search="", subject="", kind="", status="active", collection_id=None, offset=0, limit=20):
    query = select(LearningResource).where(LearningResource.owner_account_id == owner_id, LearningResource.status == status)
    if profile_id:
        profile_for(session, owner_id, profile_id)
        query = query.where(or_(LearningResource.study_profile_id == profile_id, exists(select(ResourceProfile.resource_id).where(
            ResourceProfile.resource_id == LearningResource.id, ResourceProfile.profile_id == profile_id))))
    if search:
        query = query.where(LearningResource.title.ilike("%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%", escape="\\"))
    if subject:
        query = query.where(or_(LearningResource.metadata_json["subject"].as_string() == subject,
            LearningResource.updated_at.is_(None) & (LearningResource.data["metadata"]["subject"].as_string() == subject)))
    if kind:
        query = query.where(LearningResource.resource_type == kind)
    if collection_id:
        collection_for(session, owner_id, collection_id)
        query = query.where(LearningResource.id.in_(select(ResourceCollectionItem.resource_id).where(ResourceCollectionItem.collection_id == collection_id)))
    # Project card metadata, not full notes/candidate drafts or file bytes.
    columns = [getattr(LearningResource, key) for key in ("id", "job_id", "title", "description", "resource_type", "status", "revision", "metadata_json", "created_at", "updated_at")]
    rows = session.execute(query.with_only_columns(*columns,
        LearningResource.data["metadata"].label("legacy_metadata"),
        func.coalesce(func.json_array_length(LearningResource.data["questions"]), 0).label("question_count"))
        .order_by(LearningResource.created_at.desc(), LearningResource.id).offset(offset).limit(limit+1)).mappings().all()
    items = []
    for row in rows[:limit]:
        value = {k: v for k, v in row.items() if k not in {"legacy_metadata", "metadata_json"}}
        metadata = row["metadata_json"] if row["updated_at"] is not None else row["legacy_metadata"] or {}
        value.update(id=str(row["id"]), job_id=str(row["job_id"]) if row["job_id"] else None,
            content_type="learning_resource", pi_compatible=False, visibility="private",
            metadata={k:v for k,v in metadata.items() if k in {"exam","subject","chapter","topic","language","tags"} and isinstance(v,str)},
            created_at=_aware(row["created_at"]), updated_at=_aware(row["updated_at"]) if row["updated_at"] else None)
        items.append(value)
    return dict(items=items, next_offset=offset+limit if len(rows)>limit else None)


def collection_for(session, owner_id, collection_id):
    row = session.get(ResourceCollection, collection_id)
    if row is None or row.owner_account_id != owner_id:
        raise HTTPException(404, "Collection not found")
    return row


def convert_resource(session, owner_id, resource, key, now):
    from backend.app.services.import_jobs import create_job

    profile_id = resource.study_profile_id
    if profile_id is None:
        profile_id = session.scalar(select(ResourceProfile.profile_id).where(ResourceProfile.resource_id == resource.id))
    if not profile_id:
        raise HTTPException(422, "Organize this resource under a study profile before converting")
    if not resource.data.get("questions"):
        raise HTTPException(422, "No extracted questions yet. Use Create or Import with the original document.")
    existing = session.scalar(select(ContentImportJob).where(ContentImportJob.owner_account_id == owner_id,
                                                           ContentImportJob.idempotency_key == key))
    expected = "resource:" + str(resource.id)
    if existing:
        if existing.settings.get("resource_origin") != expected:
            raise HTTPException(409, "This retry key belongs to another import")
        return existing
    # Reuse the same source registry and editable review format. Never auto-publish.
    job = create_job(session, None, owner_id, profile_id, [], key, now)
    prior = resource.data.get("metadata", {})
    metadata = {k:v for k,v in prior.items() if k in {"title","subject","chapter","exam_context","language","source","marking"}}
    for field in ("subject", "chapter", "language"):
        if field in resource.metadata_json:
            metadata[field] = resource.metadata_json[field]
    metadata.update(title=resource.title, exam_context=resource.metadata_json.get("exam", prior.get("exam_context", "")))
    job.draft = {**resource.data, "metadata": metadata,
                 "questions": [{**q, "reviewed": False} for q in resource.data["questions"]]}
    job.draft.pop("notes", None)
    job.draft.pop("creation_sha256", None)
    job.settings = {"resource_origin": expected}
    session.commit()
    return job
