"""File/text assignment evidence is distinct from scored assessment Attempts."""

import hashlib
import json
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import case, exists, func, select, update
from sqlalchemy.orm import defer

from backend.app.db.models import (
    AssignmentAttachment,
    AssignmentFeedback,
    AssignmentRecipient,
    AssignmentSubmission,
    Attempt,
    Institute,
    InstituteAssignment,
    InstituteMembership,
    SourceAsset,
    StudentAccount,
    StudyProfile,
    SubmissionRevision,
    SubmissionRevisionAsset,
)
from backend.app.services.import_jobs import profile_for
from backend.app.services.institutes import require_staff
from backend.app.services.learning_resources import (
    asset_view,
    resource_for,
    resource_sources,
    source_for,
)
from backend.app.services.pairing import _aware


def recipient_query(profile_id=None):
    query = select(InstituteAssignment, InstituteMembership, StudyProfile, Institute).join(
        AssignmentRecipient, AssignmentRecipient.assignment_id == InstituteAssignment.id
    ).join(InstituteMembership, InstituteMembership.id == AssignmentRecipient.membership_id).join(
        StudyProfile, StudyProfile.id == AssignmentRecipient.study_profile_id
    ).join(Institute, Institute.id == InstituteAssignment.institute_id).where(
        InstituteMembership.institute_id == InstituteAssignment.institute_id,
        InstituteMembership.study_profile_id == AssignmentRecipient.study_profile_id,
        InstituteMembership.status == "active", StudyProfile.status == "active",
        Institute.status == "active", AssignmentRecipient.created_at >= InstituteMembership.joined_at,
    )
    return query.where(StudyProfile.id == profile_id) if profile_id else query


def student_assignment(session, owner_id, profile_id, assignment_id, now, *, available=True):
    profile_for(session, owner_id, profile_id)
    row = session.execute(recipient_query(profile_id).where(InstituteAssignment.id == assignment_id,
                         InstituteAssignment.status == "active")).first()
    if row is None or (available and _aware(row[0].available_from) > now):
        raise HTTPException(404, "Assignment is not available for this profile")
    return row


def staff_assignment(session, user, institute_id, assignment_id):
    require_staff(session, user, institute_id)
    row = session.scalar(select(InstituteAssignment).where(InstituteAssignment.id == assignment_id,
                         InstituteAssignment.institute_id == institute_id).with_for_update())
    if not row:
        raise HTTPException(404, "Assignment not found")
    return row


def assignment_view(row, institute_name=None):
    return dict(id=str(row.id), assignment_id=str(row.id), content_type="assignment",
        assignment_type=row.assignment_type, title=row.title, instructions=row.instructions,
        subject=row.subject, institute_name=institute_name, status=row.status,
        available_from=_aware(row.available_from), due_at=_aware(row.due_at) if row.due_at else None,
        accept_late=row.accept_late, max_score=row.max_score, pack_id=row.pack_id,
        pi_compatible=row.assignment_type == "online_assessment")


def assignment_files(session, assignment_id):
    return session.scalars(select(SourceAsset).join(AssignmentAttachment, AssignmentAttachment.asset_id == SourceAsset.id)
        .where(AssignmentAttachment.assignment_id == assignment_id, SourceAsset.retention_state == "retained")).all()


def submission_for(session, owner_id, profile_id, assignment_id, now, *, create=False):
    a, member, _, _ = student_assignment(session, owner_id, profile_id, assignment_id, now)
    if a.assignment_type == "online_assessment":
        raise HTTPException(409, "Use the existing assessment runner for this assignment")
    row = session.scalar(select(AssignmentSubmission).where(
        AssignmentSubmission.assignment_id == a.id, AssignmentSubmission.study_profile_id == profile_id,
        AssignmentSubmission.owner_account_id == owner_id).with_for_update())
    if row and row.membership_id != member.id:
        raise HTTPException(404, "Submission no longer belongs to this enrollment")
    if row is None and create:
        row = AssignmentSubmission(id=uuid4(), assignment_id=a.id, membership_id=member.id,
            owner_account_id=owner_id, study_profile_id=profile_id, status="draft", revision=1,
            latest_number=0, draft={"text": "", "asset_ids": [], "resource_ids": []}, created_at=now, updated_at=now)
        session.add(row)
        session.flush()
    return a, row


