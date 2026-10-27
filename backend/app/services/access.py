from sqlalchemy import or_, select

from backend.app.db.models import Assignment


def assigned_pack_ids(device_id: int):
    return select(Assignment.pack_id).where(
        or_(Assignment.device_id.is_(None), Assignment.device_id == device_id)
    )
