"""Schedule and replay delayed retrieval using completed recovery evidence."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from backend.app.services.practice import fingerprint

CHECKPOINTS = (3, 7, 21)
RETRY_DELAY = timedelta(days=3)
MINIMUM_SPACING = timedelta(days=1)


@dataclass
class Retention:
    anchor: datetime | None = None
    verified_attempt_id: UUID | None = None
    next_index: int = 0
    due_at: datetime | None = None
    history: list = field(default_factory=list)
    reinforced: bool = False

    @property
    def day(self):
        return CHECKPOINTS[self.next_index] if self.due_at is not None else None

    def stage(self, concept_key):
        if self.day is None:
            return None
        return fingerprint([concept_key, str(self.verified_attempt_id), self.day])

    def begin(self, attempt_id, completed_at):
        self.anchor = completed_at
        self.verified_attempt_id = attempt_id
        self.next_index = 0
        self.due_at = completed_at + timedelta(days=CHECKPOINTS[0])
        self.reinforced = False

    def record(self, concept_key, observation, started_at, passed):
        stage = self.stage(concept_key)
        if (stage is None or started_at < self.due_at
                or any(event["attempt_id"] == observation.attempt_id for event in self.history)):
            return
        self.history.append({
            "id": stage,
            "day": self.day,
            "due_at": self.due_at,
            "completed_at": observation.completed_at,
            "attempt_id": observation.attempt_id,
            "question_id": observation.question_id,
            "confidence": observation.confidence,
            "is_correct": observation.is_correct,
            "passed": passed,
        })
        self.next_index += 1
        self.due_at = None
        if not passed:
            self.reinforced = True
        elif self.next_index < len(CHECKPOINTS):
            self.due_at = max(
                self.anchor + timedelta(days=CHECKPOINTS[self.next_index]),
                observation.completed_at + MINIMUM_SPACING,
            )

    def interrupt(self):
        # A new gap can send the topic back to recovery before a scheduled check.
        if self.anchor is not None:
            self.due_at = None
            self.reinforced = True

    def view(self, now):
        if self.reinforced:
            status = "reinforcement"
        elif self.due_at is None:
            status = "retained"
        else:
            status = "due" if self.due_at <= now else "upcoming"
        return {"status": status, "day": self.day, "due_at": self.due_at,
                "history": list(self.history), "verified_at": self.anchor,
                "overdue": status == "due" and self.due_at < now,
                "failed_reviews": sum(not event["passed"] for event in self.history),
                "completed_reviews": len(self.history)}