def draft_evidence(session, owner_id, draft):
    assets = {aid: source_for(session, UUID(aid), owner_id=owner_id) for aid in draft["asset_ids"]}
    snapshots = []
    for rid in draft["resource_ids"]:
        resource = resource_for(session, owner_id, UUID(rid), active=True)
        files = resource_sources(session, resource)
        for asset in files:
            assets[str(asset.id)] = source_for(session, asset.id, owner_id=owner_id)
        snapshots.append(dict(title=resource.title, notes=resource.data.get("notes", resource.data.get("source_text", "")),
            description=resource.description, metadata=resource.metadata_json,
            questions=resource.data.get("questions", [])))
    if len(assets) > 10 or sum(a.byte_size for a in assets.values()) > 20 * 1024 * 1024:
        raise HTTPException(413, "Submit at most 10 files totaling 20 MB")
    if len(json.dumps(snapshots, ensure_ascii=False).encode()) > 4 * 1024 * 1024:
        raise HTTPException(413, "Share a smaller resource snapshot or attach the original file")
    return list(assets.values()), snapshots


def save_draft(session, owner_id, profile_id, assignment_id, body, now):
    _, row = submission_for(session, owner_id, profile_id, assignment_id, now, create=True)
    draft = body.draft.model_dump(mode="json")
    draft_evidence(session, owner_id, draft)
    if row.status not in {"draft", "returned"}:
        raise HTTPException(409, "Submitted work is preserved. Wait for a revision request.")
    if row.revision != body.revision:
        if row.draft == draft:
            return row  # Lost successful response; no new revision is created.
        raise HTTPException(409, "This draft changed elsewhere. Reload before saving.")
    changed = session.execute(update(AssignmentSubmission).where(
        AssignmentSubmission.id == row.id, AssignmentSubmission.revision == body.revision,
    ).values(draft=draft, revision=body.revision+1, updated_at=now))
    if changed.rowcount != 1:
        raise HTTPException(409, "Draft changed elsewhere. Reload before saving.")
    session.commit()
    session.refresh(row)
    return row


def submit(session, owner_id, profile_id, assignment_id, body, now):
    a, row = submission_for(session, owner_id, profile_id, assignment_id, now)
    if row is None:
        raise HTTPException(409, "Save a draft before submitting")
    existing = session.scalar(select(SubmissionRevision).where(SubmissionRevision.submission_id == row.id,
                              SubmissionRevision.request_key == body.request_key))
    if existing:
        fingerprint = hashlib.sha256(json.dumps(row.draft, sort_keys=True).encode()).hexdigest()
        if existing.number != row.latest_number or existing.content_sha256 != fingerprint:
            raise HTTPException(409, "This request was used for an earlier submission revision")
        return row
    if row.status not in {"draft", "returned"} or body.revision != row.revision:
        raise HTTPException(409, "Save the latest draft or wait for a revision request")
    late = bool(a.due_at and now > _aware(a.due_at))
    if late and not a.accept_late:
        raise HTTPException(409, "The submission deadline has passed. This assignment does not accept late work.")
    draft = row.draft
    assets, snapshots = draft_evidence(session, owner_id, draft)
    if a.assignment_type == "file_submission" and not assets:
        raise HTTPException(422, "Attach at least one file before submitting")
    if a.assignment_type == "written_response" and not draft["text"].strip():
        raise HTTPException(422, "Write a response before submitting")
    if not assets and not draft["text"].strip() and not snapshots:
        raise HTTPException(422, "Add your completed work before submitting")
    number = row.latest_number + 1
    revision = SubmissionRevision(id=uuid4(), submission_id=row.id, number=number,
        request_key=body.request_key, content_sha256=hashlib.sha256(json.dumps(draft, sort_keys=True).encode()).hexdigest(),
        response_text=draft["text"], resource_snapshots=snapshots, late=late, submitted_at=now,
        submission_status="resubmitted" if number > 1 else "late" if late else "submitted")
    changed = session.execute(update(AssignmentSubmission).where(AssignmentSubmission.id == row.id,
        AssignmentSubmission.revision == body.revision).values(latest_number=number,
        status="resubmitted" if number > 1 else "late" if late else "submitted",
        revision=body.revision+1, updated_at=now))
    if changed.rowcount != 1:
        raise HTTPException(409, "Submission changed elsewhere. Reload before submitting.")
    session.add(revision)
    session.flush()
    session.add_all([SubmissionRevisionAsset(revision_id=revision.id, asset_id=a.id) for a in assets])
    session.commit()
    session.refresh(row)
    return row


