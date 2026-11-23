"""Independent student library and authenticated linked-profile downloads."""

import json
from pathlib import Path as FilePath
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from backend.app.api.dependencies import AuthenticatedDevice, authenticate_device
from backend.app.api.routes.admin import User, required
from backend.app.api.routes.student import DB, Student, owned
from backend.app.db.models import (
    ContentVersion,
    LibrarySelection,
    ProfileContentDelivery,
    ProfileDeviceLink,
    QuestionPack,
    QuestionSet,
    SavedLibraryItem,
    StudentAccount,
    StudentLibraryPublication,
    StudyProfile,
)
from backend.app.services.library import (
    delivery_for_pack,
    discoverable,
    eligible_deliveries,
    iat_pack,
    jee_pack,
    latest,
    latest_packs,
    pack_view,
    selection_for,
    selection_view,
)
from backend.app.services.profile_links import require_device_profile_link
from backend.app.services.recovery import recovery_analytics_view, recovery_concepts
from shared.hashing import sha256_bytes

router = APIRouter(tags=["student library"])
DeviceActor = Annotated[AuthenticatedDevice, Depends(authenticate_device)]
PREFIX = "/api/v1/student/profiles/{profile_id}/library"
MAX_DEVICE_ATTEMPT_DETAIL_BYTES = 2 * 1024 * 1024


class PublicationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


@router.put("/api/v1/admin/content/versions/{version_id}/student-library")
def publish_to_library(
    version_id: int, body: PublicationInput, request: Request, session: DB, user: User
):
    version = required(session, ContentVersion, version_id)
    if version.state != "PUBLISHED" or version.pack_id is None:
        raise HTTPException(409, "Only published versions can be exposed in the student library")
    row = session.get(StudentLibraryPublication, version.pack_id)
    if row is None:
        row = StudentLibraryPublication(
            pack_id=version.pack_id, enabled=body.enabled, updated_at=request.app.state.clock()
        )
        session.add(row)
    else:
        row.enabled = body.enabled
        row.updated_at = request.app.state.clock()
    session.commit()
    return {"enabled": row.enabled}


