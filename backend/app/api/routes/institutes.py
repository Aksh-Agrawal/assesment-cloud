"""Staff organization scope and explicit student consent; separate from platform operations."""

import secrets
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, update

from backend.app.api.routes.admin import DB, Admin, User
from backend.app.api.routes.library import DeviceActor, device_link
from backend.app.api.routes.student import Student, owned
from backend.app.db.models import (
    AdminUser,
    AssignmentRecipient,
    Attempt,
    ContentVersion,
    Institute,
    InstituteAssignment,
    InstituteGroup,
    InstituteGroupMember,
    InstituteInvitation,
    InstituteMembership,
    InstituteStaffMembership,
    QuestionPack,
    QuestionSet,
    StudentAccount,
    StudyProfile,
)
from backend.app.services.institute_analytics import (
    institute_analytics as build_institute_analytics,
)
from backend.app.services.institutes import (
    active_member,
    published_pack,
    recipient,
    require_staff,
    work_query,
    work_view,
)
from backend.app.services.pairing import _aware, hash_secret
from backend.app.services.practice import history_view

router = APIRouter(tags=["institutes"])
STAFF = "/api/v1/admin/institutes"
STUDENT = "/api/v1/student"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Name(Input):
    name: str = Field(min_length=1, max_length=200)


@router.post(STAFF, status_code=201)
def create_institute(body: Name, request: Request, session: DB, user: Admin):
    now = request.app.state.clock()
    row = Institute(id=uuid4(), name=body.name, status="active", created_at=now, updated_at=now)
    session.add(row)
    session.flush()
    session.add(
        InstituteStaffMembership(
            id=uuid4(),
            institute_id=row.id,
            staff_user_id=user.id,
            role="owner",
            status="active",
            created_at=now,
        )
    )
    session.commit()
    return {"id": row.id, "name": row.name}


@router.get(STAFF)
def institutes(session: DB, user: User):
    return [
        {"id": i.id, "name": i.name, "role": m.role}
        for i, m in session.execute(
            select(Institute, InstituteStaffMembership)
            .join(InstituteStaffMembership)
            .where(
                InstituteStaffMembership.staff_user_id == user.id,
                InstituteStaffMembership.status == "active",
                Institute.status == "active",
            )
        )
    ]


class StaffInput(Input):
    email: str = Field(min_length=3, max_length=255)
    role: Literal["admin", "teacher"] = "teacher"


@router.post(STAFF + "/{institute_id}/staff", status_code=201)
def add_staff(institute_id: UUID, body: StaffInput, request: Request, session: DB, user: User):
    require_staff(session, user, institute_id, ("owner", "admin"))
    staff = session.scalar(
        select(AdminUser).where(
            AdminUser.email == body.email.lower().strip(), AdminUser.active.is_(True)
        )
    )
    if staff is None:
        raise HTTPException(404, "Staff account not found")
    row = session.scalar(
        select(InstituteStaffMembership).where(
            InstituteStaffMembership.institute_id == institute_id,
            InstituteStaffMembership.staff_user_id == staff.id,
        )
    )
    if row and row.role == "owner":
        raise HTTPException(409, "Owner cannot be changed here")
    if row:
        row.role, row.status = body.role, "active"
    else:
        row = InstituteStaffMembership(
            id=uuid4(),
            institute_id=institute_id,
            staff_user_id=staff.id,
            role=body.role,
            status="active",
            created_at=request.app.state.clock(),
        )
        session.add(row)
    session.commit()
    return {"id": row.id, "email": staff.email, "role": row.role}


@router.delete(STAFF + "/{institute_id}/staff/{staff_id}")
def remove_staff(institute_id: UUID, staff_id: UUID, session: DB, user: User):
    require_staff(session, user, institute_id, ("owner", "admin"))
    row = session.get(InstituteStaffMembership, staff_id)
    if not row or row.institute_id != institute_id or row.role == "owner":
        raise HTTPException(404, "Staff membership unavailable")
    row.status = "revoked"
    session.commit()
    return {"status": row.status}


