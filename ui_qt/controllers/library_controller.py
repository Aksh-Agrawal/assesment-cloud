"""Library Controller for subjects, chapters, and assessment packs."""

import logging

from PySide6.QtCore import Property, QObject, Signal, Slot

from ui_qt.controllers.app_controller import AppController

LOGGER = logging.getLogger(__name__)

# Canonical subjects and sample packs
SAMPLE_PACKS = [
    {
        "id": "pack-bio-cell-1",
        "subject": "Biology",
        "chapter": "Cell: The Unit of Life",
        "title": "Cell Biology Mastery",
        "description": "20 NEET-standard questions covering organelle functions, membranes, and cellular respiration.",
        "questionCount": 20,
        "durationMinutes": 25,
        "isDownloaded": True,
        "downloadState": "ready",
        "progress": 0.05,
    },
    {
        "id": "pack-bio-genetics-1",
        "subject": "Biology",
        "chapter": "Genetics & Inheritance",
        "title": "Mendelian Principles & DNA",
        "description": "Comprehensive practice on monohybrid crosses, sex linkage, and molecular replication.",
        "questionCount": 25,
        "durationMinutes": 30,
        "isDownloaded": True,
        "downloadState": "ready",
        "progress": 0.0,
    },
    {
        "id": "pack-chem-bonding-1",
        "subject": "Chemistry",
        "chapter": "Chemical Bonding",
        "title": "Molecular Orbital & VSEPR",
        "description": "Rigorous questions on hybridisation, dipole moments, and ionic vs covalent character.",
        "questionCount": 20,
        "durationMinutes": 30,
        "isDownloaded": True,
        "downloadState": "ready",
        "progress": 0.0,
    },
    {
        "id": "pack-chem-thermo-1",
        "subject": "Chemistry",
        "chapter": "Thermodynamics",
        "title": "Enthalpy & Entropy Basics",
        "description": "First and second law calculations, Gibbs free energy, and spontaneous reactions.",
        "questionCount": 15,
        "durationMinutes": 20,
        "isDownloaded": False,
        "downloadState": "not_downloaded",
        "progress": 0.0,
    },
    {
        "id": "pack-math-calculus-1",
        "subject": "Mathematics",
        "chapter": "Calculus",
        "title": "Limits, Continuity & Derivatives",
        "description": "Standard JEE calculus drills with step-by-step evaluation checks.",
        "questionCount": 20,
        "durationMinutes": 35,
        "isDownloaded": True,
        "downloadState": "ready",
        "progress": 0.0,
    },
]


class LibraryController(QObject):
    catalogChanged = Signal()
    selectionChanged = Signal()
    resumeStateChanged = Signal()
    searchQueryChanged = Signal()

    def __init__(self, app_controller: AppController, parent=None):
        super().__init__(parent)
        self.app = app_controller
        self.app.library_controller = self

        self._packs = list(SAMPLE_PACKS)
        self._selected_subject = "Biology"
        self._selected_chapter = "Cell: The Unit of Life"
        self._selected_pack_id = "pack-bio-cell-1"
        self._search_query = ""

        # Resume state
        self._can_resume = True
        self._resume_title = "Biology / Cell: The Unit of Life"

    def resetForProfile(self):
        self._selected_subject = "Biology"
        self._selected_chapter = "Cell: The Unit of Life"
        self._selected_pack_id = "pack-bio-cell-1"
        self.selectionChanged.emit()
        self.resumeStateChanged.emit()

    @Property(list, notify=catalogChanged)
    def subjects(self) -> list:
        unique_subs = []
        for p in self._packs:
            if p["subject"] not in unique_subs:
                unique_subs.append(p["subject"])
        return unique_subs if unique_subs else ["Biology", "Chemistry", "Mathematics"]

    @Property(str, notify=selectionChanged)
    def selectedSubject(self) -> str:
        return self._selected_subject

    @Slot(str)
    def selectSubject(self, name: str):
        if name != self._selected_subject:
            self._selected_subject = name
            chaps = self.chapters
            self._selected_chapter = chaps[0] if chaps else ""
            packs = self.packs
            self._selected_pack_id = packs[0]["id"] if packs else ""
            self.selectionChanged.emit()

    @Property(list, notify=selectionChanged)
    def chapters(self) -> list:
        chaps = []
        for p in self._packs:
            if p["subject"] == self._selected_subject and p["chapter"] not in chaps:
                chaps.append(p["chapter"])
        return chaps if chaps else ["General Practice"]

    @Property(str, notify=selectionChanged)
    def selectedChapter(self) -> str:
        return self._selected_chapter

    @Slot(str)
    def selectChapter(self, name: str):
        if name != self._selected_chapter:
            self._selected_chapter = name
            packs = self.packs
            self._selected_pack_id = packs[0]["id"] if packs else ""
            self.selectionChanged.emit()

    @Property(list, notify=selectionChanged)
    def packs(self) -> list:
        res = []
        for p in self._packs:
            if p["subject"] == self._selected_subject and p["chapter"] == self._selected_chapter:
                if not self._search_query or self._search_query.lower() in p["title"].lower():
                    res.append(p)
        return res

    @Property(dict, notify=selectionChanged)
    def selectedPack(self) -> dict:
        for p in self._packs:
            if p["id"] == self._selected_pack_id:
                return p
        return self._packs[0] if self._packs else {}

    @Slot(str)
    def selectPack(self, pack_id: str):
        self._selected_pack_id = pack_id
        for p in self._packs:
            if p["id"] == pack_id:
                self._selected_subject = p["subject"]
                self._selected_chapter = p["chapter"]
                break
        self.selectionChanged.emit()

    @Property(bool, notify=resumeStateChanged)
    def canResume(self) -> bool:
        return self._can_resume

    @Property(str, notify=resumeStateChanged)
    def resumeTitle(self) -> str:
        return self._resume_title

    @Property(int, notify=resumeStateChanged)
    def resumeAnswered(self) -> int:
        return 1

    @Property(int, notify=resumeStateChanged)
    def resumeTotal(self) -> int:
        return 20

    @Property(str, notify=searchQueryChanged)
    def searchQuery(self) -> str:
        return self._search_query

    @Slot(str)
    def setSearchQuery(self, query: str):
        if query != self._search_query:
            self._search_query = query
            self.searchQueryChanged.emit()
            self.selectionChanged.emit()

    @Slot()
    @Slot(str)
    def startTest(self, pack_id: str = ""):
        target_id = pack_id or self._selected_pack_id
        pack = next((p for p in self._packs if p["id"] == target_id), self.selectedPack)
        if self.app.assessment_controller:
            self.app.assessment_controller.loadPack(pack)
        self.app.navigate("test_setup")

    @Slot()
    def resumeTest(self):
        pack = self.selectedPack
        if self.app.assessment_controller:
            self.app.assessment_controller.loadPack(pack)
            self.app.navigate("question")

    @Slot(str)
    def downloadPack(self, pack_id: str):
        for p in self._packs:
            if p["id"] == pack_id:
                p["isDownloaded"] = True
                p["downloadState"] = "ready"
                break
        self.selectionChanged.emit()
        self.app.showMessage("Question pack downloaded successfully", "success")
