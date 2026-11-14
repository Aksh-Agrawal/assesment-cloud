"""Student self-service ownership and device-authorized profile synchronization."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update

from backend.app.api.dependencies import (
    AuthenticatedDevice,
    authenticate_locked_device,
    bearer,
    verified_device_credential,
)
from backend.app.api.routes.student import DB, NewProfile, Student, create_profile, profile_view
from backend.app.db.models import (
    AccountDeviceLink,
    Device,
    DeviceCredential,
    PairingSession,
    ProfileContentDelivery,
    ProfileDeviceLink,
    StudentAccount,
    StudyProfile,
)
from backend.app.services.pairing import _aware, hash_secret

router = APIRouter(tags=["account devices"])
DeviceActor = Annotated[AuthenticatedDevice, Depends(authenticate_locked_device)]


class Code(BaseModel):
    code: str = Field(min_length=1, max_length=32)


def pending(session, code, now):
    row = session.scalar(
        select(PairingSession).execution_options(populate_existing=True)
        .where(PairingSession.code_hash == hash_secret(code.replace("-", "").strip()))
    )
    if row is None:
        raise HTTPException(404, "Pairing code not found")
    if row.status not in {"pending"}:
        raise HTTPException(409, "This code has already been used.")
    if _aware(row.expires_at) <= now:
        raise HTTPException(410, "Pairing code expired. Generate a new code on your Raspberry Pi.")
    return row


def ensure_free(session, account, device_id):
    device = session.scalar(select(Device).where(Device.id == device_id).with_for_update())
    # Serialize against legacy profile-link claims as well as account pairing.
    session.scalar(select(StudentAccount).where(StudentAccount.id == account.id).with_for_update())
    owner = session.scalar(
        select(AccountDeviceLink).where(
            AccountDeviceLink.device_id == device_id, AccountDeviceLink.status == "active"
        )
    )
    foreign = session.scalar(
        select(ProfileDeviceLink.id).where(
            ProfileDeviceLink.device_id == device_id,
            ProfileDeviceLink.status == "active",
            ProfileDeviceLink.student_account_id != account.id,
        )
    )
    if foreign or (owner and owner.account_id != account.id):
        raise HTTPException(
            409, "This device is already connected to another account. Disconnect it first."
        )
    primary = session.scalar(
        select(AccountDeviceLink).where(
            AccountDeviceLink.account_id == account.id, AccountDeviceLink.status == "active"
        )
    )
    if primary and primary.device_id != device_id:
        raise HTTPException(
            409, "Disconnect your current Raspberry Pi before connecting another device."
        )
    return device, owner


@router.post("/api/v1/student/devices/preview")
def preview(body: Code, request: Request, session: DB, account: Student):
    row = pending(session, body.code, request.app.state.clock())
    device, _ = ensure_free(session, account, row.device_id)
    return {"device_name": device.display_name or "Assessment Pi"}


@router.post("/api/v1/student/devices/connect")
def connect(body: Code, request: Request, session: DB, account: Student):
    now = request.app.state.clock()
    row = pending(session, body.code, now)
    device, owner = ensure_free(session, account, row.device_id)
    row = pending(session, body.code, now)
    if owner is None:
        owner = AccountDeviceLink(
            id=uuid4(),
            account_id=account.id,
            device_id=device.id,
            status="active",
            created_at=now,
        )
        session.add(owner)
    row.status, row.approved_at = "approved", now
    sync_links(session, owner, account, device.id, now)
    session.commit()
    return {"status": "connected"}


def sync_links(session, owner, account, device_id, now):
    profiles = session.scalars(
        select(StudyProfile).where(
            StudyProfile.account_id == account.id, StudyProfile.status == "active"
        )
    ).all()
    active_ids = [profile.id for profile in profiles]
    session.execute(update(ProfileDeviceLink).where(
        ProfileDeviceLink.device_id == device_id,
        ProfileDeviceLink.student_account_id == account.id,
        ProfileDeviceLink.status == "active",
        ProfileDeviceLink.study_profile_id.not_in(active_ids),
    ).values(status="revoked", revoked_at=now, updated_at=now))
    links = {}
    previous_local_ids = {}
    suppressed = set()
    for row in session.scalars(select(ProfileDeviceLink).where(
        ProfileDeviceLink.device_id == device_id,
        ProfileDeviceLink.student_account_id == account.id,
        ProfileDeviceLink.study_profile_id.in_(active_ids),
    ).order_by(ProfileDeviceLink.created_at, ProfileDeviceLink.id).with_for_update()):
        previous_local_ids[row.study_profile_id] = row.local_profile_id
        if row.status == "active":
            links.setdefault(row.study_profile_id, []).append(row)
        elif row.unlinked_account_link_id == owner.id:
            suppressed.add(row.study_profile_id)
    result = []
    for profile in profiles:
        canonical_id = "cloud-" + str(profile.id)
        active = links.get(profile.id, [])
        link = next((row for row in active if row.local_profile_id == canonical_id),
                    active[0] if active else None)
        if link is None and profile.id in suppressed:
            continue
        if link is None:
            link = ProfileDeviceLink(
                id=uuid4(),
                student_account_id=account.id,
                study_profile_id=profile.id,
                device_id=device_id,
                local_profile_id=previous_local_ids.get(profile.id, canonical_id),
                status="active",
                created_at=now,
                updated_at=now,
            )
            session.add(link)
        for extra in active:
            if extra is not link:
                extra.status = "revoked"
                extra.updated_at = extra.revoked_at = now
        result.append({**profile_view(profile), "local_profile_id": link.local_profile_id, "link_id": link.id})
    return result


@router.get("/api/v1/student/devices")
def devices(request: Request, session: DB, account: Student):
    def connection_state(device):
        if device.status == "active":
            credential = session.scalar(select(DeviceCredential.id).where(
                DeviceCredential.device_id == device.id, DeviceCredential.status == "active").limit(1))
            if credential is not None:
                return "connected"
        approved = session.scalar(select(PairingSession.id).where(
            PairingSession.device_id == device.id, PairingSession.status == "approved",
            PairingSession.expires_at > request.app.state.clock()).limit(1))
        if approved is not None:
            return "pairing"
        return "revoked" if device.status == "revoked" else "verification_required"

    return [
        {
            "id": str(d.device_id),
            "name": d.display_name or "Assessment Pi",
            "status": d.status,
            "connection_state": connection_state(d),
            "online": bool(
                d.last_heartbeat_at
                and (request.app.state.clock() - _aware(d.last_heartbeat_at)).total_seconds() < 180
            ),
            "last_seen_at": d.last_seen_at,
            "software_version": d.software_version,
            "downloaded_sets": d.installed_pack_count,
            "pending_attempts": d.pending_attempt_count,
            "last_heartbeat_at": d.last_heartbeat_at,
            "sync_health": d.diagnostic_summary,
            "auto_sync_enabled": d.auto_sync_enabled,
            "pending_changes": session.scalar(select(func.count()).select_from(ProfileContentDelivery)
                .join(ProfileDeviceLink, ProfileDeviceLink.id == ProfileContentDelivery.link_id)
                .where(ProfileDeviceLink.device_id == d.id, ProfileDeviceLink.student_account_id == account.id,
                       ProfileContentDelivery.status.not_in(("installed", "removed")))),
        }
        for d in session.scalars(
            select(Device)
            .join(AccountDeviceLink, AccountDeviceLink.device_id == Device.id)
            .where(AccountDeviceLink.account_id == account.id, AccountDeviceLink.status == "active")
        )
    ]


def disconnect_owned(session, owner, now, *, credential_id=None):
    owner.status, owner.revoked_at = "revoked", now
    owner.disconnect_credential_id = credential_id or session.scalar(
        select(DeviceCredential.credential_id).where(
            DeviceCredential.device_id == owner.device_id, DeviceCredential.status == "active",
        ).order_by(DeviceCredential.created_at.desc()).limit(1)
    )
    session.execute(
        update(ProfileDeviceLink)
        .where(ProfileDeviceLink.device_id == owner.device_id,
               ProfileDeviceLink.student_account_id == owner.account_id,
               ProfileDeviceLink.status == "active")
        .values(status="revoked", revoked_at=now, updated_at=now)
    )
    session.execute(
        update(DeviceCredential)
        .where(DeviceCredential.device_id == owner.device_id, DeviceCredential.status == "active")
        .values(status="revoked", revoked_at=now)
    )
    session.execute(
        update(PairingSession).where(
            PairingSession.device_id == owner.device_id,
            PairingSession.status.in_(("pending", "approved")),
        ).values(status="expired")
    )
    session.commit()
    return {"status": "disconnected"}


@router.post("/api/v1/student/devices/disconnect")
def disconnect(request: Request, session: DB, account: Student):
    device_id = session.scalar(
        select(AccountDeviceLink.device_id)
        .where(AccountDeviceLink.account_id == account.id, AccountDeviceLink.status == "active")
    )
    if device_id is None:
        raise HTTPException(404, "No connected Raspberry Pi")
    session.scalar(select(Device.id).where(Device.id == device_id).with_for_update())
    owner = session.scalar(select(AccountDeviceLink).where(
        AccountDeviceLink.device_id == device_id, AccountDeviceLink.account_id == account.id,
        AccountDeviceLink.status == "active",
    ).with_for_update())
    if owner is None:
        raise HTTPException(404, "No connected Raspberry Pi")
    return disconnect_owned(session, owner, request.app.state.clock())


def device_owner(session, device):
    owner = session.scalar(
        select(AccountDeviceLink)
        .where(
            AccountDeviceLink.device_id == device.database_id, AccountDeviceLink.status == "active"
        )
        .with_for_update()
    )
    account = session.get(StudentAccount, owner.account_id) if owner else None
    if account is None or account.status != "active":
        raise HTTPException(403, "Connect this Raspberry Pi to your account in Account & Devices.")
    return owner, account


@router.get("/api/v1/device-account")
def device_account(request: Request, session: DB, device: DeviceActor):
    owner, account = device_owner(session, device)
    profiles = sync_links(session, owner, account, device.database_id, request.app.state.clock())
    count = len(
        session.scalars(select(StudyProfile.id).where(
            StudyProfile.account_id == account.id, StudyProfile.status == "active")).all()
    )
    session.commit()
    return {
        "account_id": account.id,
        "display_name": account.display_name,
        "profiles": profiles,
        "profile_count": count,
        "profile_limit": 3,
    }


@router.post("/api/v1/device-account/profiles", status_code=201)
def device_create(body: NewProfile, request: Request, session: DB, device: DeviceActor):
    _, account = device_owner(session, device)
    return create_profile(body, request, session, account)


@router.post("/api/v1/device-account/disconnect")
def device_disconnect(
    request: Request, session: DB,
    auth: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    account_id: UUID | None = None,
):
    credential, device = verified_device_credential(session, auth, lock_device=True)
    if credential.status != "active" or device.status != "active":
        receipt_query = select(AccountDeviceLink.id).where(
            AccountDeviceLink.device_id == device.id, AccountDeviceLink.status == "revoked",
            AccountDeviceLink.disconnect_credential_id == credential.credential_id,
        )
        if account_id is not None:
            receipt_query = receipt_query.where(AccountDeviceLink.account_id == account_id)
        if session.scalar(receipt_query) is not None:
            return {"status": "disconnected"}
        raise HTTPException(401, "Invalid device credential")
    owner = session.scalar(select(AccountDeviceLink).where(
        AccountDeviceLink.device_id == device.id, AccountDeviceLink.status == "active",
    ).with_for_update())
    if owner is None or (account_id is not None and owner.account_id != account_id):
        raise HTTPException(403, "The requested account is not connected to this device.")
    return disconnect_owned(session, owner, request.app.state.clock(),
                            credential_id=credential.credential_id)
