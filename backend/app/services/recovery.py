"""Derive Verified Recovery and its delayed checks from completed profile evidence."""

import json
import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from random import Random
from uuid import UUID

from sqlalchemy import and_, select

from backend.app.db.models import (
    Attempt,
    ContentVersion,
    LibrarySelection,
    PracticeSession,
    ProfileContentDelivery,
    ProfileDeviceLink,
    QuestionPack,
    QuestionSet,
    RecoveryDismissal,
)
from backend.app.services.jee_learning import (
    ARCHIVE_PREFIX,
    annotations,
    archive_rows,
    archive_snapshot,
    enrich_snapshot,
)
from backend.app.services.jee_scope import EXCLUDED_QUESTION_IDS, chapter_branch
from backend.app.services.library import latest_packs
from backend.app.services.pairing import _aware
from backend.app.services.practice import fingerprint, owned_attempt_query, questions
from backend.app.services.retention import RETRY_DELAY, Retention
from shared.reliability import normalized

RETEST_DELAY = timedelta(days=7)
RECOVERY_CONFIDENCE = {"sure", "not_sure"}
CONFIDENCE_HISTORY_LIMIT = 8
FOLLOW_UP_PACK_PREFIX = "recovery-pi-f-"


@dataclass(frozen=True)
class RecoveryPolicy:
    minimum_observations: int = 3
    repeated_questions: int = 2
    repeated_attempts: int = 2
    mistake_weight: int = 5
    recent_error_weight: int = 2
    failure_weight: int = 6
    recency_limit: int = 4


def concept_key(metadata, question):
    return fingerprint([normalized(value) for value in (
        metadata["subject"], metadata["chapter"], question["topic"]
    )])


def question_keys(metadata, question):
    return (
        (("jee-id", question["id"]) if metadata["subject"].casefold().startswith("jee main ")
         and re.fullmatch(r"[a-f0-9]{24}", question["id"])
         else ("id", metadata["id"], question["id"])) ,
        ("text", normalized(question["question_text"])),
    )


@dataclass(frozen=True)
class ConfidenceAnswer:
    attempt_id: UUID
    question_id: str
    completed_at: datetime
    confidence: str | None
    is_correct: bool | None
    source: str