def submission_view(session, row, *, staff=False, revision_offset=0, revision_limit=10):
    if row is None:
        return None
    revisions = session.scalars(select(SubmissionRevision).where(SubmissionRevision.submission_id == row.id)
                               .order_by(SubmissionRevision.number.desc()).offset(revision_offset).limit(revision_limit+1)).all()
    has_more = len(revisions) > revision_limit
    revisions = revisions[:revision_limit]
    ids = [r.id for r in revisions]
    files, feedback = {}, {}
    if ids:
        for revision_id, asset in session.execute(select(SubmissionRevisionAsset.revision_id, SourceAsset).join(
            SourceAsset, SourceAsset.id == SubmissionRevisionAsset.asset_id).where(SubmissionRevisionAsset.revision_id.in_(ids))):
            files.setdefault(revision_id, []).append(asset_view(asset))
        for f in session.scalars(select(AssignmentFeedback).where(AssignmentFeedback.revision_id.in_(ids)).order_by(AssignmentFeedback.created_at, AssignmentFeedback.id)):
            feedback.setdefault(f.revision_id, []).append(dict(id=str(f.id), action=f.action, notes=f.notes,
                                                       score=f.score, created_at=_aware(f.created_at)))
    value = dict(id=str(row.id), status=row.status, revision=row.revision, latest_number=row.latest_number,
        next_revision_offset=revision_offset+revision_limit if has_more else None,
        revisions=[dict(id=str(r.id), number=r.number, submitted_at=_aware(r.submitted_at), late=r.late, status=r.submission_status,
            text=r.response_text, shared_resources=r.resource_snapshots, files=files.get(r.id, []),
            feedback=feedback.get(r.id, [])) for r in revisions])
    if not staff:
        value["draft"] = row.draft
    return value


def staff_submission(session, user, institute_id, assignment_id, submission_id):
    a = staff_assignment(session, user, institute_id, assignment_id)
    row = session.scalar(select(AssignmentSubmission).where(AssignmentSubmission.id == submission_id,
                         AssignmentSubmission.assignment_id == a.id).with_for_update())
    if row is None or not session.execute(recipient_query(row.study_profile_id).where(InstituteAssignment.id == a.id)).first():
        raise HTTPException(404, "Submission unavailable under the current enrollment")
    return a, row


def review(session, user, institute_id, assignment_id, submission_id, body, now):
    a, row = staff_submission(session, user, institute_id, assignment_id, submission_id)
    revision = session.get(SubmissionRevision, body.revision_id)
    if revision is None or revision.submission_id != row.id or revision.number != row.latest_number:
        raise HTTPException(409, "Review the latest submitted revision")
    existing = session.scalar(select(AssignmentFeedback).where(AssignmentFeedback.revision_id == revision.id,
                              AssignmentFeedback.request_key == body.request_key))
    if existing:
        if (existing.staff_user_id, existing.action, existing.notes, existing.score) != (user.id, body.action, body.notes, body.score):
            raise HTTPException(409, "Review retry key belongs to different feedback")
        return row
    if row.status == "returned":
        raise HTTPException(409, "Work is with the student for revision. Previous feedback is preserved.")
    if body.score is not None and (a.max_score is None or body.score > a.max_score):
        raise HTTPException(422, "Scores require an explicitly configured maximum and must stay within it")
    if body.action == "returned" and not body.notes.strip():
        raise HTTPException(422, "Explain the requested revision")
    if row.latest_number == 0:
        raise HTTPException(409, "Drafts cannot be reviewed")
    session.add(AssignmentFeedback(id=uuid4(), revision_id=revision.id, staff_user_id=user.id,
        request_key=body.request_key, action=body.action, notes=body.notes, score=body.score, created_at=now))
    row.status, row.revision, row.updated_at = body.action, row.revision+1, now
    session.commit()
    return row


