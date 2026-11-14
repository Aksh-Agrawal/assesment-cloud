"""Student-generated one-time link intents and device-authenticated claims."""

import secrets
from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from backend.app.api.dependencies import (
    AuthenticatedDevice,
    authenticate_device,
    authenticate_locked_device,
)
from backend.app.api.routes.student import DB, Student, owned
from backend.app.db.models import (
    AccountDeviceLink,
    Device,
    ProfileDeviceLink,
    ProfileLinkSession,
    StudentAccount,
    StudyProfile,
)
from backend.app.services.auth import token_hash
from backend.app.services.pairing import _aware
from backend.app.services.profile_links import link_error

router = APIRouter(tags=["profile linking"])
DeviceActor = Annotated[AuthenticatedDevice, Depends(authenticate_device)]
LockedDeviceActor = Annotated[AuthenticatedDevice, Depends(authenticate_locked_device)]
PREFIX = "/api/v1/student/profiles/{profile_id}"
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=32)
    local_profile_id: str = Field(min_length=1, max_length=255, pattern=r"\S")


class DeviceLinkInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    local_profile_id: str = Field(min_length=1, max_length=255)
    link_id: UUID


def session_view(row, now):
    status = "expired" if row.status == "pending" and _aware(row.expires_at) <= now else row.status
    return {"id": row.id, "status": status, "expires_at": _aware(row.expires_at)}


def link_view(session, row):
    profile = session.get(StudyProfile, row.study_profile_id)
    account = session.get(StudentAccount, row.student_account_id)
    device = session.get(Device, row.device_id)
    return {
        "link_id": row.id,
        "status": "linked" if row.status == "active" else "revoked",
        "student_account_id": row.student_account_id,
        "study_profile_id": row.study_profile_id,
        "study_profile_name": profile.name,
        "account_display_name": account.display_name,
        "local_profile_id": row.local_profile_id,
        "device_name": device.display_name or "Assessment Device",
        "device_id": str(device.device_id),
        "created_at": _aware(row.created_at),
        "revoked_at": _aware(row.revoked_at) if row.revoked_at else None,
    }


def revoke_explicitly(session, row, now):
    owner_id = session.scalar(select(AccountDeviceLink.id).where(
        AccountDeviceLink.device_id == row.device_id,
        AccountDeviceLink.account_id == row.student_account_id,
        AccountDeviceLink.status == "active",
    ))
    # A retry for an old link must leave any replacement untouched.
    if row.status == "active":
        row.status = "revoked"
        row.updated_at = row.revoked_at = now
        row.unlinked_account_link_id = owner_id
    session.commit()


@router.post(PREFIX + "/link-sessions", status_code=201)
def generate(profile_id: UUID, request: Request, session: DB, account: Student):
    profile = owned(session, account, profile_id)
    if profile.status != "active":
        link_error("LINK_PROFILE_CONFLICT")
    now = request.app.state.clock()
    # Supersede older pending codes for this profile without retaining raw codes.
    session.execute(
        update(ProfileLinkSession)
        .where(
            ProfileLinkSession.study_profile_id == profile.id,
            ProfileLinkSession.status == "pending",
        )
        .values(status="cancelled")
    )
    code = "".join(secrets.choice(ALPHABET) for _ in range(10))
    row = ProfileLinkSession(
        id=uuid4(),
        code_hash=token_hash(request, "profile-link:" + code),
        student_account_id=account.id,
        study_profile_id=profile.id,
        status="pending",
        created_at=now,
        expires_at=now
        + timedelta(seconds=max(1, min(request.app.state.settings.profile_link_ttl_seconds, 3600))),
    )
    session.add(row)
    session.commit()
    return {**session_view(row, now), "code": code}