@dataclass
class Signals:
    observations: int = 0
    latest: deque = field(default_factory=lambda: deque(maxlen=8))
    counts: Counter = field(default_factory=Counter)
    wrong_questions: set = field(default_factory=set)
    wrong_attempts: set = field(default_factory=set)

    def add(self, answer, question):
        if answer.confidence not in {"sure", "not_sure", "guessing"} or answer.is_correct is None:
            return
        kind = ("sure" if answer.confidence == "sure" else "uncertain", answer.is_correct)
        self.counts[kind] += 1
        self.observations += 1
        self.latest.append(kind)
        if kind == ("sure", False):
            self.wrong_questions.add(normalized(question["question_text"]))
            self.wrong_attempts.add(answer.attempt_id)

    def reason(self, policy):
        wrong = self.counts["sure", False]
        if wrong:
            if (len(self.wrong_questions) >= policy.repeated_questions
                    and len(self.wrong_attempts) >= policy.repeated_attempts):
                return "repeated_confident_mistakes"
            return "possible_understanding_gap"
        if self.observations < policy.minimum_observations:
            return None
        recent = Counter(self.latest)
        if recent["uncertain", False] > len(self.latest) / 2:
            return "foundational_practice"
        return None

    def priority(self, failures, days_since_success, policy):
        return (
            min(len(self.wrong_questions), 4) * policy.mistake_weight
            + sum(not correct for _, correct in self.latest) * policy.recent_error_weight
            + min(failures, 4) * policy.failure_weight
            + min(self.observations, 8)
            + min(days_since_success // 7, policy.recency_limit)
        )



@dataclass
class Concept:
    subject: str
    chapter: str
    topic: str
    difficulty: int
    mistake_attempt_id: UUID
    due_at: datetime
    generated_at: datetime
    original_reason: str
    signals: Signals
    verified_attempt_id: UUID | None = None
    last_check_attempt_id: UUID | None = None
    last_check_at: datetime | None = None
    last_check_passed: bool | None = None
    draft_id: UUID | None = None
    candidate: tuple[int | str, str] | None = None
    candidate_count: int = 0
    failures: int = 0
    dismissed_at: datetime | None = None
    retention: Retention = field(default_factory=Retention)
    confidence_history: deque[ConfidenceAnswer] = field(
        default_factory=lambda: deque(maxlen=CONFIDENCE_HISTORY_LIMIT),
    )

    def stage(self, key):
        return self.retention.stage(key) if self.verified_attempt_id else None

    def check_stage(self, key):
        if self.verified_attempt_id:
            return self.stage(key)
        return fingerprint([key, "follow-up", str(self.mistake_attempt_id),
                            str(self.last_check_attempt_id)])

    def check_due_at(self):
        if self.verified_attempt_id:
            return self.retention.due_at
        return self.due_at if self.retention.reinforced else self.generated_at

    def check_title(self):
        label = f"Day {self.retention.day} retention" if self.verified_attempt_id else "Recovery check"
        return f"{label}: {self.topic}"[:200]

    def pi_prefix(self, key):
        stage = self.check_stage(key)
        prefix = f"recovery-pi-d{self.retention.day}-" if self.verified_attempt_id else FOLLOW_UP_PACK_PREFIX
        return f"{prefix}{stage[:16]}-"

    def pi_pack_id(self, profile_id, key):
        if self.candidate is None:
            return None
        fingerprint_value = fingerprint([
            str(profile_id), key, str(self.mistake_attempt_id), *self.candidate,
        ])
        return self.pi_prefix(key) + fingerprint_value

    def priority(self, now, policy):
        success = self.retention.anchor
        days = max(0, (now - success).days) if success is not None else 0
        return self.signals.priority(self.failures, days, policy)

    def view(self, key, now, active, policy=RecoveryPolicy()):
        if self.verified_attempt_id:
            status = "recovered"
        elif self.draft_id:
            status = "in_progress"
        elif self.dismissed_at:
            status = "dismissed"
        elif self.candidate:
            status = "ready"
        elif now < self.due_at:
            status = "waiting"
        else:
            status = "no_questions"
        updated_at = max(self.generated_at, self.last_check_at or self.generated_at,
                         self.dismissed_at or self.generated_at)
        return {
            "id": key, "subject": self.subject, "chapter": self.chapter, "topic": self.topic,
            "status": status, "due_at": self.due_at,
            "mistake_attempt_id": self.mistake_attempt_id,
            "last_check_attempt_id": self.last_check_attempt_id,
            "verified_attempt_id": self.verified_attempt_id,
            "draft_id": self.draft_id if not self.verified_attempt_id else None,
            "stage": self.check_stage(key) if not self.verified_attempt_id and not self.dismissed_at else None,
            "can_start": active and status == "ready",
            "confidence_history": list(self.confidence_history),
            "recommendation": {
                "id": fingerprint([key, str(self.mistake_attempt_id)]),
                "reason": ("unsuccessful_check" if self.last_check_passed is False else
                           self.signals.reason(policy) or self.original_reason),
                "generated_at": self.generated_at,
                "updated_at": updated_at,
                "priority": self.priority(now, policy),
                "observations": self.signals.observations,
                "priority_factors": {
                    "distinct_confident_mistakes": len(self.signals.wrong_questions),
                    "recent_errors": sum(not correct for _, correct in self.signals.latest),
                    "unsuccessful_checks": self.failures,
                },
                "available_questions": self.candidate_count if not self.verified_attempt_id else 0,
                "suggested_quantity": 1,
                "status": {"in_progress": "started", "recovered": "completed",
                           "dismissed": "dismissed"}.get(status, "recommended"),
                "last_check_passed": self.last_check_passed,
            },
        }

    def retention_view(self, key, now, active):
        if self.retention.anchor is None:
            return None
        view = self.retention.view(now)
        stage = self.stage(key)
        return {
            **view, "id": key, "subject": self.subject, "chapter": self.chapter,
            "topic": self.topic, "stage": stage,
            "can_start": bool(active and stage and view["status"] == "due"
                              and not self.draft_id and self.candidate),
            "draft_id": self.draft_id if stage else None,
            "available_questions": self.candidate_count if stage else 0,
            "retry_at": self.due_at if view["status"] == "reinforcement" else None,
        }


def recovery_evidence(session, account, profile, policy=RecoveryPolicy()):
    drafts = session.scalars(
        select(PracticeSession)
        .where(PracticeSession.student_account_id == account.id,
               PracticeSession.study_profile_id == profile.id)
    )
    exposures = [
        (draft.started_at, str(draft.id), draft.completed_attempt_id, draft.content_snapshot)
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
            Attempt.study_profile_id == profile.id, Attempt.source == "device",
            (QuestionSet.owner_account_id.is_(None) | (QuestionSet.owner_account_id == account.id)),
        )
        .add_columns(ContentVersion.data)
    )
    attempts = {}
    snapshots = {}
    for attempt, data in synced:
        version_key = (attempt.question_set_id, attempt.question_set_version)
        if version_key not in snapshots:
            snapshots[version_key] = json.loads(data)
        snapshot = dict(snapshots[version_key])
        supplied_ids = {response.question_id for response in attempt.responses}
        if not supplied_ids:
            continue
        # Partial legacy uploads do not establish exposure to unreported questions.
        snapshot["questions"] = [q for q in snapshot["questions"] if q["id"] in supplied_ids]
        exposures.append((attempt.started_at, str(attempt.device_attempt_id), attempt.id, snapshot))
        attempts[attempt.id] = attempt

    seen, completed, pending = set(), {}, defaultdict(list)
    for started, identity, attempt_id, snapshot in sorted(
        exposures, key=lambda row: (_aware(row[0]), row[1]),
    ):
        started = _aware(started)
        metadata = snapshot["set"]
        fresh = set()
        for question in questions(snapshot):
            keys = question_keys(metadata, question)
            if not seen.intersection(keys):
                fresh.add(question["id"])
            seen.update(keys)
        if attempt_id is not None:
            completed[attempt_id] = (snapshot, fresh, started)
        elif snapshot.get("recovery_concept") and fresh:
            pending[snapshot["recovery_concept"]].append(
                (UUID(identity), started, snapshot.get("recovery_stage")))
    concepts, signals = {}, defaultdict(Signals)
    if completed:
        browser_attempts = session.scalars(
            owned_attempt_query(account)
            .where(Attempt.study_profile_id == profile.id, Attempt.source == "web")
            .where(Attempt.id.in_(select(PracticeSession.completed_attempt_id).where(
                PracticeSession.study_profile_id == profile.id,
                PracticeSession.student_account_id == account.id,
            )))
        )
        attempts.update((attempt.id, attempt) for attempt in browser_attempts)
        for attempt in sorted(attempts.values(), key=lambda row: (_aware(row.completed_at), row.id)):
            if attempt.id not in completed:
                continue
            snapshot, fresh, started = completed[attempt.id]
            apply_attempt(concepts, signals, attempt, snapshot, fresh, started, policy)
    return concepts, seen, pending


