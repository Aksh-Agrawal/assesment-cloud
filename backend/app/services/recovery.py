"""Derive concept recovery from browser practice and synced device attempts."""

import json
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from unicodedata import normalize
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import load_only

from backend.app.db.models import (
    Attempt,
    ContentVersion,
    PracticeSession,
    QuestionPack,
    QuestionSet,
)
from backend.app.services.library import latest_packs
from backend.app.services.pairing import _aware
from backend.app.services.practice import fingerprint, owned_attempt_query, questions
from shared.models import answers_match

RETEST_DELAY = timedelta(days=7)
RECOVERY_CONFIDENCE = {"sure", "not_sure"}
CONFIDENCE_HISTORY_LIMIT = 8


def normalized(value: str) -> str:
    return " ".join(normalize("NFKC", value).casefold().split())


def concept_key(metadata, question):
    return fingerprint([normalized(value) for value in (
        metadata["subject"], metadata["chapter"], question["topic"]
    )])


def question_keys(metadata, question):
    return (
        ("id", metadata["id"], question["id"]),
        ("text", normalized(question["question_text"])),
    )


@dataclass(frozen=True)
class ConfidenceAnswer:
    attempt_id: UUID
    question_id: str
    completed_at: datetime
    confidence: str | None
    is_correct: bool
    source: str


@dataclass
class Concept:
    subject: str
    chapter: str
    topic: str
    difficulty: int
    mistake_attempt_id: UUID
    due_at: datetime
    verified_attempt_id: UUID | None = None
    last_check_attempt_id: UUID | None = None
    draft_id: UUID | None = None
    candidate: tuple[int, str] | None = None
    confidence_history: deque[ConfidenceAnswer] = field(
        default_factory=lambda: deque(maxlen=CONFIDENCE_HISTORY_LIMIT),
    )

    def pi_pack_id(self, profile_id, key):
        if self.candidate is None:
            return None
        return "recovery-pi-" + fingerprint([
            str(profile_id), key, str(self.mistake_attempt_id), *self.candidate,
        ])

    def view(self, key, now, active):
        if self.verified_attempt_id:
            status = "recovered"
        elif self.draft_id:
            status = "in_progress"
        elif now < self.due_at:
            status = "waiting"
        elif self.candidate:
            status = "ready"
        else:
            status = "no_questions"
        return {
            "id": key,
            "subject": self.subject,
            "chapter": self.chapter,
            "topic": self.topic,
            "status": status,
            "due_at": self.due_at,
            "mistake_attempt_id": self.mistake_attempt_id,
            "last_check_attempt_id": self.last_check_attempt_id,
            "verified_attempt_id": self.verified_attempt_id,
            "draft_id": self.draft_id,
            "can_start": active and status == "ready",
            "confidence_history": list(self.confidence_history),
        }


