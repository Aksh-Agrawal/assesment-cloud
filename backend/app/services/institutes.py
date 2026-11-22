"""Central institute authorization. Personal student data is never a staff search surface."""

from fastapi import HTTPException
from sqlalchemy import select

from backend.app.db.models import (
    AssignmentRecipient,
    ContentVersion,
    Institute,
    InstituteAssignment,
    InstituteMembership,
    InstituteStaffMembership,
    QuestionPack,
    QuestionSet,
    StudyProfile,
)
from backend.app.services.pairing import _aware


def require_staff(session, user, institute_id, roles=("owner", "admin", "teacher")):
    row = session.scalar(
        select(InstituteStaffMembership)
        .join(Institute)
        .where(
            InstituteStaffMembership.institute_id == institute_id,
            InstituteStaffMembership.staff_user_id == user.id,
            InstituteStaffMembership.status == "active",
            Institute.status == "active",
        )
    )
    if row is None or row.role not in roles:
        raise HTTPException(404, "Institute unavailable")
    return row


def active_member(session, membership_id, institute_id=None):
    row = session.get(InstituteMembership, membership_id)
    if row is None or row.status != "active" or (institute_id and row.institute_id != institute_id):
        raise HTTPException(404, "Active membership not found")
    institute = session.get(Institute, row.institute_id)
    profile = session.get(StudyProfile, row.study_profile_id)
    if institute.status != "active" or profile.status != "active":
        raise HTTPException(404, "Active membership not found")
    return row


def work_query(profile_id):
    return (
        select(InstituteAssignment, InstituteMembership, QuestionPack, Institute)
        .join(AssignmentRecipient, AssignmentRecipient.assignment_id == InstituteAssignment.id)
        .join(InstituteMembership, InstituteMembership.id == AssignmentRecipient.membership_id)
        .join(Institute, Institute.id == InstituteAssignment.institute_id)
        .join(QuestionPack, QuestionPack.id == InstituteAssignment.pack_id)
        .join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
        .join(StudyProfile, StudyProfile.id == InstituteMembership.study_profile_id)
        .where(
            AssignmentRecipient.study_profile_id == profile_id,
            InstituteMembership.study_profile_id == profile_id,
            InstituteMembership.institute_id == InstituteAssignment.institute_id,
            InstituteMembership.status == "active",
            AssignmentRecipient.created_at >= InstituteMembership.joined_at,
            Institute.status == "active",
            StudyProfile.status == "active",
            InstituteAssignment.status == "active",
            InstituteAssignment.assignment_type == "online_assessment",
            QuestionSet.owner_account_id.is_(None),
        )
    )


def recipient(session, profile_id, assignment_id, now):
    row = session.execute(
        work_query(profile_id).where(InstituteAssignment.id == assignment_id)
    ).first()
    if row is None or _aware(row[0].available_from) > now:
        raise HTTPException(404, "Assignment unavailable")
    return row


def work_view(row):
    a, m, p, institute = row
    return dict(
        assignment_id=a.id,
        membership_id=m.id,
        institute_id=institute.id,
        institute_name=institute.name,
        study_profile_id=m.study_profile_id,
        title=a.title,
        instructions=a.instructions,
        available_from=_aware(a.available_from),
        due_at=_aware(a.due_at) if a.due_at else None,
        status=a.status,
        set_id=p.set_id,
        version=p.version,
        question_count=p.question_count,
        sha256=p.sha256,
        size_bytes=p.size_bytes,
        subject=p.subject,
        chapter=p.chapter,
        published_at=_aware(p.published_at),
    )


def published_pack(session, pack_id):
    row = session.scalar(
        select(QuestionPack)
        .join(ContentVersion, ContentVersion.pack_id == QuestionPack.id)
        .join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
        .where(
            QuestionSet.owner_account_id.is_(None),
            QuestionPack.id == pack_id,
            QuestionPack.is_active.is_(True),
            ContentVersion.state == "PUBLISHED",
        )
    )
    if row is None:
        raise HTTPException(404, "Published content not found")
    return row