def teacher_queue(session, user, institute_id, assignment_id, *, status=None, offset=0, limit=20):
    staff_assignment(session, user, institute_id, assignment_id)
    query = recipient_query().where(InstituteAssignment.id == assignment_id)
    # One joined page, including recipients who have not submitted. Never per-student queries.
    query = query.add_columns(AssignmentSubmission).outerjoin(AssignmentSubmission,
        (AssignmentSubmission.assignment_id == InstituteAssignment.id) &
        (AssignmentSubmission.study_profile_id == StudyProfile.id))
    query = query.add_columns(SubmissionRevision.submitted_at, SubmissionRevision.late).outerjoin(
        SubmissionRevision, (SubmissionRevision.submission_id == AssignmentSubmission.id) &
        (SubmissionRevision.number == AssignmentSubmission.latest_number))
    query = query.join(StudentAccount, StudentAccount.id == StudyProfile.account_id).add_columns(StudentAccount.display_name).options(defer(AssignmentSubmission.draft))
    if status == "not_submitted":
        query = query.where(AssignmentSubmission.id.is_(None) | (AssignmentSubmission.latest_number == 0))
    elif status:
        query = query.where(AssignmentSubmission.status == status)
    rows = session.execute(query.order_by(StudyProfile.name, StudyProfile.id).offset(offset).limit(limit+1)).all()
    return dict(items=[dict(profile_name=p.name, submission_id=str(s.id) if s else None,
        student_display_name=student_name, status=s.status if s else "not_submitted", submitted_at=_aware(submitted_at) if submitted_at else None, late=bool(late))
        for _, _, p, _, s, submitted_at, late, student_name in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None)


def student_work(session, owner_id, profile_id, now, *, status=None, offset=0, limit=20):
    profile_for(session, owner_id, profile_id)
    query = recipient_query(profile_id).where(InstituteAssignment.status == "active").add_columns(AssignmentSubmission).outerjoin(
        AssignmentSubmission, (AssignmentSubmission.assignment_id == InstituteAssignment.id) & (AssignmentSubmission.study_profile_id == profile_id))
    completed = exists(select(Attempt.id).where(Attempt.institute_assignment_id == InstituteAssignment.id,
                                               Attempt.study_profile_id == profile_id, Attempt.ownership_state == "owned"))
    state = case(((InstituteAssignment.assignment_type == "online_assessment") & completed, "completed"),
                 (AssignmentSubmission.status.is_not(None), AssignmentSubmission.status), else_="not_started")
    summary_rows = query.with_only_columns(state.label("work_status"), InstituteAssignment.due_at).subquery()
    summary = {"pending": 0, "submitted": 0, "overdue": 0, "returned": 0}
    for name, count in session.execute(select(summary_rows.c.work_status, func.count()).group_by(summary_rows.c.work_status)):
        summary["returned" if name == "returned" else "pending" if name in {"not_started", "draft"} else "submitted"] += count
    summary["overdue"] = session.scalar(select(func.count()).select_from(summary_rows).where(
        summary_rows.c.due_at < now, summary_rows.c.work_status.in_(["not_started", "draft", "returned"]))) or 0
    if status:
        query = query.where(state == status)
    query = query.add_columns(state)
    query = query.options(defer(AssignmentSubmission.draft))
    rows = session.execute(query.order_by(InstituteAssignment.created_at.desc(), InstituteAssignment.id).offset(offset).limit(limit+1)).all()
    return dict(items=[{**assignment_view(a, i.name), "submission_status": work_status,
        "available": _aware(a.available_from) <= now, "overdue": bool(a.due_at and now > _aware(a.due_at) and work_status in {"not_started", "draft", "returned"})}
        for a, _, _, i, s, work_status in rows[:limit]], next_offset=offset+limit if len(rows)>limit else None, summary=summary)
