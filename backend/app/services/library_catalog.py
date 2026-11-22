"""Display-only taxonomy and bounded metadata queries; never rewrite pack bytes.

Exam labels are an explicit allowlist of subject metadata, not title guesses.
The JEE importer writes `JEE Main <subject>` (prepare_jee_pi.py). Unknown
title-only IAT rows remain discoverable under Other until their metadata is reviewed.
"""

from sqlalchemy import case, func, or_, select

from backend.app.db.models import LibrarySelection, QuestionPack, QuestionSet, SavedLibraryItem
from backend.app.services.library import latest_packs, pack_view

SUBJECTS = {
    "physics": "Physics", "chemistry": "Chemistry", "mathematics": "Mathematics",
    "math": "Mathematics", "maths": "Mathematics", "biology": "Biology",
}
LEGACY_SUBJECTS = {
    **{f"jee main {s.lower()}": ("JEE Main", s) for s in ("Physics", "Chemistry", "Mathematics")},
    **{f"iat {s.lower()}": ("IAT", s) for s in ("Physics", "Chemistry", "Mathematics", "Biology")},
}
DEMO_IDS = ("biology-cell-practice-01",) + tuple(f"demo-sample-{n}" for n in range(1, 5))


def taxonomy():
    raw = func.lower(func.trim(QuestionPack.subject))
    # Ownership wins over publisher-supplied labels for unverified uploads.
    public = QuestionSet.owner_account_id.is_(None)
    # `iat-` is the existing publisher namespace (legacy library category contract).
    # Require a recognized subject too; never grant an exam/source label to uploads.
    legacy_iat = public & QuestionPack.set_id.startswith("iat-", autoescape=True) & raw.in_(SUBJECTS)
    exam = case(*[(public & (raw == label), exam) for label, (exam, _) in LEGACY_SUBJECTS.items()],
                (legacy_iat, "IAT"), else_="Other")
    subject = case(*[(raw == label, subject) for label, (_, subject) in LEGACY_SUBJECTS.items()],
                   *[(raw == label, subject) for label, subject in SUBJECTS.items()], else_=QuestionPack.subject)
    source = case((~public, "My upload"), (QuestionPack.set_id.in_(DEMO_IDS), "Sample"), else_="Published question bank")
    return exam, subject, source


def catalog_query(account_id, profile_id=None, *, exam=None, subject=None, chapter=None,
                  search="", selected=None, saved=None, source=None, collection=False):
    exam_field, subject_field, source_field = taxonomy()
    saved_row = select(SavedLibraryItem.set_id).where(
        SavedLibraryItem.account_id == account_id, SavedLibraryItem.set_id == QuestionPack.set_id,
        SavedLibraryItem.status == "saved").correlate(QuestionPack).exists()
    selection = select(LibrarySelection.id).where(
        LibrarySelection.student_account_id == account_id,
        LibrarySelection.study_profile_id == profile_id,
        LibrarySelection.set_id == QuestionPack.set_id,
        LibrarySelection.status == "active").correlate(QuestionPack).scalar_subquery()
    query = latest_packs(account_id).join(QuestionSet, QuestionSet.set_id == QuestionPack.set_id)
    if exam:
        query = query.where(exam_field == exam)
    if subject is not None:
        # Preserve clients filtering on the original subject as well.
        query = query.where(or_(subject_field == subject, QuestionPack.subject == subject))
    if chapter is not None:
        query = query.where(func.coalesce(QuestionPack.chapter, "") == chapter)
    if search:
        query = query.where(or_(*(field.icontains(search, autoescape=True) for field in (
            QuestionPack.title, QuestionPack.subject, QuestionPack.chapter))))
    if source:
        query = query.where(source_field == source)
    if saved is not None:
        query = query.where(saved_row if saved else ~saved_row)
    if selected is not None:
        query = query.where(selection.is_not(None) if selected else selection.is_(None))
    if collection:
        query = query.where(or_(saved_row, QuestionSet.owner_account_id == account_id))
    return query.add_columns(exam_field.label("exam"), subject_field.label("display_subject"),
                             source_field.label("source"), saved_row.label("saved"), selection.label("selection_id"))


def catalog_view(row):
    pack, exam, subject, source, saved, selection_id = row
    return {**pack_view(pack), "exam": exam, "display_subject": subject, "source": source,
            "saved": saved, "selection_id": str(selection_id) if selection_id else None,
            "origin": "student" if source == "My upload" else "official",  # legacy wire field only
            "availability": "available", "platforms": ["pi", "web"], "web_practice": "available"}


def ordering(sort, account_id=None, *, collection=False):
    _, subject, _ = taxonomy()
    added_at = QuestionPack.published_at
    if collection:
        saved_at = select(SavedLibraryItem.updated_at).where(
            SavedLibraryItem.account_id == account_id, SavedLibraryItem.set_id == QuestionPack.set_id,
            SavedLibraryItem.status == "saved").correlate(QuestionPack).scalar_subquery()
        added_at = func.coalesce(saved_at, QuestionPack.published_at)
    return {
        "grouped": (subject, QuestionPack.chapter, QuestionPack.title),
        "alphabetical": (func.lower(QuestionPack.title),),
        "recent": (added_at.desc(),),
        "questions": (QuestionPack.question_count.desc(),),
    }[sort] + (QuestionPack.set_id,)