@router.get(PREFIX + "/link-sessions/{session_id}")
def status(profile_id: UUID, session_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    row = session.scalar(
        select(ProfileLinkSession).where(
            ProfileLinkSession.id == session_id,
            ProfileLinkSession.study_profile_id == profile_id,
            ProfileLinkSession.student_account_id == account.id,
        )
    )
    if row is None:
        link_error("LINK_INVALID", 404)
    return session_view(row, request.app.state.clock())


@router.post(PREFIX + "/link-sessions/{session_id}/cancel")
def cancel(profile_id: UUID, session_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    row = session.scalar(
        select(ProfileLinkSession)
        .where(
            ProfileLinkSession.id == session_id,
            ProfileLinkSession.study_profile_id == profile_id,
            ProfileLinkSession.student_account_id == account.id,
        )
        .with_for_update()
    )
    if row is None:
        link_error("LINK_INVALID", 404)
    if row.status == "pending":
        row.status = "cancelled"
        session.commit()
    return session_view(row, request.app.state.clock())


@router.get(PREFIX + "/links")
def links(profile_id: UUID, session: DB, account: Student):
    owned(session, account, profile_id)
    return [
        link_view(session, row)
        for row in session.scalars(
            select(ProfileDeviceLink)
            .where(
                ProfileDeviceLink.study_profile_id == profile_id,
                ProfileDeviceLink.student_account_id == account.id,
            )
            .order_by(ProfileDeviceLink.created_at)
        )
    ]


@router.delete(PREFIX + "/links/{link_id}")
def revoke(profile_id: UUID, link_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    device_id = session.scalar(select(ProfileDeviceLink.device_id).where(
        ProfileDeviceLink.id == link_id, ProfileDeviceLink.study_profile_id == profile_id,
        ProfileDeviceLink.student_account_id == account.id,
    ))
    if device_id is None:
        link_error("LINK_INVALID", 404)
    session.scalar(select(Device.id).where(Device.id == device_id).with_for_update())
    row = session.scalar(
        select(ProfileDeviceLink)
        .where(
            ProfileDeviceLink.id == link_id,
            ProfileDeviceLink.study_profile_id == profile_id,
            ProfileDeviceLink.student_account_id == account.id,
        )
        .with_for_update()
    )
    if row is None:
        link_error("LINK_INVALID", 404)
    revoke_explicitly(session, row, request.app.state.clock())
    return link_view(session, row)


@router.post("/api/v1/profile-links/claim")
def claim(body: Claim, request: Request, session: DB, device: LockedDeviceActor):
    code = body.code.replace(" ", "").replace("-", "").upper()
    if len(code) != 10 or any(c not in ALPHABET for c in code):
        link_error("LINK_INVALID", 400)
    row = session.scalar(
        select(ProfileLinkSession)
        .where(ProfileLinkSession.code_hash == token_hash(request, "profile-link:" + code))
        .with_for_update()
    )
    if row is None:
        link_error("LINK_INVALID", 400)
    now = request.app.state.clock()
    if row.status != "pending":
        link_error("LINK_" + row.status.upper())
    if _aware(row.expires_at) <= now:
        row.status = "expired"
        session.commit()
        link_error("LINK_EXPIRED")
    profile = session.scalar(
        select(StudyProfile)
        .join(StudentAccount, StudentAccount.id == StudyProfile.account_id)
        .where(
            StudyProfile.id == row.study_profile_id,
            StudyProfile.account_id == row.student_account_id,
            StudyProfile.status == "active",
            StudentAccount.status == "active",
        )
        .with_for_update()
    )
    if profile is None:
        link_error("LINK_OWNERSHIP_MISMATCH", 403)
    owner = session.scalar(select(AccountDeviceLink).where(
        AccountDeviceLink.device_id == device.database_id, AccountDeviceLink.status == "active"))
    if ((owner and owner.account_id != profile.account_id)
            or (body.local_profile_id.startswith("cloud-")
                and body.local_profile_id != "cloud-" + str(profile.id))):
        link_error("LINK_OWNERSHIP_MISMATCH", 403)
    previous = list(
        session.scalars(
            select(ProfileDeviceLink).where(
                ProfileDeviceLink.device_id == device.database_id,
                ProfileDeviceLink.local_profile_id == body.local_profile_id,
            )
        )
    )
    if any(p.status == "active" or p.study_profile_id != profile.id for p in previous):
        link_error("LINK_PROFILE_CONFLICT")
    if session.scalar(select(ProfileDeviceLink.id).where(
        ProfileDeviceLink.device_id == device.database_id,
        ProfileDeviceLink.study_profile_id == profile.id,
        ProfileDeviceLink.status == "active",
    ).limit(1)) is not None:
        link_error("LINK_PROFILE_CONFLICT")
    if owner and not previous and session.scalar(select(ProfileDeviceLink.id).where(
        ProfileDeviceLink.device_id == device.database_id,
        ProfileDeviceLink.study_profile_id == profile.id,
        ProfileDeviceLink.unlinked_account_link_id == owner.id,
    ).limit(1)) is not None:
        link_error("LINK_PROFILE_CONFLICT")
    # CAS supplies single-use semantics on SQLite too; insertion and consume commit together.
    won = session.execute(
        update(ProfileLinkSession)
        .where(
            ProfileLinkSession.id == row.id,
            ProfileLinkSession.status == "pending",
            ProfileLinkSession.expires_at > now,
        )
        .values(
            status="consumed",
            consumed_at=now,
            device_id=device.database_id,
            local_profile_id=body.local_profile_id,
        )
        .returning(ProfileLinkSession.id)
        .execution_options(synchronize_session=False)
    ).scalar_one_or_none()
    if won is None:
        session.rollback()
        link_error("LINK_CONSUMED")
    link = ProfileDeviceLink(
        id=uuid4(),
        student_account_id=row.student_account_id,
        study_profile_id=profile.id,
        device_id=device.database_id,
        local_profile_id=body.local_profile_id,
        status="active",
        created_at=now,
        updated_at=now,
    )
    session.add(link)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        link_error("LINK_PROFILE_CONFLICT")
    return link_view(session, link)


@router.get("/api/v1/profile-links/current")
def current(local_profile_id: str, session: DB, device: DeviceActor):
    owner_id = session.scalar(select(AccountDeviceLink.account_id).where(
        AccountDeviceLink.device_id == device.database_id, AccountDeviceLink.status == "active",
    ))
    query = select(ProfileDeviceLink).where(
        ProfileDeviceLink.device_id == device.database_id,
        ProfileDeviceLink.local_profile_id == local_profile_id,
    )
    if owner_id is not None:
        query = query.where(ProfileDeviceLink.student_account_id == owner_id)
    row = session.scalar(
        query.order_by((ProfileDeviceLink.status == "active").desc(),
                  ProfileDeviceLink.created_at.desc(), ProfileDeviceLink.id.desc())
    )
    return link_view(session, row) if row else {"status": "unlinked"}


@router.post("/api/v1/profile-links/unlink")
def device_unlink(body: DeviceLinkInput, request: Request, session: DB, device: LockedDeviceActor):
    row = session.scalar(
        select(ProfileDeviceLink)
        .where(
            ProfileDeviceLink.id == body.link_id,
            ProfileDeviceLink.device_id == device.database_id,
            ProfileDeviceLink.local_profile_id == body.local_profile_id,
        )
        .with_for_update()
    )
    if row is None:
        link_error("LINK_OWNERSHIP_MISMATCH", 403)
    owner_id = session.scalar(select(AccountDeviceLink.account_id).where(
        AccountDeviceLink.device_id == device.database_id, AccountDeviceLink.status == "active",
    ))
    if owner_id is not None and owner_id != row.student_account_id:
        link_error("LINK_OWNERSHIP_MISMATCH", 403)
    revoke_explicitly(session, row, request.app.state.clock())
    return link_view(session, row)