def recovery_concepts(session, account, profile, now, policy=RecoveryPolicy(), *, storage=None):
    concepts, seen, pending = recovery_evidence(session, account, profile, policy)
    dismissals = {row.recommendation_id: row.dismissed_at for row in session.scalars(
        select(RecoveryDismissal).where(RecoveryDismissal.study_profile_id == profile.id)
    )}
    due = {}
    for key, concept in concepts.items():
        stage = concept.check_stage(key)
        due_at = concept.check_due_at()
        if stage is None or due_at is None:
            continue
        if not concept.verified_attempt_id:
            dismissal_id = fingerprint([key, str(concept.mistake_attempt_id)])
            if dismissal_id in dismissals:
                concept.dismissed_at = _aware(dismissals[dismissal_id])
        draft = next((ident for ident, started, target in reversed(pending[key])
                      if started >= due_at and (target == stage or (
                          target is None and not concept.verified_attempt_id and started >= concept.due_at
                      ))), None)
        concept.draft_id = draft
        if not draft and not concept.dismissed_at and now >= due_at:
            due[key] = concept
    if due and profile.status == "active":
        find_candidates(session, due, seen, account, profile, storage=storage)
    return concepts


def mix_recovery_questions(session, account, profile, snapshot, eligible, attempt_id):
    """Reserve up to one slot per five questions, rounded up, for fresh follow-ups."""
    concepts, seen, _ = recovery_evidence(session, account, profile)
    queued = {
        key: concept for key, concept in concepts.items()
        if not concept.verified_attempt_id
    }
    if not queued:
        return snapshot

    metadata = snapshot["set"]
    candidates = defaultdict(list)
    for question in eligible:
        if question["id"] in EXCLUDED_QUESTION_IDS:
            continue
        key = concept_key(metadata, question)
        if key in queued and not seen.intersection(question_keys(metadata, question)):
            candidates[key].append(question)
    if not candidates:
        return snapshot

    order = questions(snapshot)
    limit = (len(order) + 4) // 5
    keys = sorted(candidates, key=lambda key: (
        queued[key].last_check_at or queued[key].generated_at, key,
    ))
    random = Random(attempt_id.int)
    followups, selected = [], {}
    used = set()
    for key in keys:
        fresh = [q for q in candidates[key] if not used.intersection(question_keys(metadata, q))]
        if fresh:
            question = random.choice(fresh)
            followups.append(question)
            selected[question["id"]] = str(queued[key].mistake_attempt_id)
            used.update(question_keys(metadata, question))
            if len(followups) == limit:
                break

    # Keep the ordinary question order and mix in follow-ups at random positions.
    regular = iter(q for q in order if q["id"] not in selected)
    positions = dict(zip(random.sample(range(len(order)), len(followups)), followups))
    mixed = [positions[i] if i in positions else next(regular) for i in range(len(order))]
    return {
        **snapshot,
        "questions": [dict(q, position=i) for i, q in enumerate(mixed, 1)],
        "automatic_recovery": selected,
    }


