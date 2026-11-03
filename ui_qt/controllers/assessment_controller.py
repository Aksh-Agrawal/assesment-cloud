"""Assessment Controller driving active test taking, scoring, review, and history."""

import logging
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ui_qt.controllers.app_controller import AppController

LOGGER = logging.getLogger(__name__)

SAMPLE_QUESTIONS = [
    {
        "id": "q1",
        "prompt": "Which organelle is primarily responsible for generating cellular ATP through oxidative phosphorylation?",
        "options": [
            {"key": "A", "text": "Mitochondrion (inner folding matrix)"},
            {"key": "B", "text": "Chloroplast (thylakoid membrane)"},
            {"key": "C", "text": "Ribosome (polypeptide synthesis)"},
            {"key": "D", "text": "Endoplasmic reticulum"},
        ],
        "correctKey": "A",
        "explanation": "Mitochondria generate the majority of cellular adenosine triphosphate (ATP) via the electron transport chain on the inner mitochondrial membrane (cristae).",
    },
    {
        "id": "q2",
        "prompt": "Which lipid bilayer component regulates plasma membrane fluidity at varying physiological temperatures?",
        "options": [
            {"key": "A", "text": "Glycoprotein"},
            {"key": "B", "text": "Cholesterol"},
            {"key": "C", "text": "Phosphatidylserine"},
            {"key": "D", "text": "Sphingomyelin"},
        ],
        "correctKey": "B",
        "explanation": "Cholesterol acts as a bidirectional membrane fluidity buffer: preventing tight packing of fatty acid chains at low temperatures and restricting excessive movement at high temperatures.",
    },
    {
        "id": "q3",
        "prompt": "During DNA replication, which enzyme unwinds the double helix at the replication fork?",
        "options": [
            {"key": "A", "text": "DNA Polymerase III"},
            {"key": "B", "text": "DNA Helicase"},
            {"key": "C", "text": "Topoisomerase (Gyrase)"},
            {"key": "D", "text": "DNA Ligase"},
        ],
        "correctKey": "B",
        "explanation": "DNA Helicase breaks the hydrogen bonds between complementary base pairs to separate the parental strands at the replication fork.",
    },
]


