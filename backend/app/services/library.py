"""Student discovery is opt-in; selections and delivery are not staff assignments."""

import json

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select

from backend.app.db.models import (
    ContentVersion,
    LibrarySelection,
    ProfileContentDelivery,
    QuestionPack,
    QuestionSet,
    StudentLibraryPublication,
)
from backend.app.services.jee_scope import chapter_branch
from backend.app.services.pairing import _aware

JEE_MAIN_INDEX_KEY = "jee-main-index.json"


def jee_main_catalog(storage):
    try:
        return json.loads(storage.get(JEE_MAIN_INDEX_KEY))
    except FileNotFoundError:
        return {"chapters": [], "total": 0}


def discoverable(account_id=None):
    return (
        select(QuestionPack)
        .outerjoin(StudentLibraryPublication, StudentLibraryPublication.pack_id == QuestionPack.id)
        .join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
        .join(ContentVersion, ContentVersion.pack_id == QuestionPack.id)
        .where(
            QuestionPack.is_active.is_(True),
            QuestionSet.archived.is_(False),
            or_(and_(QuestionSet.owner_account_id.is_(None), StudentLibraryPublication.enabled.is_(True)),
                QuestionSet.owner_account_id == account_id if account_id is not None else False),
            ContentVersion.state == "PUBLISHED",
        )
    )


def latest_packs(account_id=None):
    available = discoverable(account_id).subquery()
    versions = (
        select(available.c.set_id, func.max(available.c.version).label("version"))
        .group_by(available.c.set_id)
        .subquery()
    )
    return select(QuestionPack).join(
        versions,
        (QuestionPack.set_id == versions.c.set_id) & (QuestionPack.version == versions.c.version),
    )


def iat_pack(set_id, title):
    return or_(set_id.startswith("iat-"), title.ilike("IAT %"))


def jee_pack(set_id, title, subject):
    return or_(
        set_id.istartswith("jee-"),
        set_id.istartswith("iit-jee-"),
        *(field.istartswith(prefix) for field in (title, subject) for prefix in ("JEE ", "IIT JEE ", "IIT-JEE ")),
    )


def published_profile_streams(session, storage):
    library = latest_packs().subquery()
    rows = session.execute(
        select(library.c.set_id, library.c.title, library.c.subject).where(
            or_(
                iat_pack(library.c.set_id, library.c.title),
                library.c.set_id.startswith("jee-main-"),
                library.c.title.ilike("JEE Main %"),
                library.c.subject.ilike("JEE Main %"),
            )
        )
    )
    streams = set()
    for set_id, title, subject in rows:
        if set_id.startswith("iat-") or title.casefold().startswith("iat "):
            streams.add("IAT")
        if (set_id.startswith("jee-main-") or title.casefold().startswith("jee main ")
                or subject.casefold().startswith("jee main ")):
            streams.add("JEE Main")
    if "JEE Main" not in streams:
        archive = jee_main_catalog(storage)
        if archive.get("total", 0) > 0 and archive.get("chapters"):
            streams.add("JEE Main")
    return sorted(streams)


def latest(session, set_id, account_id=None):
    return session.scalar(
        discoverable(account_id)
        .where(QuestionPack.set_id == set_id)
        .order_by(QuestionPack.version.desc())
        .limit(1)
    )


def pack_view(row):
    return {
        "available": row.set_id.startswith("jee-main-") and bool(chapter_branch({"subject": row.subject, "title": row.chapter})),
        "set_id": row.set_id,
        "version": row.version,
        "title": row.title,
        "subject": row.subject,
        "chapter": row.chapter,
        "question_count": row.question_count,
        "size_bytes": row.size_bytes,
        "sha256": row.sha256,
        "published_at": _aware(row.published_at),
    }


def selection_for(session, account, profile_id, selection_id):
    row = session.scalar(
        select(LibrarySelection)
        .where(
            LibrarySelection.id == selection_id,
            LibrarySelection.student_account_id == account.id,
            LibrarySelection.study_profile_id == profile_id,
        )
        .with_for_update()
    )
    if row is None:
        raise HTTPException(404, "Selection not found")
    return row


def eligible_deliveries(link):
    return (
        select(ProfileContentDelivery, LibrarySelection)
        .join(LibrarySelection, LibrarySelection.id == ProfileContentDelivery.selection_id)
        .where(
            ProfileContentDelivery.link_id == link.id,
            ProfileContentDelivery.status != "removed",
            ProfileContentDelivery.operation == "install",
            LibrarySelection.status == "active",
            LibrarySelection.study_profile_id == link.study_profile_id,
            LibrarySelection.student_account_id == link.student_account_id,
        )
    )


def delivery_for_pack(session, link, set_id, version):
    row = session.execute(
        eligible_deliveries(link).where(LibrarySelection.set_id == set_id)
    ).first()
    pack = session.scalar(
        discoverable(link.student_account_id).where(QuestionPack.set_id == set_id, QuestionPack.version == version)
    )
    if row is None or pack is None:
        raise HTTPException(404, "Eligible pack not found")
    # Serialize with user intent changes in the same selection -> delivery order.
    selection = session.scalar(select(LibrarySelection).where(
        LibrarySelection.id == row[1].id).with_for_update().execution_options(populate_existing=True))
    session.refresh(row[0], with_for_update=True)
    if selection.status != "active" or row[0].operation != "install":
        raise HTTPException(409, {"code": "operation_superseded"})
    return row[0], pack