@router.get(STAFF + "/{institute_id}/members")
def members(institute_id: UUID, session: DB, user: User):
    require_staff(session, user, institute_id)
    return [
        {
            "id": m.id,
            "profile_name": p.name,
            "exam_context": p.exam_context,
            "status": m.status,
            "joined_at": m.joined_at,
        }
        for m, p in session.execute(
            select(InstituteMembership, StudyProfile)
            .join(StudyProfile, StudyProfile.id == InstituteMembership.study_profile_id)
            .where(
                InstituteMembership.institute_id == institute_id,
                InstituteMembership.status == "active",
            )
        )
    ]


class Invite(Input):
    email: str = Field(min_length=3, max_length=255)
    profile_name: str = Field(min_length=1, max_length=200)


@router.post(STAFF + "/{institute_id}/invitations", status_code=201)
def invite(institute_id: UUID, body: Invite, request: Request, session: DB, user: User):
    require_staff(session, user, institute_id)
    # Exact student-supplied account + profile label, no global profile discovery endpoint.
    profiles = session.scalars(
        select(StudyProfile)
        .join(StudentAccount)
        .where(
            StudentAccount.email == body.email.lower().strip(),
            StudentAccount.status == "active",
            StudyProfile.name == body.profile_name,
            StudyProfile.status == "active",
        )
    ).all()
    if len(profiles) != 1:
        raise HTTPException(
            404, "Invitation target unavailable; ask the student for their exact profile name"
        )
    p = profiles[0]
    m = session.scalar(
        select(InstituteMembership)
        .where(
            InstituteMembership.institute_id == institute_id,
            InstituteMembership.study_profile_id == p.id,
        )
        .with_for_update()
    )
    if m and m.status == "active":
        raise HTTPException(409, "Membership already active")
    now = request.app.state.clock()
    if m is None:
        m = InstituteMembership(
            id=uuid4(),
            institute_id=institute_id,
            student_account_id=p.account_id,
            study_profile_id=p.id,
            status="invited",
            created_at=now,
        )
        session.add(m)
        session.flush()
    else:
        m.status, m.left_at = "invited", None
    session.execute(
        update(InstituteInvitation)
        .where(InstituteInvitation.membership_id == m.id, InstituteInvitation.status == "pending")
        .values(status="cancelled")
    )
    code = "ENR-" + secrets.token_urlsafe(12)
    invitation = InstituteInvitation(
        id=uuid4(),
        membership_id=m.id,
        created_by_staff_id=user.id,
        code_hash=hash_secret(code),
        status="pending",
        created_at=now,
        expires_at=now + timedelta(hours=24),
    )
    session.add(invitation)
    session.commit()
    return {"id": invitation.id, "code": code, "expires_at": invitation.expires_at}


class Code(Input):
    code: str = Field(min_length=8, max_length=100)


def invitation_for(body, request, session, account):
    invitation = session.scalar(
        select(InstituteInvitation)
        .where(InstituteInvitation.code_hash == hash_secret(body.code))
        .with_for_update()
    )
    if (
        not invitation
        or invitation.status != "pending"
        or _aware(invitation.expires_at) <= request.app.state.clock()
    ):
        raise HTTPException(404, "Invitation unavailable or expired")
    m = session.get(InstituteMembership, invitation.membership_id)
    if m.student_account_id != account.id or m.status != "invited":
        raise HTTPException(404, "Invitation unavailable or expired")
    p = owned(session, account, m.study_profile_id)
    i = session.get(Institute, m.institute_id)
    if p.status != "active" or i.status != "active":
        raise HTTPException(404, "Invitation unavailable or expired")
    return invitation, m, p, i


@router.post(STUDENT + "/institute-invitations/preview")
def preview(body: Code, request: Request, session: DB, account: Student):
    invitation, m, p, i = invitation_for(body, request, session, account)
    return {
        "institute_name": i.name,
        "profile_name": p.name,
        "study_profile_id": p.id,
        "expires_at": invitation.expires_at,
        "request": "Join this institute for assigned work and assignment result sharing",
    }


@router.post(STUDENT + "/institute-invitations/accept")
def accept(body: Code, request: Request, session: DB, account: Student):
    invitation, m, p, i = invitation_for(body, request, session, account)
    now = request.app.state.clock()
    changed = session.execute(
        update(InstituteInvitation)
        .where(InstituteInvitation.id == invitation.id, InstituteInvitation.status == "pending")
        .values(status="consumed", consumed_at=now)
    )
    if changed.rowcount != 1:
        raise HTTPException(409, "Invitation already used")
    m.status, m.joined_at, m.left_at = "active", now, None
    session.commit()
    return {
        "membership_id": m.id,
        "institute_name": i.name,
        "study_profile_id": p.id,
        "status": m.status,
    }


