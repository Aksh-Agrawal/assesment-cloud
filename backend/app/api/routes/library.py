"""Independent student library and authenticated linked-profile downloads."""

from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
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
    StudentLibraryPublication,
)
from backend.app.services.library import (
    delivery_for_pack,
    discoverable,
    eligible_deliveries,
    latest,
    latest_packs,
    pack_view,
    selection_for,
    selection_view,
)
from backend.app.services.profile_links import require_device_profile_link

router = APIRouter(tags=["student library"])
DeviceActor = Annotated[AuthenticatedDevice, Depends(authenticate_device)]
PREFIX = "/api/v1/student/profiles/{profile_id}/library"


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
    session: DB,
    account: Student,
    profile_id: UUID | None = None,
    subject: str | None = None,
    chapter: str | None = None,
    search: str = Query(default="", max_length=200),
    selected: bool | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
):
    query = latest_packs(account.id)
    if profile_id is not None:
        owned(session, account, profile_id)
    elif selected is not None:
        raise HTTPException(422, "Choose a study profile to filter selections")
    selections = {}
    if profile_id is not None:
        selections = {
            row.set_id: str(row.id)
            for row in session.scalars(
                select(LibrarySelection).where(
                    LibrarySelection.study_profile_id == profile_id,
                    LibrarySelection.student_account_id == account.id,
                    LibrarySelection.status == "active",
                )
            )
        }
    if subject:
        query = query.where(QuestionPack.subject == subject)
    if chapter:
        query = query.where(QuestionPack.chapter == chapter)
    if search:
        query = query.where(
            QuestionPack.title.ilike(
                "%" + search.replace("%", r"\%").replace("_", r"\_") + "%", escape="\\"
            )
        )
    if selected is not None:
        query = query.where(
            QuestionPack.set_id.in_(selections)
            if selected
            else ~QuestionPack.set_id.in_(selections)
        )
    rows = session.scalars(
        query.order_by(QuestionPack.subject, QuestionPack.set_id).offset(offset).limit(limit + 1)
    ).all()
    return {
        "items": [
            {
                **pack_view(p),
                "selection_id": selections.get(p.set_id),
                "availability": "available",
                "platforms": ["pi", "web"],
                "web_practice": "available",
            }
            for p in rows[:limit]
        ],
        "next_offset": offset + limit if len(rows) > limit else None,
    }


@router.get("/api/v1/student/library/{set_id}/versions")
def versions(set_id: str, session: DB, account: Student):
    rows = session.scalars(
        discoverable(account.id).where(QuestionPack.set_id == set_id).order_by(QuestionPack.version.desc())
    ).all()
    if not rows:
        raise HTTPException(404, "Library item not found")
    return [pack_view(p) for p in rows]


@router.get("/api/v1/student/library/{set_id}")
def detail(set_id: str, session: DB, account: Student):
    row = latest(session, set_id, account.id)
    if row is None:
        raise HTTPException(404, "Library item not found")
    return {**pack_view(row), "platforms": ["pi", "web"], "web_practice": "available"}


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
    return [selection_view(session, row) for row in rows]


@router.post(PREFIX, status_code=201)
def add(profile_id: UUID, body: SelectInput, request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    if profile.status != "active":
        raise HTTPException(409, "Archived profile cannot select content")
    if latest(session, body.set_id, account.id) is None:
        raise HTTPException(404, "Library item not found")
    row = session.scalar(
        select(LibrarySelection)
        .where(
            LibrarySelection.study_profile_id == profile.id, LibrarySelection.set_id == body.set_id
        )
        .with_for_update()
    )
    now = request.app.state.clock()
    if row is None:
        row = LibrarySelection(
            id=uuid4(),
            student_account_id=account.id,
            study_profile_id=profile.id,
            set_id=body.set_id,
            version_policy="latest_available",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        row.status, row.updated_at = "active", now
    session.commit()
    return selection_view(session, row)


@router.delete(PREFIX + "/{selection_id}")
def remove(profile_id: UUID, selection_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    row = selection_for(session, account, profile_id, selection_id)
    row.status, row.updated_at = "removed", request.app.state.clock()
    session.execute(
        update(ProfileContentDelivery)
        .where(ProfileContentDelivery.selection_id == row.id)
        .values(status="removed", updated_at=row.updated_at)
    )
    session.commit()
    return {"status": "removed"}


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
        .with_for_update()
    )
    if link is None:
        raise HTTPException(404, "Linked profile not found")
    if row.status != "active" or profile.status != "active" or latest(session, row.set_id, account.id) is None:
        raise HTTPException(409, "Selection is unavailable")
    delivery = session.scalar(
        select(ProfileContentDelivery).where(
            ProfileContentDelivery.selection_id == row.id, ProfileContentDelivery.link_id == link.id
        ).with_for_update()
    )
    now = request.app.state.clock()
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
    elif delivery.status in {"failed", "removed"}:
        delivery.status, delivery.updated_at = "queued", now
        delivery.acknowledged_pack_id = None
    session.commit()
    return selection_view(session, row)


def device_link(session, device, link_id, local_profile_id):
    link = session.get(ProfileDeviceLink, link_id)
    if link is None:
        raise HTTPException(403, "Profile content authorization required")
    return require_device_profile_link(
        session, device, local_profile_id, link.study_profile_id, link_id
    )


@router.get("/api/v1/profile-content/{link_id}/catalog")
def profile_catalog(
    link_id: UUID,
    local_profile_id: str,
    session: DB,
    device: DeviceActor,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=100),
):
    link = device_link(session, device, link_id, local_profile_id)
    selected_sets = eligible_deliveries(link).with_only_columns(LibrarySelection.set_id)
    rows = session.scalars(
        latest_packs(link.student_account_id)
        .where(QuestionPack.set_id.in_(selected_sets))
        .order_by(QuestionPack.set_id)
        .offset(offset)
        .limit(limit + 1)
    ).all()
    return {
        "schema_version": 1,
        "packs": [pack_view(row) for row in rows[:limit]],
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
):
    link = device_link(session, device, link_id, local_profile_id)
    _, pack = delivery_for_pack(session, link, set_id, version)
    try:
        data = request.app.state.storage.get(pack.storage_path)
    except (ValueError, FileNotFoundError) as error:
        raise HTTPException(404, "Pack unavailable") from error
    return Response(
        data,
        media_type="application/json",
        headers={"X-Content-SHA256": pack.sha256, "ETag": f'"sha256:{pack.sha256}"'},
    )


class Acknowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_profile_id: str = Field(min_length=1, max_length=255)
    set_id: str = Field(min_length=1, max_length=100)
    version: int = Field(ge=1)
    status: Literal["device_seen", "downloading", "downloaded", "installed", "failed"]


@router.post("/api/v1/profile-content/{link_id}/status")
def acknowledge(
    link_id: UUID, body: Acknowledge, request: Request, session: DB, device: DeviceActor
):
    link = device_link(session, device, link_id, body.local_profile_id)
    delivery, pack = delivery_for_pack(session, link, body.set_id, body.version)
    # Serialize retry/late acknowledgements and reject an older version's progress.
    session.refresh(delivery, with_for_update=True)
    if delivery.status == "removed":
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
    session.commit()
    return {"status": delivery.status}