def recovery_concepts(session, account, profile, now):
    drafts = session.scalars(
        select(PracticeSession)
        .where(PracticeSession.student_account_id == account.id)
        .options(load_only(
            PracticeSession.content_snapshot, PracticeSession.started_at,
            PracticeSession.study_profile_id, PracticeSession.completed_attempt_id,
        ))
        .order_by(PracticeSession.started_at, PracticeSession.id)
    )
    exposures = [
        (draft.started_at, str(draft.id), draft.study_profile_id, draft.completed_attempt_id,
         draft.content_snapshot, draft.recovery_concept)
        for draft in drafts
    ]
    synced = session.execute(
        owned_attempt_query(account)
        .join(ContentVersion, and_(
            ContentVersion.set_id == Attempt.question_set_id,
            ContentVersion.version == Attempt.question_set_version,
            ContentVersion.pack_id.is_not(None),
        ))
        .join(QuestionSet, QuestionSet.set_id == ContentVersion.set_id)
        .where(
            Attempt.source == "device",
            (QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account.id)),
        )
        .add_columns(ContentVersion.data)
    )
    attempts = {}
    for attempt, data in synced:
        snapshot = json.loads(data)
        supplied_ids = {response.question_id for response in attempt.responses}
        if not supplied_ids:
            continue
        # Partial legacy uploads do not establish exposure to unreported questions.
        snapshot["questions"] = [q for q in snapshot["questions"] if q["id"] in supplied_ids]
        exposures.append((attempt.started_at, str(attempt.device_attempt_id), attempt.study_profile_id,
                          attempt.id, snapshot, None))
        attempts[attempt.id] = attempt

    seen = set()
    completed = {}
    pending = {}
    for started, identity, profile_id, attempt_id, snapshot, recovery_key in sorted(
        exposures, key=lambda row: (_aware(row[0]), row[1]),
    ):
        metadata = snapshot["set"]
        fresh = set()
        for question in questions(snapshot):
            keys = question_keys(metadata, question)
            if not seen.intersection(keys):
                fresh.add(question["id"])
            seen.update(keys)
        if profile_id != profile.id:
            continue
        if attempt_id is not None:
            completed[attempt_id] = (snapshot, fresh, started, recovery_key)
        elif recovery_key and fresh:
            pending[recovery_key] = (UUID(identity), started)

    concepts = {}
    if not completed:
        return concepts

    browser_attempts = session.scalars(
        owned_attempt_query(account)
        .where(Attempt.study_profile_id == profile.id, Attempt.source == "web")
    )
    attempts.update((attempt.id, attempt) for attempt in browser_attempts)
    for attempt in sorted(attempts.values(), key=lambda row: (_aware(row.completed_at), row.id)):
        if attempt.id not in completed:
            continue
        snapshot, fresh, started, recovery_key = completed[attempt.id]
        metadata = snapshot["set"]
        responses = {response.question_id: response for response in attempt.responses}
        mistakes = {}
        checks = {}
        completed_at = _aware(attempt.completed_at)
        for question in questions(snapshot):
            response = responses.get(question["id"])
            if response is None:
                continue
            key = concept_key(metadata, question)
            concept = concepts.get(key)
            is_fresh = response.question_id in fresh
            correct = None if response.selected_key is None else answers_match(question["correct_key"], response.selected_key)
            is_confident_mistake = correct is False and response.confidence == "sure"
            if is_confident_mistake or (concept and is_fresh and correct is not None):
                observation = ConfidenceAnswer(
                    attempt_id=attempt.device_attempt_id, question_id=response.question_id,
                    completed_at=completed_at, confidence=response.confidence,
                    is_correct=correct,
                    source=attempt.source,
                )
                if is_confident_mistake:
                    mistakes[key] = (question, observation)
                if concept and is_fresh:
                    concept.confidence_history.append(observation)
            if (concept and not concept.verified_attempt_id and (recovery_key == key or attempt.source == "device")
                    and is_fresh and _aware(started) >= concept.due_at):
                passed = correct is True and response.confidence in RECOVERY_CONFIDENCE
                checks[key] = checks.get(key, False) or passed
        for key, passed in checks.items():
            concept = concepts[key]
            concept.last_check_attempt_id = attempt.device_attempt_id
            if passed and key not in mistakes:
                concept.verified_attempt_id = attempt.device_attempt_id
        for key, (question, observation) in mistakes.items():
            previous = concepts.get(key)
            if previous is None or previous.verified_attempt_id:
                concept = Concept(
                    subject=metadata["subject"], chapter=metadata["chapter"],
                    topic=question["topic"], difficulty=question["difficulty"],
                    mistake_attempt_id=attempt.device_attempt_id,
                    due_at=completed_at + RETEST_DELAY,
                )
                if previous is None:
                    concept.confidence_history.append(observation)
                else:
                    concept.confidence_history = previous.confidence_history
                concepts[key] = concept

    due = {}
    for key, concept in concepts.items():
        if not concept.verified_attempt_id:
            draft = pending.get(key)
            if draft and _aware(draft[1]) >= concept.due_at:
                concept.draft_id = draft[0]
            if not concept.draft_id and now >= concept.due_at:
                due[key] = concept
    if due and profile.status == "active":
        find_candidates(session, due, seen)
    return concepts


def find_candidates(session, due, seen):
    # Use the latest staff-published versions that are visible in the public student library.
    packs = session.execute(
        latest_packs()
        .join(ContentVersion, ContentVersion.pack_id == QuestionPack.id)
        .add_columns(ContentVersion.data)
        .where(QuestionPack.subject.in_({concept.subject for concept in due.values()}))
        .order_by(QuestionPack.id)
    )
    ranks = {}
    for pack, data in packs:
        snapshot = json.loads(data)
        for question in questions(snapshot):
            key = concept_key(snapshot["set"], question)
            if key not in due:
                continue
            if seen.intersection(question_keys(snapshot["set"], question)):
                continue
            rank = abs(question["difficulty"] - due[key].difficulty)
            if key not in ranks or rank < ranks[key]:
                due[key].candidate = (pack.id, question["id"])
                ranks[key] = rank
