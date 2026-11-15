"""Lifecycle helpers reuse the unique profile selection/device delivery record."""
from sqlalchemy import select

from backend.app.db.models import LibrarySelection, ProfileContentDelivery


def restart_install(delivery, now):
    """Supersede an old generation; never reuse its acknowledgements."""
    delivery.operation, delivery.status = "install", "queued"
    delivery.revision += 1
    delivery.updated_at = now
    delivery.device_seen_at = delivery.completed_at = None
    delivery.error_code = delivery.acknowledged_pack_id = None


def request_present(session, selection, now, *, link_id=None):
    selection.status, selection.updated_at = "active", now
    query = select(ProfileContentDelivery).where(ProfileContentDelivery.selection_id == selection.id)
    if link_id is not None:
        query = query.where(ProfileContentDelivery.link_id == link_id)
    for delivery in session.scalars(query.with_for_update()):
        if delivery.operation == "remove" or delivery.status == "removed":
            restart_install(delivery, now)


def request_removal(session, selection, now):
    selection.status, selection.updated_at = "removed", now
    for delivery in session.scalars(select(ProfileContentDelivery).where(
            ProfileContentDelivery.selection_id == selection.id).with_for_update()):
        if delivery.operation == "remove" and delivery.status != "installed":
            continue  # Repeated browser clicks never recreate or rewind a job.
        if delivery.status == "removed":
            continue
        delivery.operation = "remove"
        delivery.revision += 1
        delivery.status = "removal_requested"
        delivery.updated_at = now
        delivery.device_seen_at = delivery.completed_at = None
        delivery.error_code = None


def pending_removal(session, selection_id):
    return session.scalar(select(ProfileContentDelivery.id).where(
        ProfileContentDelivery.selection_id == selection_id,
        ProfileContentDelivery.operation == "remove",
        ProfileContentDelivery.status != "removed").limit(1)) is not None


def archive_selections(session, account_id, set_id, now):
    for selection in session.scalars(select(LibrarySelection).where(
            LibrarySelection.student_account_id == account_id,
            LibrarySelection.set_id == set_id).with_for_update()):
        request_removal(session, selection, now)
