"""Additive upgrade and immutable evidence, on isolated migration fixtures only."""
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from backend.app.db.models import (
    AdminUser,
    AssignmentFeedback,
    AssignmentRecipient,
    AssignmentSubmission,
    Institute,
    InstituteAssignment,
    InstituteMembership,
    SourceAsset,
    StudentAccount,
    StudyProfile,
    SubmissionRevision,
    SubmissionRevisionAsset,
)
from backend.tests.test_database_stabilization import database as database
from backend.tests.test_phase1_verification import domain_snapshot, seed_domain


def test_phase4_migration_preserves_domain_and_guards_submitted_evidence(database):
    engine, config = database
    command.upgrade(config, '20261122_01')
    names = seed_domain(engine)
    before = domain_snapshot(engine, names)
    command.upgrade(config, 'head')
    assert domain_snapshot(engine, names) == before
    command.check(config)
    command.downgrade(config, '20261122_01')
    assert domain_snapshot(engine, names) == before
    command.upgrade(config, 'head')
    now = datetime.now(UTC)
    with Session(engine) as session:
        student = session.scalar(select(StudentAccount))
        profile = session.scalar(select(StudyProfile).where(StudyProfile.account_id == student.id, StudyProfile.status == 'active'))
        teacher = AdminUser(email='migration-teacher@test', password_hash='unused', role='teacher', active=True)
        institute = Institute(id=uuid4(), name='Migration institute', status='active', created_at=now, updated_at=now)
        session.add_all([teacher, institute])
        session.flush()
        member = InstituteMembership(id=uuid4(), institute_id=institute.id, student_account_id=student.id,
            study_profile_id=profile.id, status='active', created_at=now, joined_at=now)
        assignment = InstituteAssignment(id=uuid4(), institute_id=institute.id, created_by_staff_id=teacher.id,
            assignment_type='written_response', title='Written task', instructions='Explain', available_from=now, status='active', created_at=now)
        session.add_all([member,assignment])
        session.flush()
        session.add(AssignmentRecipient(assignment_id=assignment.id, membership_id=member.id, study_profile_id=profile.id, created_at=now))
        session.flush()
        submission = AssignmentSubmission(id=uuid4(), assignment_id=assignment.id, membership_id=member.id,
            owner_account_id=student.id, study_profile_id=profile.id, status='submitted', draft={}, latest_number=1, created_at=now, updated_at=now)
        source = SourceAsset(id=uuid4(), owner_account_id=student.id, original_filename='work.txt', format='txt', mime_type='text/plain', byte_size=1,
            sha256='a'*64, storage_key='retained-submission.txt', position=0, created_at=now)
        session.add_all([submission,source])
        session.flush()
        revision = SubmissionRevision(id=uuid4(), submission_id=submission.id, number=1, request_key='migration-submit-key', content_sha256='a'*64,
            response_text='Preserved answer', resource_snapshots=[], late=False, submitted_at=now)
        session.add(revision)
        session.flush()
        session.add_all([SubmissionRevisionAsset(revision_id=revision.id, asset_id=source.id),
            AssignmentFeedback(id=uuid4(), revision_id=revision.id, staff_user_id=teacher.id, request_key='migration-review-key', action='reviewed', notes='Preserved feedback', created_at=now)])
        session.commit()
    for table in ('assignment_submission_revisions','assignment_submission_assets','assignment_feedback'):
        for action in ('UPDATE','DELETE'):
            with engine.connect() as connection, pytest.raises(DBAPIError, match="immutable"), connection.begin():
                sql = f'DELETE FROM {table}' if action == 'DELETE' else f'UPDATE {table} SET ' + ('number=number' if table.endswith('revisions') else 'asset_id=asset_id' if table.endswith('assets') else 'notes=notes')
                connection.execute(text(sql))
    for table, column in (('assignment_submissions','membership_id'), ('source_assets','storage_key')):
        with engine.connect() as connection, pytest.raises(DBAPIError, match='immutable'), connection.begin():
            replacement = 'changed-source.txt' if column == 'storage_key' else uuid4() if engine.dialect.name == 'postgresql' else uuid4().hex
            connection.execute(text(f'UPDATE {table} SET {column}=:replacement'), {'replacement':replacement})
    assert domain_snapshot(engine,names) == before
    with pytest.raises(RuntimeError, match='Retain Phase 4 evidence'):
        command.downgrade(config, '20261122_01')