def selection_views(session, rows):
    """Batch practice metadata and recipients; query count does not grow per card."""
    if not rows:
        return []
    from backend.app.db.models import Device, ProfileDeviceLink

    set_ids = {r.set_id for r in rows}
    packs_with_owners = list(session.execute(
        latest_packs(rows[0].student_account_id).where(QuestionPack.set_id.in_(set_ids))
        .join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
        .add_columns(QuestionSet.owner_account_id)))
    available = {p.set_id: p for p, _owner in packs_with_owners}
    private_sets = {p.set_id for p, owner in packs_with_owners if owner is not None}
    missing = set_ids - available.keys()
    fallback = {}
    if missing:
        versions = select(QuestionPack.set_id, func.max(QuestionPack.version).label("version")).where(
            QuestionPack.set_id.in_(missing)).group_by(QuestionPack.set_id).subquery()
        fallback = {p.set_id: p for p in session.scalars(select(QuestionPack).join(versions,
            (QuestionPack.set_id == versions.c.set_id) & (QuestionPack.version == versions.c.version)))}
    recipients = {}
    devices = {}
    for delivery, link, device in session.execute(select(ProfileContentDelivery, ProfileDeviceLink, Device)
        .join(ProfileDeviceLink, ProfileDeviceLink.id == ProfileContentDelivery.link_id)
        .outerjoin(Device, Device.id == ProfileDeviceLink.device_id)
        .where(ProfileContentDelivery.selection_id.in_([r.id for r in rows]))):
        recipients.setdefault(delivery.selection_id, []).append((delivery, link))
        devices[link.device_id] = device
    return [selection_view(session, row, cache=(available, fallback, recipients, devices, private_sets)) for row in rows]


def selection_view(session, row, *, cache=None):
    pack = cache[0].get(row.set_id) if cache else latest(session, row.set_id, row.student_account_id)
    available = pack is not None
    if not available and cache:
        pack = cache[1].get(row.set_id)
    elif pack is None:
        pack = session.scalar(select(QuestionPack).where(QuestionPack.set_id == row.set_id).order_by(QuestionPack.version.desc()).limit(1))
    private = row.set_id in cache[4] if cache else bool(
        session.scalar(select(QuestionSet.owner_account_id).where(QuestionSet.set_id == row.set_id)))
    deliveries = []
    from backend.app.db.models import Device, ProfileDeviceLink

    candidates = cache[2].get(row.id, []) if cache else session.execute(
        select(ProfileContentDelivery, ProfileDeviceLink)
        .join(ProfileDeviceLink, ProfileDeviceLink.id == ProfileContentDelivery.link_id)
        .where(
            ProfileContentDelivery.selection_id == row.id,
            ProfileDeviceLink.study_profile_id == row.study_profile_id,
            ProfileDeviceLink.student_account_id == row.student_account_id,
        )
    ).all()
    # Historical/relinked recipients never create duplicate blocks for one device.
    recipients = {}
    for delivery, link in candidates:
        if link.study_profile_id != row.study_profile_id or link.student_account_id != row.student_account_id:
            continue
        previous = recipients.get(link.device_id)
        rank = (link.status == "active", delivery.revision, _aware(delivery.updated_at))
        if previous is None or rank > previous[0]:
            recipients[link.device_id] = (rank, delivery, link)
    for _, delivery, link in recipients.values():
        state = (
            delivery.status
            if delivery.operation == "remove"
            else "revoked"
            if link.status != "active"
            else "unavailable"
            if not available
            else "queued"
            if delivery.status in {"device_seen", "downloading", "downloaded", "installed"}
            and delivery.acknowledged_pack_id != pack.id
            else delivery.status
        )
        device = cache[3].get(link.device_id) if cache else session.get(Device, link.device_id)
        deliveries.append({"last_seen_at": _aware(device.last_heartbeat_at) if device and device.last_heartbeat_at else None,
                           "device_id": str(device.device_id) if device else None,
                           "id": delivery.id, "link_id": link.id, "status": state,
                           "updated_at": _aware(delivery.updated_at), "operation": delivery.operation,
                           "revision": delivery.revision, "error_code": delivery.error_code,
                           "device_seen_at": delivery.device_seen_at, "completed_at": delivery.completed_at,
                           "update_available": bool(pack and delivery.acknowledged_pack_id
                                                    and delivery.acknowledged_pack_id != pack.id)})
    return {
        "id": row.id,
        "study_profile_id": row.study_profile_id,
        "set_id": row.set_id,
        "status": row.status,
        "updated_at": _aware(row.updated_at),
        "version_policy": row.version_policy,
        "pack": {**pack_view(pack), "origin": "student" if private else "official",
                 "available": private or pack_view(pack)["available"], "availability": "available" if available else "unavailable",
                 "web_practice": "available" if available else "unavailable"} if pack else None,
        "deliveries": deliveries,
    }