@router.post(STUDENT + "/institute-invitations/reject")
def reject(body: Code, request: Request, session: DB, account: Student):
    invitation, m, _, _ = invitation_for(body, request, session, account)
    invitation.status, m.status, m.left_at = "rejected", "left", request.app.state.clock()
    session.commit()
    return {"status": "rejected"}


@router.get(STUDENT + "/institutes")
def student_institutes(session: DB, account: Student):
    return [
        {
            "id": m.id,
            "institute_name": i.name,
            "study_profile_id": m.study_profile_id,
            "status": m.status,
        }
        for m, i in session.execute(
            select(InstituteMembership, Institute)
            .join(Institute)
            .where(InstituteMembership.student_account_id == account.id)
        )
    ]


@router.delete(STUDENT + "/institutes/{membership_id}")
def leave(membership_id: UUID, request: Request, session: DB, account: Student):
    m = session.get(InstituteMembership, membership_id)
    if not m or m.student_account_id != account.id:
        raise HTTPException(404, "Membership not found")
    m.status, m.left_at = "left", request.app.state.clock()
    session.execute(
        update(InstituteInvitation)
        .where(InstituteInvitation.membership_id == m.id, InstituteInvitation.status == "pending")
        .values(status="cancelled")
    )
    session.commit()
    return {"status": "left"}


@router.delete(STAFF + "/{institute_id}/members/{membership_id}")
def revoke(institute_id: UUID, membership_id: UUID, request: Request, session: DB, user: User):
    require_staff(session, user, institute_id)
    m = active_member(session, membership_id, institute_id)
    m.status, m.left_at = "revoked", request.app.state.clock()
    session.commit()
    return {"status": "revoked"}


@router.get(STAFF + "/{institute_id}/groups")
def groups(institute_id: UUID, session: DB, user: User):
    require_staff(session, user, institute_id)
    return [
        {
            "id": g.id,
            "name": g.name,
            "members": list(
                session.scalars(
                    select(InstituteGroupMember.membership_id).where(
                        InstituteGroupMember.group_id == g.id
                    )
                )
            ),
        }
        for g in session.scalars(
            select(InstituteGroup).where(InstituteGroup.institute_id == institute_id)
        )
    ]


@router.post(STAFF + "/{institute_id}/groups", status_code=201)
def create_group(institute_id: UUID, body: Name, request: Request, session: DB, user: User):
    require_staff(session, user, institute_id)
    row = InstituteGroup(
        id=uuid4(),
        institute_id=institute_id,
        name=body.name,
        status="active",
        created_at=request.app.state.clock(),
    )
    session.add(row)
    session.commit()
    return {"id": row.id, "name": row.name}


class GroupMember(Input):
    membership_id: UUID


@router.post(STAFF + "/{institute_id}/groups/{group_id}/members")
def group_member(institute_id: UUID, group_id: UUID, body: GroupMember, session: DB, user: User):
    require_staff(session, user, institute_id)
    group = session.get(InstituteGroup, group_id)
    if not group or group.institute_id != institute_id or group.status != "active":
        raise HTTPException(404, "Group not found")
    m = active_member(session, body.membership_id, institute_id)
    if not session.get(InstituteGroupMember, (group_id, m.id)):
        session.add(InstituteGroupMember(group_id=group_id, membership_id=m.id))
    session.commit()
    return {"status": "added"}


class AssignmentInput(Input):
    pack_id: int | None = None
    assignment_type: Literal["online_assessment", "file_submission", "written_response", "resource_task"] = "online_assessment"
    asset_ids: list[UUID] = Field(default_factory=list, max_length=10)
    publish: bool = True
    accept_late: bool = True
    max_score: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    subject: str = Field(default="", max_length=64)
    title: str = Field(min_length=1, max_length=200)
    instructions: str = Field(default="", max_length=4000)
    available_from: datetime | None = None
    due_at: datetime | None = None
    membership_ids: list[UUID] = Field(default_factory=list, max_length=1000)
    group_ids: list[UUID] = Field(default_factory=list, max_length=100)

    @field_validator("available_from", "due_at")
    @classmethod
    def aware(cls, value):
        if value is not None and value.utcoffset() is None:
            raise ValueError("Include timezone")
        return value