class AssessmentController(QObject):
    questionChanged = Signal()
    timerChanged = Signal()
    navigatorChanged = Signal()
    resultChanged = Signal()
    reviewChanged = Signal()
    historyChanged = Signal()

    def __init__(self, app_controller: AppController, parent=None):
        super().__init__(parent)
        self.app = app_controller
        self.app.assessment_controller = self

        self._active = False
        self._subject = "Biology"
        self._chapter = "Cell Biology"
        self._pack_title = "Cell Biology Mastery"
        self._questions = list(SAMPLE_QUESTIONS)
        self._current_index = 0
        self._answers: dict[int, str] = {}
        self._confidence: dict[int, str] = {}
        self._flagged: set[int] = set()

        self._timer_enabled = True
        self._remaining_seconds = 600  # 10 minutes
        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._on_timer_tick)

        # Review & History
        self._history_items = [
            {
                "id": "att-1",
                "subject": "Biology",
                "chapter": "Cell Biology",
                "completedAt": "Today, 10:45 AM",
                "score": 4,
                "scoreMax": 4,
                "percentage": 100,
                "synced": True,
            },
            {
                "id": "att-2",
                "subject": "Chemistry",
                "chapter": "Chemical Bonding",
                "completedAt": "Yesterday, 4:15 PM",
                "score": 8,
                "scoreMax": 10,
                "percentage": 80,
                "synced": True,
            },
        ]

    def resetProfileState(self):
        self._timer.stop()
        self._active = False
        self._current_index = 0
        self._answers.clear()
        self._confidence.clear()
        self._flagged.clear()
        self.questionChanged.emit()
        self.timerChanged.emit()
        self.navigatorChanged.emit()

    def loadPack(self, pack: dict[str, Any]):
        self._subject = pack.get("subject", "Biology")
        self._chapter = pack.get("chapter", "Cell Biology")
        self._pack_title = pack.get("title", "Practice Pack")
        self._active = True
        self._current_index = 0
        self._answers.clear()
        self._confidence.clear()
        self._flagged.clear()
        self._remaining_seconds = pack.get("durationMinutes", 10) * 60
        self._timer.start()
        self.questionChanged.emit()
        self.timerChanged.emit()
        self.navigatorChanged.emit()

    def _on_timer_tick(self):
        if self._remaining_seconds > 0:
            self._remaining_seconds -= 1
            self.timerChanged.emit()
        else:
            self._timer.stop()
            self.confirmSubmit()

    # -------------------------------------------------------------------------
    # Active Assessment Properties
    # -------------------------------------------------------------------------
    @Property(bool, notify=questionChanged)
    def isActive(self) -> bool:
        return self._active

    @Property(str, notify=questionChanged)
    def subject(self) -> str:
        return self._subject

    @Property(str, notify=questionChanged)
    def chapter(self) -> str:
        return self._chapter

    @Property(str, notify=questionChanged)
    def packTitle(self) -> str:
        return self._pack_title

    @Property(int, notify=questionChanged)
    def questionIndex(self) -> int:
        return self._current_index + 1

    @Property(int, notify=questionChanged)
    def totalQuestions(self) -> int:
        return len(self._questions)

    @Property(str, notify=questionChanged)
    def questionText(self) -> str:
        if 0 <= self._current_index < len(self._questions):
            return self._questions[self._current_index]["prompt"]
        return ""

    @Property(list, notify=questionChanged)
    def options(self) -> list:
        if not (0 <= self._current_index < len(self._questions)):
            return []
        q = self._questions[self._current_index]
        sel = self._answers.get(self._current_index, "")
        return [
            {
                "key": opt["key"],
                "text": opt["text"],
                "selected": (opt["key"] == sel),
            }
            for opt in q["options"]
        ]

    @Property(str, notify=questionChanged)
    def selectedOption(self) -> str:
        return self._answers.get(self._current_index, "")

    @Property(str, notify=questionChanged)
    def selectedConfidence(self) -> str:
        return self._confidence.get(self._current_index, "")

    @Property(bool, notify=questionChanged)
    def isMarkedForReview(self) -> bool:
        return self._current_index in self._flagged

    @Property(bool, notify=timerChanged)
    def timerEnabled(self) -> bool:
        return self._timer_enabled

    @Property(int, notify=timerChanged)
    def remainingSeconds(self) -> int:
        return self._remaining_seconds

    @Property(str, notify=timerChanged)
    def timerFormatted(self) -> str:
        mins = self._remaining_seconds // 60
        secs = self._remaining_seconds % 60
        return f"{mins:02d}:{secs:02d}"

    # -------------------------------------------------------------------------
    # Actions & Interactions
    # -------------------------------------------------------------------------
    @Slot(str)
    def selectOption(self, key: str):
        self._answers[self._current_index] = key
        self.questionChanged.emit()
        self.navigatorChanged.emit()
        # Prompt confidence if newly answered
        if self._current_index not in self._confidence:
            self.app.navigate("confidence")

    @Slot(str)
    def setConfidence(self, level: str):
        self._confidence[self._current_index] = level
        self.questionChanged.emit()
        self.app.navigate("question")

    @Slot()
    def toggleMarkReview(self):
        if self._current_index in self._flagged:
            self._flagged.remove(self._current_index)
        else:
            self._flagged.add(self._current_index)
        self.questionChanged.emit()
        self.navigatorChanged.emit()

    @Slot()
    def nextQuestion(self):
        if self._current_index < len(self._questions) - 1:
            self._current_index += 1
            self.questionChanged.emit()

    @Slot()
    def previousQuestion(self):
        if self._current_index > 0:
            self._current_index -= 1
            self.questionChanged.emit()

    @Slot(int)
    def goToQuestion(self, index: int):
        target = index - 1 if index >= 1 else index
        if 0 <= target < len(self._questions):
            self._current_index = target
            self.questionChanged.emit()
            self.app.navigate("question")

    # -------------------------------------------------------------------------
    # Navigator & Submission
    # -------------------------------------------------------------------------
    @Property(int, notify=navigatorChanged)
    def answeredCount(self) -> int:
        return len(self._answers)

    @Property(int, notify=navigatorChanged)
    def unansweredCount(self) -> int:
        return len(self._questions) - len(self._answers)

    @Property(int, notify=navigatorChanged)
    def markedCount(self) -> int:
        return len(self._flagged)

    @Slot()
    def requestSubmit(self):
        self.app.navigate("submit_confirm")

    @Slot()
    def cancelSubmit(self):
        self.app.navigate("question")

    @Slot()
    def confirmSubmit(self):
        self._timer.stop()
        self._active = False
        self.resultChanged.emit()
        self.reviewChanged.emit()
        self.app.navigate("result")

    @Slot()
    def pauseAndExit(self):
        self._timer.stop()
        self._active = False
        self.app.goHome()

    # -------------------------------------------------------------------------
    # Results & Review
    # -------------------------------------------------------------------------
    @Property(float, notify=resultChanged)
    def score(self) -> float:
        correct = 0
        for idx, q in enumerate(self._questions):
            if self._answers.get(idx) == q["correctKey"]:
                correct += 1
        return float(correct)

    @Property(float, notify=resultChanged)
    def scoreMax(self) -> float:
        return float(len(self._questions))

    @Property(float, notify=resultChanged)
    def percentage(self) -> float:
        return (self.score / self.scoreMax * 100.0) if self.scoreMax > 0 else 0.0

    @Property(int, notify=resultChanged)
    def scorePercent(self) -> int:
        return round(self.percentage)

    @Property(dict, notify=resultChanged)
    def confidenceBreakdown(self) -> dict:
        sure = sum(1 for c in self._confidence.values() if c == "sure")
        not_sure = sum(1 for c in self._confidence.values() if c == "not_sure")
        guessing = sum(1 for c in self._confidence.values() if c == "guessing")
        return {"sure": sure, "not_sure": not_sure, "guessing": guessing}

    @Property(list, notify=reviewChanged)
    def reviewItems(self) -> list:
        items = []
        for idx, q in enumerate(self._questions):
            user_key = self._answers.get(idx, "")
            is_correct = (user_key == q["correctKey"])
            sel_opt = next((o["text"] for o in q["options"] if o["key"] == user_key), "Skipped")
            corr_opt = next((o["text"] for o in q["options"] if o["key"] == q["correctKey"]), "")
            items.append({
                "index": idx + 1,
                "question": q["prompt"],
                "prompt": q["prompt"],
                "selectedKey": user_key,
                "selectedText": f"{user_key}. {sel_opt}" if user_key else "Skipped",
                "correctKey": q["correctKey"],
                "correctText": f"{q['correctKey']}. {corr_opt}",
                "isCorrect": is_correct,
                "explanation": q["explanation"],
                "isFlagged": idx in self._flagged,
                "confidence": self._confidence.get(idx, "unrated"),
                "options": q["options"],
            })
        return items

    @Property(list, notify=historyChanged)
    def historyItems(self) -> list:
        return self._history_items