def apply_attempt(concepts, signals, attempt, snapshot, fresh, started, policy):
    metadata = snapshot["set"]
    responses = {response.question_id: response for response in attempt.responses}
    mistakes, checks = {}, {}
    automatic = snapshot.get("automatic_recovery", {})
    completed_at = _aware(attempt.completed_at)
    for question in questions(snapshot):
        answer = responses.get(question["id"])
        if answer is None:
            continue
        key = concept_key(metadata, question)
        concept = concepts.get(key)
        correct = answer.is_correct if answer.selected_key is not None else None
        observation = ConfidenceAnswer(
            attempt.device_attempt_id, answer.question_id, completed_at,
            answer.confidence, correct, attempt.source,
        )
        signal = signals[key]
        signal.add(observation, question)
        is_fresh = answer.question_id in fresh
        if correct is False:
            mistakes[key] = (question, observation)
        if not concept or not is_fresh:
            continue
        if correct is not None:
            concept.confidence_history.append(observation)
        stage = concept.stage(key)
        if stage:
            eligible = started >= concept.retention.due_at and (
                snapshot.get("recovery_stage") == stage and snapshot.get("recovery_concept") == key
                if attempt.source == "web" else attempt.question_set_id.startswith(concept.pi_prefix(key))
            )
        elif answer.question_id in automatic:
            eligible = (
                not concept.verified_attempt_id and started >= concept.generated_at
                and automatic[answer.question_id] == str(concept.mistake_attempt_id)
            )
        elif snapshot.get("recovery_stage") or attempt.question_set_id.startswith(FOLLOW_UP_PACK_PREFIX):
            eligible = not concept.verified_attempt_id and started >= concept.check_due_at() and (
                snapshot.get("recovery_stage") == concept.check_stage(key) and snapshot.get("recovery_concept") == key
                if attempt.source == "web" else attempt.question_set_id.startswith(concept.pi_prefix(key))
            )
        else:
            eligible = not concept.verified_attempt_id and started >= concept.due_at and (
                snapshot.get("recovery_concept") == key and not snapshot.get("recovery_stage")
                or attempt.source == "device"
            )
        if eligible and correct is not None:
            passed = correct is True and answer.confidence in RECOVERY_CONFIDENCE
            if key not in checks or passed:
                checks[key] = (observation, passed, stage)

    for key, (observation, passed, stage) in checks.items():
        concept = concepts[key]
        passed = passed and key not in mistakes
        concept.last_check_attempt_id = attempt.device_attempt_id
        concept.last_check_at = completed_at
        concept.last_check_passed = passed
        if stage:
            concept.retention.record(key, observation, started, passed)
            if not passed:
                concept.verified_attempt_id = None
                concept.mistake_attempt_id = attempt.device_attempt_id
                concept.generated_at = completed_at
                concept.due_at = completed_at + RETRY_DELAY
        elif passed:
            concept.verified_attempt_id = attempt.device_attempt_id
            concept.retention.begin(attempt.device_attempt_id, completed_at)
        if not passed:
            concept.failures += 1

    for key, (question, observation) in mistakes.items():
        previous = concepts.get(key)
        if previous is not None and not previous.verified_attempt_id:
            continue
        reason = signals[key].reason(policy) or "missed_topic"
        concept = Concept(
            subject=metadata["subject"], chapter=metadata["chapter"], topic=question["topic"],
            difficulty=question["difficulty"], mistake_attempt_id=attempt.device_attempt_id,
            due_at=completed_at + RETEST_DELAY, generated_at=completed_at,
            original_reason=reason, signals=signals[key],
        )
        if previous is None:
            concept.confidence_history.append(observation)
        else:
            concept.confidence_history = previous.confidence_history
            concept.retention = previous.retention
            concept.retention.interrupt()
            concept.failures = previous.failures
        concepts[key] = concept