@router.get(STAFF + "/{institute_id}/content")
def content(institute_id: UUID, session: DB, user: User):
    require_staff(session, user, institute_id)
    return [
        {"id": p.id, "title": p.title, "version": p.version}
        for p in session.scalars(
            select(QuestionPack)
            .join(ContentVersion, ContentVersion.pack_id == QuestionPack.id)
            .join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
            .where(ContentVersion.state == "PUBLISHED", QuestionPack.is_active.is_(True), QuestionSet.owner_account_id.is_(None))
        )
    ]


@router.post(STAFF + "/{institute_id}/assignments", status_code=201)
def assignment(
    institute_id: UUID, body: AssignmentInput, request: Request, session: DB, user: User
):
    require_staff(session, user, institute_id)
    pack = None
    if body.assignment_type == "online_assessment":
        if body.pack_id is None:
            raise HTTPException(422, "Choose published content for an online assessment")
        pack = published_pack(session, body.pack_id)
        if body.max_score is not None:
            raise HTTPException(422, "Online assessment scoring uses the existing question pack")
    elif body.pack_id is not None:
        raise HTTPException(422, "File and written assignments do not use question packs")
    from backend.app.db.models import AssignmentAttachment
    from backend.app.services.learning_resources import source_for

    assets = [source_for(session, aid, staff_id=user.id) for aid in set(body.asset_ids)]
    if sum(a.byte_size for a in assets) > 20 * 1024 * 1024:
        raise HTTPException(413, "Use assignment attachments totaling 20 MB or less")
    ids = set(body.membership_ids)
    for gid in set(body.group_ids):
        group = session.get(InstituteGroup, gid)
        if not group or group.institute_id != institute_id or group.status != "active":
            raise HTTPException(404, "Group not found")
        ids.update(
            session.scalars(
                select(InstituteGroupMember.membership_id).where(
                    InstituteGroupMember.group_id == gid
                )
            )
        )
    if not ids or len(ids) > 1000:
        raise HTTPException(422, "Choose between 1 and 1000 active recipients")
    members = [active_member(session, mid, institute_id) for mid in ids]
    now = request.app.state.clock()
    available = body.available_from or now
    if body.due_at and body.due_at < available:
        raise HTTPException(422, "Due date precedes availability")
    row = InstituteAssignment(
        id=uuid4(),
        institute_id=institute_id,
        created_by_staff_id=user.id,
        pack_id=pack.id if pack else None,
        assignment_type=body.assignment_type,
        accept_late=True if pack else body.accept_late,
        max_score=body.max_score,
        subject=body.subject,
        title=body.title,
        instructions=body.instructions,
        available_from=available,
        due_at=body.due_at,
        status="active" if body.publish else "draft",
        created_at=now,
    )
    session.add(row)
    session.flush()
    session.add_all([AssignmentAttachment(assignment_id=row.id, asset_id=a.id) for a in assets])
    session.add_all(
        [
            AssignmentRecipient(
                assignment_id=row.id,
                membership_id=m.id,
                study_profile_id=m.study_profile_id,
                created_at=now,
            )
            for m in members
        ]
    )
    session.commit()
    return {"id": row.id, "title": row.title, "version": pack.version if pack else None,
            "assignment_type": row.assignment_type, "recipients": len(members)}


@router.get(STAFF + "/{institute_id}/assignments")
def assignments(institute_id: UUID, session: DB, user: User):
    require_staff(session, user, institute_id)
    return [
        {"id": a.id, "title": a.title, "status": a.status, "due_at": a.due_at, "assignment_type": a.assignment_type}
        for a in session.scalars(
            select(InstituteAssignment).where(InstituteAssignment.institute_id == institute_id)
        )
    ]


def scoped_assignment(session, user, institute_id, assignment_id):
    require_staff(session, user, institute_id)
    row = session.get(InstituteAssignment, assignment_id)
    if not row or row.institute_id != institute_id:
        raise HTTPException(404, "Assignment not found")
    return row


