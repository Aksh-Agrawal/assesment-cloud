from sqlalchemy import or_, select

from backend.app.db.models import Assignment, QuestionPack, QuestionSet


def assigned_pack_ids(device_id: int):
    return select(Assignment.pack_id).join(QuestionPack, QuestionPack.id == Assignment.pack_id).outerjoin(QuestionSet, QuestionSet.set_id == QuestionPack.set_id).where(
        QuestionSet.owner_account_id.is_(None),
        or_(Assignment.device_id.is_(None), Assignment.device_id == device_id)
    )