@router.get("/api/v1/student/library")
def browse(
    session: DB, account: Student, profile_id: UUID | None = None,
    subject: str | None = Query(default=None, max_length=200),
    chapter: str | None = Query(default=None, max_length=200),
    search: str = Query(default="", max_length=200),
    selected: bool | None = None, saved: bool | None = None,
    category: Literal["general", "iat"] | None = None,
    exam: Literal["JEE Main", "IAT", "Other"] | None = None,
    source: Literal["My upload", "Sample", "Published question bank"] | None = None,
    collection: bool = False,
    sort: Literal["grouped", "alphabetical", "recent", "questions"] = "grouped",
    offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100),
):
    from backend.app.services.library_catalog import catalog_query, catalog_view, ordering

    if profile_id is not None:
        owned(session, account, profile_id)
    elif selected is not None:
        raise HTTPException(422, "Choose a study profile to filter selections")
    query = catalog_query(account.id, profile_id, exam=exam, subject=subject, chapter=chapter,
                          search=search, selected=selected, saved=saved, source=source, collection=collection)
    # Keep the historical category contract for existing clients; the new UI uses exam.
    if category is not None:
        legacy_iat = QuestionSet.owner_account_id.is_(None) & iat_pack(QuestionPack.set_id, QuestionPack.title)
        query = query.where(legacy_iat if category == "iat" else ~legacy_iat)
    rows = session.execute(query.order_by(*ordering(sort, account.id, collection=collection)).offset(offset).limit(limit + 1)).all()
    return {"items": [catalog_view(row) for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/api/v1/student/library/facets")
def catalog_facets(
    session: DB, account: Student,
    profile_id: UUID | None = None,
    exam: Literal["JEE Main", "IAT", "Other"] | None = None,
    subject: str | None = Query(default=None, max_length=200),
    search: str = Query(default="", max_length=200),
    selected: bool | None = None, saved: bool | None = None,
    source: Literal["My upload", "Sample", "Published question bank"] | None = None,
    collection: bool = False,
    offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=100),
):
    from sqlalchemy import func

    from backend.app.services.library_catalog import catalog_query, taxonomy

    if profile_id is not None:
        owned(session, account, profile_id)
    elif selected is not None:
        raise HTTPException(422, "Choose a study profile to filter selections")
    e, s, source_field = taxonomy()
    query = catalog_query(account.id, profile_id, exam=exam, subject=subject, search=search,
                          selected=selected, saved=saved, source=source, collection=collection)
    query = query.with_only_columns(e.label("exam"), s.label("subject"), QuestionPack.chapter,
        source_field.label("source"), func.count().label("sets"), func.sum(QuestionPack.question_count).label("questions"))
    rows = session.execute(query.group_by(e, s, QuestionPack.chapter, source_field)
        .order_by(e, s, QuestionPack.chapter, source_field).offset(offset).limit(limit + 1)).mappings().all()
    return {"items": [dict(row) for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/api/v1/student/library/streams/neet")
def neet_preview(_account: Student):
    content_dir = FilePath(__file__).resolve().parents[4] / "content"
    questions = []
    for number in range(1, 5):
        content = json.loads((content_dir / f"sample_set_{number}.json").read_text(encoding="utf-8"))
        questions.extend(question["question_text"] for question in content["questions"])
    return {"questions": list(dict.fromkeys(questions))}


@router.put("/api/v1/student/collection/{set_id}")
def save_to_collection(set_id: str, request: Request, session: DB, account: Student):
    if latest(session, set_id, account.id) is None:
        raise HTTPException(404, "Library item not found")
    session.get(StudentAccount, account.id, with_for_update=True)
    row = session.get(SavedLibraryItem, (account.id, set_id))
    now = request.app.state.clock()
    if row is None:
        session.add(SavedLibraryItem(account_id=account.id, set_id=set_id, status="saved",
                                   created_at=now, updated_at=now))
    else:
        row.status, row.updated_at = "saved", now
    session.commit()
    return {"set_id": set_id, "saved": True}


@router.delete("/api/v1/student/collection/{set_id}")
def unsave_from_collection(set_id: str, request: Request, session: DB, account: Student):
    row = session.get(SavedLibraryItem, (account.id, set_id), with_for_update=True)
    if row:
        row.status, row.updated_at = "removed", request.app.state.clock()
        session.commit()
    return {"set_id": set_id, "saved": False}


@router.get("/api/v1/student/library/{set_id}/versions")
def versions(set_id: str, session: DB, account: Student):
    rows = session.scalars(
        discoverable(account.id).where(QuestionPack.set_id == set_id).order_by(QuestionPack.version.desc())
    ).all()
    if not rows:
        raise HTTPException(404, "Library item not found")
    return [pack_view(p) for p in rows]


@router.get("/api/v1/student/library/{set_id}")
def detail(set_id: str, session: DB, account: Student, profile_id: UUID | None = None):
    from collections import Counter

    from backend.app.services.library_catalog import catalog_query, catalog_view

    if profile_id is not None:
        owned(session, account, profile_id)
    row = session.execute(catalog_query(account.id, profile_id).where(QuestionPack.set_id == set_id)).first()
    if row is None:
        raise HTTPException(404, "Library item not found")
    # Decode one authorized current version only on demand. Never return questions/answers.
    data = session.scalar(select(ContentVersion.data).where(ContentVersion.pack_id == row[0].id))
    content = json.loads(data)
    topics = Counter(q.get("topic") for q in content["questions"] if q.get("topic"))
    difficulties = Counter(str(q["difficulty"]) for q in content["questions"] if q.get("difficulty") is not None)
    return {**catalog_view(row), "marking": content["set"].get("marking"),
            "topics": dict(topics), "difficulties": dict(difficulties),
            "can_edit": row.source == "My upload", "pi_compatible": row[0].schema_version <= 2,
            "published_at": row[0].published_at}


class SelectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    set_id: str = Field(min_length=1, max_length=100)


@router.get(PREFIX)
def selected_content(profile_id: UUID, session: DB, account: Student):
    owned(session, account, profile_id)
    rows = session.scalars(
        select(LibrarySelection)
        .where(
            LibrarySelection.study_profile_id == profile_id,
            LibrarySelection.student_account_id == account.id,
            LibrarySelection.status == "active",
        )
        .order_by(LibrarySelection.created_at)
    )
    active = list(rows)
    from backend.app.services.library import selection_views

    pending = select(ProfileContentDelivery.selection_id).where(
        ProfileContentDelivery.operation == "remove", ProfileContentDelivery.status != "removed")
    removed = session.scalars(select(LibrarySelection).where(
        LibrarySelection.study_profile_id == profile_id, LibrarySelection.student_account_id == account.id,
        LibrarySelection.status == "removed", LibrarySelection.id.in_(pending)))
    active.extend(removed)
    return selection_views(session, active)


@router.post(PREFIX, status_code=201)
def add(profile_id: UUID, body: SelectInput, request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    session.refresh(profile, with_for_update=True)
    if profile.status != "active":
        raise HTTPException(409, "Archived profile cannot select content")
    if latest(session, body.set_id, account.id) is None:
        raise HTTPException(404, "Library item not found")
    row = select_content(session, profile, body.set_id, request.app.state.clock())
    session.commit()
    return selection_view(session, row)


def select_content(session, profile, set_id, now, *, link_id=None):
    row = session.scalar(
        select(LibrarySelection)
        .where(
            LibrarySelection.study_profile_id == profile.id, LibrarySelection.set_id == set_id
        )
        .with_for_update()
    )
    if row is None:
        row = LibrarySelection(
            id=uuid4(),
            student_account_id=profile.account_id,
            study_profile_id=profile.id,
            set_id=set_id,
            version_policy="latest_available",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        from backend.app.services.device_operations import request_present
        request_present(session, row, now, link_id=link_id)
    return row


@router.delete(PREFIX + "/{selection_id}")
def remove(profile_id: UUID, selection_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    row = selection_for(session, account, profile_id, selection_id)
    from backend.app.services.device_operations import request_removal
    request_removal(session, row, request.app.state.clock())
    session.commit()
    return selection_view(session, row)



class SendInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    link_id: UUID


@router.post(PREFIX + "/{selection_id}/deliveries", status_code=201)
def send(
    profile_id: UUID,
    selection_id: UUID,
    body: SendInput,
    request: Request,
    session: DB,
    account: Student,
):
    profile = owned(session, account, profile_id)
    row = selection_for(session, account, profile_id, selection_id)
    link = session.scalar(
        select(ProfileDeviceLink)
        .where(
            ProfileDeviceLink.id == body.link_id,
            ProfileDeviceLink.student_account_id == account.id,
            ProfileDeviceLink.study_profile_id == profile.id,
            ProfileDeviceLink.status == "active",
        )
    )
    if link is None:
        raise HTTPException(404, "Linked profile not found")
    if row.status != "active" or profile.status != "active" or latest(session, row.set_id, account.id) is None:
        raise HTTPException(409, "Selection is unavailable")
    queue_install(session, row, link, request.app.state.clock())
    session.commit()
    return selection_view(session, row)


def queue_install(session, row, link, now):
    delivery = session.scalar(
        select(ProfileContentDelivery).where(
            ProfileContentDelivery.selection_id == row.id, ProfileContentDelivery.link_id == link.id
        ).with_for_update()
    )
    if delivery is None:
        delivery = ProfileContentDelivery(
            id=uuid4(),
            selection_id=row.id,
            link_id=link.id,
            status="queued",
            created_at=now,
            updated_at=now,
        )
        session.add(delivery)
    elif delivery.operation == "remove" or delivery.status in {"failed", "removed"}:
        from backend.app.services.device_operations import restart_install
        restart_install(delivery, now)


@router.post("/api/v1/student/profiles/{profile_id}/analytics/recovery/{concept_id}/send-to-pi", status_code=201)
def send_recovery(profile_id: UUID, concept_id: str, request: Request, session: DB, account: Student,
                  stage: str | None = Query(default=None, pattern=r"^[a-f0-9]{64}$")):
    from backend.app.api.routes.uploads import save_pack
    from backend.app.services.jee_learning import annotations, enrich_snapshot

    profile = owned(session, account, profile_id)
    if stage is None:
        raise HTTPException(409, "Recovery questions are included in regular practice.")
    session.execute(update(StudyProfile).where(StudyProfile.id == profile.id)
                    .values(updated_at=StudyProfile.updated_at))
    session.refresh(profile)
    link = session.scalar(select(ProfileDeviceLink).where(
        ProfileDeviceLink.study_profile_id == profile.id,
        ProfileDeviceLink.student_account_id == account.id,
        ProfileDeviceLink.status == "active",
    ).order_by(ProfileDeviceLink.created_at.desc()).limit(1))
    if profile.status != "active" or link is None:
        raise HTTPException(409, "Connect this study profile to a Raspberry Pi first.")
    now = request.app.state.clock()
    concept = recovery_concepts(session, account, profile, now, storage=request.app.state.storage).get(concept_id)
    if not concept or not concept.candidate or concept.check_stage(concept_id) != stage:
        raise HTTPException(409, "A fresh recovery question is not available yet.")
    pack_id, question_id = concept.candidate
    if not isinstance(pack_id, int):
        raise HTTPException(409, "This archive question is available for browser practice.")
    data = session.scalar(select(ContentVersion.data).where(ContentVersion.pack_id == pack_id))
    content = enrich_snapshot(json.loads(data), annotations(request.app.state.storage))
    content.pop("jee_labels", None)
    question = next(q for q in content["questions"] if q["id"] == question_id)
    set_id = concept.pi_pack_id(profile.id, concept_id)
    if session.get(QuestionSet, set_id) is None:
        content["set"].update(id=set_id, version=1, title=concept.check_title())
        content["questions"] = [dict(question, position=1)]
        save_pack(session, request.app.state.storage, content, now, owner_id=account.id)
    row = select_content(session, profile, set_id, now)
    queue_install(session, row, link, now)
    session.commit()
    return {"set_id": set_id, "status": "queued"}


def device_link(session, device, link_id, local_profile_id):
    link = session.get(ProfileDeviceLink, link_id)
    if link is None:
        raise HTTPException(403, {"code": "profile_not_available"})
    return require_device_profile_link(
        session, device, local_profile_id, link.study_profile_id, link_id
    )


@router.get("/api/v1/profile-content/{link_id}/question-banks")
def device_question_banks(
    link_id: UUID, session: DB, device: DeviceActor,
    local_profile_id: str = Query(min_length=1, max_length=255),
    subject: str = Query(default="", max_length=200),
    chapter: str = Query(default="", max_length=200),
    search: str = Query(default="", max_length=200),
    exam: Literal["", "jee", "iat"] = "",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=24, ge=1, le=100),
    pack_schema: int = Query(default=1, ge=1, le=2),
):
    device_link(session, device, link_id, local_profile_id)
    # An account ID would also include its private uploads. Self-service is
    # restricted to explicitly published, ownerless student question banks.
    query = latest_packs().where(QuestionPack.schema_version <= pack_schema)
    if exam == "jee":
        query = query.where(jee_pack(QuestionPack.set_id, QuestionPack.title, QuestionPack.subject))
    elif exam == "iat":
        query = query.where(iat_pack(QuestionPack.set_id, QuestionPack.title))
    if subject:
        query = query.where(QuestionPack.subject.icontains(subject, autoescape=True))
    if chapter:
        query = query.where(QuestionPack.chapter.icontains(chapter, autoescape=True))
    if search:
        query = query.where(
            QuestionPack.title.icontains(search, autoescape=True)
            | QuestionPack.subject.icontains(search, autoescape=True)
            | QuestionPack.chapter.icontains(search, autoescape=True)
        )
    rows = session.scalars(query.order_by(QuestionPack.subject, QuestionPack.chapter, QuestionPack.set_id)
                           .offset(offset).limit(limit + 1)).all()
    return {"schema_version": 1, "exam": exam, "packs": [pack_view(row) for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None}


class DeviceBankDownload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_profile_id: str = Field(min_length=1, max_length=255)
    set_id: str = Field(min_length=1, max_length=100)
    version: int = Field(ge=1)
    pack_schema: int = Field(default=1, ge=1, le=2)


@router.post("/api/v1/profile-content/{link_id}/question-banks/download")
def queue_device_bank(
    link_id: UUID, body: DeviceBankDownload, request: Request, session: DB, device: DeviceActor,
):
    link = device_link(session, device, link_id, body.local_profile_id)
    matching = session.scalar(discoverable().where(QuestionPack.set_id == body.set_id,
                                                  QuestionPack.version == body.version))
    if matching is None or matching.schema_version > body.pack_schema:
        raise HTTPException(404, "Question bank unavailable")
    current = latest(session, body.set_id)
    if current is None or current.id != matching.id:
        raise HTTPException(409, {"code": "operation_superseded"})
    profile = session.get(StudyProfile, link.study_profile_id)
    now = request.app.state.clock()
    selection = select_content(session, profile, matching.set_id, now, link_id=link.id)
    queue_install(session, selection, link, now)
    session.commit()
    return pack_view(matching)


@router.get("/api/v1/profile-content/{link_id}/analytics/checks")
def device_analytics_checks(link_id: UUID, local_profile_id: str, request: Request, session: DB,
                            device: DeviceActor):
    link = device_link(session, device, link_id, local_profile_id)
    account = session.get(StudentAccount, link.student_account_id)
    profile = session.get(StudyProfile, link.study_profile_id)
    view = recovery_analytics_view(session, account, profile, request.app.state.clock(), link_id=link.id, storage=request.app.state.storage)
    limit = 100
    return {
        "schema_version": 1, "study_profile_id": profile.id,
        "recovery": [{**item, "confidence_history": item["confidence_history"][-3:]}
                     for item in view["recovery"][:limit]],
        "retention": [{**item, "history": item["history"][-3:]} for item in view["retention"][:limit]],
        "limited": len(view["recovery"]) > limit or len(view["retention"]) > limit,
    }


@router.get("/api/v1/profile-content/{link_id}/history")
def device_history(
    link_id: UUID, local_profile_id: str, session: DB, device: DeviceActor,
    offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=100),
):
    """Completed summaries only, authorized by the same exact device/profile link."""
    from backend.app.db.models import Attempt, StudentAccount
    from backend.app.services.practice import history_views, owned_attempt_query

    link = device_link(session, device, link_id, local_profile_id)
    account = session.get(StudentAccount, link.student_account_id)
    rows = session.scalars(owned_attempt_query(account).where(
        Attempt.study_profile_id == link.study_profile_id
    ).order_by(Attempt.completed_at.desc(), Attempt.device_attempt_id.desc()).offset(offset).limit(limit + 1)).all()
    items = history_views(session, account, rows[:limit])
    for item in items:
        item["question_count"] = sum(item["result"].get(key, 0) for key in ("correct", "wrong", "skipped"))
    return {"items": items,
            "next_offset": offset + limit if len(rows) > limit else None}


@router.get("/api/v1/profile-content/{link_id}/history/{attempt_id}")
def device_history_detail(
    link_id: UUID, attempt_id: UUID, local_profile_id: str, session: DB, device: DeviceActor,
):
    """Return review evidence for one completed attempt on this exact active link.

    Attempt rows are only created after final submission. Draft PracticeSession rows
    are deliberately not addressable through this endpoint. Figure URLs are student
    session URLs, so omit them from the device contract instead of leaking unusable
    or differently-authorized links.
    """
    from backend.app.db.models import Attempt, StudentAccount
    from backend.app.services.practice import history_view, owned_attempt_query

    link = device_link(session, device, link_id, local_profile_id)
    account = session.get(StudentAccount, link.student_account_id)
    attempt = session.scalar(
        owned_attempt_query(account).where(
            Attempt.study_profile_id == link.study_profile_id,
            Attempt.device_attempt_id == attempt_id,
        )
    )
    if attempt is None:
        # Same response for a foreign profile, missing UUID, or unowned legacy row.
        raise HTTPException(404, "Completed attempt not found")

    evidence = history_view(session, attempt, detail=True)
    for response in evidence.get("review", []):
        response.pop("figure_url", None)
        response.pop("solution_figure_url", None)
    evidence["review_available"] = bool(evidence.get("review"))
    if len(json.dumps(evidence, default=str, separators=(",", ":")).encode("utf-8")) > MAX_DEVICE_ATTEMPT_DETAIL_BYTES:
        raise HTTPException(413, "Completed-attempt review is too large to deliver to this device")
    return evidence


@router.get("/api/v1/profile-content/{link_id}/catalog")
def profile_catalog(
    link_id: UUID,
    local_profile_id: str,
    session: DB,
    device: DeviceActor,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
    pack_schema: int = Query(default=1, ge=1, le=2),
):
    link = device_link(session, device, link_id, local_profile_id)
    selected_sets = eligible_deliveries(link).with_only_columns(LibrarySelection.set_id)
    rows = session.scalars(
        latest_packs(link.student_account_id)
        .where(QuestionPack.set_id.in_(selected_sets), QuestionPack.schema_version <= pack_schema)
        .order_by(QuestionPack.set_id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "schema_version": 1,
        "packs": [{**pack_view(row), "delivery_id": delivery_for_pack(session, link, row.set_id, row.version)[0].id,
                   "delivery_revision": delivery_for_pack(session, link, row.set_id, row.version)[0].revision}
                  for row in rows[:limit]],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


@router.get("/api/v1/profile-content/{link_id}/packs/{set_id}/{version}")
def profile_download(
    link_id: UUID,
    set_id: str,
    version: int,
    local_profile_id: str,
    request: Request,
    session: DB,
    device: DeviceActor,
    pack_schema: int = Query(default=1, ge=1, le=2),
):
    link = device_link(session, device, link_id, local_profile_id)
    _, pack = delivery_for_pack(session, link, set_id, version)
    if pack.schema_version > pack_schema:
        raise HTTPException(404, "Pack unavailable")
    try:
        data = request.app.state.storage.get(pack.storage_path)
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(404, "Pack unavailable") from error
    return Response(
        data,
        media_type="application/json",
        headers={"X-Content-SHA256": pack.sha256, "ETag": f'"sha256:{pack.sha256}"'},
    )


@router.get("/api/v1/profile-content/{link_id}/packs/{set_id}/{version}/figures/{digest}")
def profile_figure(
    link_id: UUID,
    set_id: str,
    version: int,
    digest: Annotated[str, Path(pattern=r"^[0-9a-f]{64}$")],
    local_profile_id: str,
    request: Request,
    session: DB,
    device: DeviceActor,
):
    link = device_link(session, device, link_id, local_profile_id)
    _, pack = delivery_for_pack(session, link, set_id, version)
    data = session.scalar(select(ContentVersion.data).where(ContentVersion.pack_id == pack.id))
    reference = f"media/{digest}.png"
    if not data or not any(
        reference in (q.get("media_ref"), q.get("solution_ref")) for q in json.loads(data)["questions"]
    ):
        raise HTTPException(404, "Figure unavailable")
    try:
        image = request.app.state.storage.get(f"figure-{digest}.png")
    except FileNotFoundError:
        raise HTTPException(404, "Figure unavailable") from None
    if (len(image) > 5_000_000 or not image.startswith(b"\x89PNG\r\n\x1a\n")
            or sha256_bytes(image) != digest):
        raise HTTPException(404, "Figure unavailable")
    return Response(image, media_type="image/png", headers={"X-Content-SHA256": digest})


class Acknowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_profile_id: str = Field(min_length=1, max_length=255)
    set_id: str = Field(min_length=1, max_length=100)
    version: int = Field(ge=1)
    revision: int | None = Field(default=None, ge=1)
    operation_id: UUID | None = None
    status: Literal["device_seen", "downloading", "downloaded", "installed", "failed"]


@router.post("/api/v1/profile-content/{link_id}/status")
def acknowledge(
    link_id: UUID, body: Acknowledge, request: Request, session: DB, device: DeviceActor
):
    link = device_link(session, device, link_id, body.local_profile_id)
    delivery, pack = delivery_for_pack(session, link, body.set_id, body.version)
    # Serialize retry/late acknowledgements and reject an older version's progress.
    session.refresh(delivery, with_for_update=True)
    if ((body.revision is None and delivery.revision > 1)
            or (body.revision is not None and body.revision != delivery.revision)
            or (body.operation_id is not None and body.operation_id != delivery.id)):
        raise HTTPException(409, {"code": "operation_superseded", "message": "Refresh device content intent"})
    if delivery.operation != "install" or delivery.status == "removed":
        raise HTTPException(409, "Selection was removed. Refresh the Library.")
    current = latest(session, body.set_id, link.student_account_id)
    if current is None or current.id != pack.id:
        raise HTTPException(409, "Content has changed. Refresh the Library and try again.")
    order = {"queued": 0, "device_seen": 1, "downloading": 2, "downloaded": 3, "installed": 4}
    previous = delivery.status if delivery.acknowledged_pack_id == pack.id else "queued"
    # A late failure/receipt cannot replace a durable installation acknowledgement.
    if previous != "installed" and (
        body.status == "failed" or previous == "failed"
        or order.get(body.status, -1) >= order.get(previous, -1)
    ):
        delivery.status, delivery.updated_at = body.status, request.app.state.clock()
        delivery.acknowledged_pack_id = pack.id
        if body.status == "device_seen":
            delivery.device_seen_at = request.app.state.clock()
        if body.status == "installed":
            delivery.completed_at = request.app.state.clock()
    session.commit()
    return {"status": delivery.status}


@router.get("/api/v1/profile-content/{link_id}/operations")
def pending_operations(link_id: UUID, local_profile_id: str, session: DB, device: DeviceActor,
                       pack_schema: int = Query(default=1, ge=1, le=2)):
    import hashlib

    link = device_link(session, device, link_id, local_profile_id)
    rows = session.execute(select(ProfileContentDelivery, LibrarySelection).join(
        LibrarySelection, LibrarySelection.id == ProfileContentDelivery.selection_id).where(
        ProfileContentDelivery.link_id == link.id,
        LibrarySelection.student_account_id == link.student_account_id,
        LibrarySelection.study_profile_id == link.study_profile_id)).all()
    removals = [{"id": str(d.id), "revision": d.revision, "set_id": s.set_id,
                 "status": d.status} for d, s in rows if d.operation == "remove" and d.status != "removed"]
    packs = session.scalars(latest_packs(link.student_account_id).where(
        QuestionPack.set_id.in_([s.set_id for d, s in rows if s.status == "active" and d.operation == "install"]),
        QuestionPack.schema_version <= pack_schema)).all()
    current_ids = {p.set_id: p.id for p in packs}
    token = hashlib.sha256(json.dumps({"packs": sorted((p.set_id, p.version, p.sha256) for p in packs),
        "intent": sorted((str(d.id), d.revision, d.operation) for d, _ in rows)}).encode()).hexdigest()
    return {"snapshot_token": token, "removals": removals,
            "installations": [{"set_id": s.set_id, "status": d.status if d.acknowledged_pack_id == current_ids.get(s.set_id) else "queued",
                               "id": str(d.id), "revision": d.revision, "desired": "present",
                               "acknowledged_pack_id": d.acknowledged_pack_id}
                              for d, s in rows if s.status == "active" and d.operation == "install"
                              and s.set_id in current_ids]}


class RemovalProgress(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_profile_id: str = Field(min_length=1, max_length=255)
    revision: int = Field(ge=1)
    status: Literal["device_seen", "removing", "removed", "failed"]
    error_code: Literal["LOCAL_RECONCILIATION_FAILED"] | None = None


@router.post("/api/v1/profile-content/{link_id}/operations/{operation_id}/status")
def removal_progress(link_id: UUID, operation_id: UUID, body: RemovalProgress,
                     request: Request, session: DB, device: DeviceActor):
    link = device_link(session, device, link_id, body.local_profile_id)
    delivery = session.scalar(select(ProfileContentDelivery).where(
        ProfileContentDelivery.id == operation_id, ProfileContentDelivery.link_id == link.id))
    if delivery is None:
        raise HTTPException(404, "Operation not found")
    selection = session.scalar(select(LibrarySelection).where(
        LibrarySelection.id == delivery.selection_id,
        LibrarySelection.study_profile_id == link.study_profile_id,
        LibrarySelection.student_account_id == link.student_account_id,
    ).with_for_update())
    if selection is None:
        raise HTTPException(404, "Operation not found")
    session.refresh(delivery, with_for_update=True)
    # A Pi can reselect a pack for its own link while another Pi is still removing it.
    if delivery.operation != "remove" or delivery.revision != body.revision:
        raise HTTPException(409, {"code": "operation_superseded", "message": "Operation has changed"})
    order = {"removal_requested": 0, "device_seen": 1, "removing": 2, "removed": 3}
    if delivery.status != "removed" and (body.status == "failed" or delivery.status == "failed"
            or order.get(body.status, -1) >= order.get(delivery.status, -1)):
        delivery.status = body.status
        delivery.updated_at = request.app.state.clock()
        delivery.error_code = body.error_code if body.status == "failed" else None
        if body.status == "device_seen":
            delivery.device_seen_at = delivery.updated_at
        if body.status == "removed":
            delivery.completed_at = delivery.updated_at
    session.commit()
    return {"status": delivery.status}


@router.get(PREFIX + "/operations")
def operation_status(profile_id: UUID, session: DB, account: Student,
                     ids: str = Query(max_length=4000)):
    owned(session, account, profile_id)
    try:
        requested = {UUID(value) for value in ids.split(",") if value}
    except ValueError:
        raise HTTPException(422, "Invalid selection IDs") from None
    if len(requested) > 100:
        raise HTTPException(422, "Too many selection IDs")
    rows = session.scalars(select(LibrarySelection).where(
        LibrarySelection.id.in_(requested), LibrarySelection.study_profile_id == profile_id,
        LibrarySelection.student_account_id == account.id))
    return [selection_view(session, row) for row in rows]


@router.post(PREFIX + "/{selection_id}/retry-removal")
def retry_removal(profile_id: UUID, selection_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    row = selection_for(session, account, profile_id, selection_id)
    for d in session.scalars(select(ProfileContentDelivery).where(
            ProfileContentDelivery.selection_id == row.id, ProfileContentDelivery.operation == "remove",
            ProfileContentDelivery.status == "failed").with_for_update()):
        d.status, d.error_code, d.updated_at = "removal_requested", None, request.app.state.clock()
    session.commit()
    return selection_view(session, row)
