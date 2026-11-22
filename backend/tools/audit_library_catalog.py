"""Audit an explicitly supplied LOCAL SQLite snapshot read-only; never uses DATABASE_URL.

Usage: python -m backend.tools.audit_library_catalog --snapshot C:/tmp/restored.db
Production snapshots must first be restored and verified by the operator. This tool
cannot connect to PostgreSQL/Supabase and never updates publication metadata.
"""
import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from backend.app.db.models import (
    ContentVersion,
    QuestionPack,
    QuestionSet,
    StudentLibraryPublication,
)
from backend.app.services.library import latest_packs
from backend.app.services.library_catalog import taxonomy


def audit(session):
    exam, subject, source = taxonomy()
    public = latest_packs().join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
    groups = session.execute(public.with_only_columns(exam.label('exam'), subject.label('subject'),
        QuestionPack.chapter, source.label('source'), func.count().label('sets'),
        func.sum(QuestionPack.question_count).label('questions')).group_by(
            exam, subject, QuestionPack.chapter, source).order_by(exam, subject, QuestionPack.chapter)).mappings().all()
    def count(model):
        return session.scalar(select(func.count()).select_from(model))
    return {
        'scope': 'explicit local snapshot, public latest discoverable catalog; private content counted only',
        'question_sets': count(QuestionSet), 'pack_versions': count(QuestionPack),
        'content_versions': count(ContentVersion), 'publication_records': count(StudentLibraryPublication),
        'enabled_publications': session.scalar(select(func.count()).select_from(StudentLibraryPublication).where(StudentLibraryPublication.enabled.is_(True))),
        'private_sets': session.scalar(select(func.count()).select_from(QuestionSet).where(QuestionSet.owner_account_id.is_not(None))),
        'public_latest_sets': sum(g['sets'] for g in groups),
        'public_question_sum': sum(g['questions'] for g in groups),
        'exam_set_counts': dict(Counter({e: sum(g['sets'] for g in groups if g['exam'] == e) for e in {g['exam'] for g in groups}})),
        'chapter_groups': [dict(g) for g in groups],
        'quality': {
            'unclassified_exam_sets': sum(g['sets'] for g in groups if g['exam'] == 'Other'),
            'unspecified_chapter_sets': sum(g['sets'] for g in groups if not g['chapter'].strip()),
            'topics_indexed': False,
            'provenance': 'Publication permission is not proof of an official examination source.',
            'question_counts': 'Sum across latest sets; overlapping questions are not deduplicated.',
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', type=Path, required=True)
    args = parser.parse_args()
    path = args.snapshot.resolve(strict=True)
    if not path.is_file():
        parser.error('Snapshot must be a local SQLite file')
    engine = create_engine('sqlite://', creator=lambda: sqlite3.connect(path.as_uri() + '?mode=ro', uri=True))
    try:
        with Session(engine) as session:
            print(json.dumps(audit(session), indent=2))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