def find_candidates(session, due, seen, account, profile, *, storage=None):
    # New checks may use only currently authorized, selected Library content.
    selections = select(LibrarySelection.set_id).where(
        LibrarySelection.student_account_id == account.id,
        LibrarySelection.study_profile_id == profile.id,
        LibrarySelection.status == "active",
    )
    packs = session.execute(
        latest_packs(account.id)
        .join(ContentVersion, ContentVersion.pack_id == QuestionPack.id)
        .add_columns(ContentVersion.data)
        .where(QuestionPack.subject.in_({concept.subject for concept in due.values()}))
        .where(QuestionPack.chapter.in_({concept.chapter for concept in due.values()}))
        .where(QuestionPack.set_id.in_(selections))
        .order_by(QuestionPack.id)
    )
    ranks = {}
    candidate_keys = defaultdict(set)
    mapping = annotations(storage) if storage is not None else {}
    for pack, data in packs:
        snapshot = enrich_snapshot(json.loads(data), mapping)
        for question in questions(snapshot):
            if (not question.get("correct_key") or "options" not in question
                    or question["id"] in EXCLUDED_QUESTION_IDS):
                continue
            key = concept_key(snapshot["set"], question)
            if key not in due:
                continue
            keys = question_keys(snapshot["set"], question)
            if seen.intersection(keys):
                continue
            concept = due[key]
            if not candidate_keys[key].intersection(keys):
                candidate_keys[key].update(keys)
                concept.candidate_count += 1
            rank = abs(question["difficulty"] - concept.difficulty)
            if key not in ranks or rank < ranks[key]:
                concept.candidate = (pack.id, question["id"])
                ranks[key] = rank

    if storage is not None:
        try:
            archive = json.loads(storage.get("jee-main-index.json"))
        except FileNotFoundError:
            archive = {"chapters": []}
        for chapter in archive.get("chapters", []):
            if not chapter_branch(chapter) or not any(
                concept.chapter == chapter["title"] and concept.subject == "JEE Main " + chapter["subject"]
                for concept in due.values()
            ):
                continue
            _, rows = archive_rows(storage, chapter["id"])
            for row in rows:
                snapshot = archive_snapshot(chapter, row, mapping)
                question = snapshot["questions"][0]
                key = concept_key(snapshot["set"], question)
                if key not in due:
                    continue
                keys = question_keys(snapshot["set"], question)
                if seen.intersection(keys):
                    continue
                concept = due[key]
                if not candidate_keys[key].intersection(keys):
                    candidate_keys[key].update(keys)
                    concept.candidate_count += 1
                rank = abs(question["difficulty"] - concept.difficulty)
                if key not in ranks or rank < ranks[key]:
                    concept.candidate = (ARCHIVE_PREFIX + chapter["id"], question["id"])
                    ranks[key] = rank



def recovery_analytics_view(session, account, profile, now, *, link_id=None, storage=None):
    concepts = recovery_concepts(session, account, profile, now, storage=storage)
    if link_id is None:
        link_id = session.scalar(select(ProfileDeviceLink.id).where(
            ProfileDeviceLink.study_profile_id == profile.id,
            ProfileDeviceLink.student_account_id == account.id,
            ProfileDeviceLink.status == "active",
        ).order_by(ProfileDeviceLink.created_at.desc()).limit(1))
    deliveries = dict(session.execute(
        select(LibrarySelection.set_id, ProfileContentDelivery.status)
        .join(ProfileContentDelivery, ProfileContentDelivery.selection_id == LibrarySelection.id)
        .where(LibrarySelection.study_profile_id == profile.id,
               LibrarySelection.status == "active",
               LibrarySelection.set_id.startswith("recovery-pi-"),
               ProfileContentDelivery.link_id == link_id,
               ProfileContentDelivery.operation == "install")
    ).all()) if link_id else {}
    recovery, retention = [], []
    active = profile.status == "active"
    policy = RecoveryPolicy()
    for key, concept in sorted(concepts.items(), key=lambda item: (-item[1].priority(now, policy), item[0])):
        pack = concept.pi_pack_id(profile.id, key)
        if pack is None and concept.draft_id:
            pack = next((set_id for set_id in deliveries if set_id.startswith(concept.pi_prefix(key))), None)
        fields = {"pi_status": deliveries.get(pack),
                  "pi_pack_id": pack if pack in deliveries else None}
        recovery_view = concept.view(key, now, active)
        recovery.append({**recovery_view, **(fields if not concept.verified_attempt_id else {}),
                         "can_send_to_pi": link_id is not None and bool(concept.candidate and isinstance(concept.candidate[0], int)) and recovery_view["can_start"]})
        view = concept.retention_view(key, now, active)
        if view:
            retention.append({**view, **(fields if view["stage"] else {}),
                              "can_send_to_pi": link_id is not None and bool(concept.candidate and isinstance(concept.candidate[0], int)) and view["can_start"]})
    return {"schema_version": 1, "study_profile_id": profile.id,
            "recovery": recovery, "retention": retention}