@router.get(STAFF + "/{institute_id}/assignments/{assignment_id}/results")
def results(institute_id: UUID, assignment_id: UUID, session: DB, user: User):
    scoped_assignment(session, user, institute_id, assignment_id)
    items = []
    for r, m, p in session.execute(
        select(AssignmentRecipient, InstituteMembership, StudyProfile)
        .join(InstituteMembership, InstituteMembership.id == AssignmentRecipient.membership_id)
        .join(StudyProfile, StudyProfile.id == AssignmentRecipient.study_profile_id)
        .where(
            AssignmentRecipient.assignment_id == assignment_id,
            InstituteMembership.status == "active",
            AssignmentRecipient.created_at >= InstituteMembership.joined_at,
        )
    ):
        attempts = session.scalars(
            select(Attempt).where(
                Attempt.institute_assignment_id == assignment_id,
                Attempt.study_profile_id == r.study_profile_id,
                Attempt.ownership_state == "owned",
            )
        ).all()
        items.append(
            {
                "membership_id": m.id,
                "profile_name": p.name,
                "status": "completed" if attempts else "pending",
                "attempts": [history_view(session, a) for a in attempts],
            }
        )
    return items


@router.get(STAFF + "/{institute_id}/assignments/{assignment_id}/results/{attempt_id}")
def result(institute_id: UUID, assignment_id: UUID, attempt_id: UUID, session: DB, user: User):
    scoped_assignment(session, user, institute_id, assignment_id)
    a = session.scalar(
        select(Attempt).where(
            Attempt.device_attempt_id == attempt_id,
            Attempt.institute_assignment_id == assignment_id,
            Attempt.ownership_state == "owned",
        )
    )
    if a is None:
        raise HTTPException(404, "Result not found")
    recipient(
        session,
        a.study_profile_id,
        assignment_id,
        datetime.max.replace(tzinfo=_aware(a.completed_at).tzinfo),
    )
    return history_view(session, a, detail=True)


@router.get(STUDENT + "/profiles/{profile_id}/institute-work")
def work(profile_id: UUID, request: Request, session: DB, account: Student):
    owned(session, account, profile_id)
    items = []
    for row in session.execute(
        work_query(profile_id).order_by(InstituteAssignment.created_at.desc())
    ):
        if _aware(row[0].available_from) > request.app.state.clock():
            continue
        value = work_view(row)
        value["attempts"] = [
            str(a)
            for a in session.scalars(
                select(Attempt.device_attempt_id).where(
                    Attempt.institute_assignment_id == row[0].id,
                    Attempt.study_profile_id == profile_id,
                )
            )
        ]
        items.append(value)
    return items


@router.get("/api/v1/institute-content/{link_id}/catalog")
def device_catalog(
    link_id: UUID, local_profile_id: str, request: Request, session: DB, device: DeviceActor
):
    link = device_link(session, device, link_id, local_profile_id)
    rows = session.execute(work_query(link.study_profile_id)).all()
    if len(rows) > 1000:
        raise HTTPException(409, "Too many assignments; contact institute")
    return {
        "schema_version": 1,
        "packs": [
            {**work_view(row), "assignment_title": row[0].title, "title": row[2].title}
            for row in rows
            if _aware(row[0].available_from) <= request.app.state.clock()
        ],
    }


@router.get("/api/v1/institute-content/{link_id}/packs/{assignment_id}")
def download(
    link_id: UUID,
    assignment_id: UUID,
    local_profile_id: str,
    request: Request,
    session: DB,
    device: DeviceActor,
):
    link = device_link(session, device, link_id, local_profile_id)
    _, _, pack, _ = recipient(
        session, link.study_profile_id, assignment_id, request.app.state.clock()
    )
    try:
        data = request.app.state.storage.get(pack.storage_path)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "Content unavailable") from None
    return Response(data, media_type="application/json", headers={"X-Content-SHA256": pack.sha256})


@router.get(STAFF + "/{institute_id}/analytics")
def institute_analytics(institute_id: UUID, session: DB, user: User):
    require_staff(session, user, institute_id)
    return build_institute_analytics(session, institute_id)
