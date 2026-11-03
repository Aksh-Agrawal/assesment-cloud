"""Profile Controller for Student StudyProfile selection, creation, and PIN unlock."""

import logging
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from ui_qt.controllers.app_controller import AppController

LOGGER = logging.getLogger(__name__)


class ProfileController(QObject):
    profilesChanged = Signal()
    pinStateChanged = Signal()

    def __init__(self, app_controller: AppController, parent=None):
        super().__init__(parent)
        self.app = app_controller
        self.app.profile_controller = self

        self._switch_mode = False
        self._pending_profile_id: str | None = None
        self._pin_locked = False
        self._pin_error = ""

        # Default local study profiles
        self._profiles = [
            {
                "index": 0,
                "id": "prof-neet-bio",
                "name": "Development Student",
                "grade": "Grade 11 • Biology",
                "isActive": True,
                "hasPin": False,
                "ownershipState": "owned",
            },
            {
                "index": 1,
                "id": "prof-jee-math",
                "name": "Alex Kumar",
                "grade": "NEET Preparation",
                "isActive": False,
                "hasPin": True,
                "pin": "1234",
                "ownershipState": "owned",
            },
        ]

    @Property(bool, notify=profilesChanged)
    def switchMode(self) -> bool:
        return self._switch_mode

    @Slot()
    def switchProfile(self):
        if self.app.isAssessmentActive:
            return
        self._switch_mode = True
        self._pin_locked = False
        self.profilesChanged.emit()
        self.app.navigate("profile_picker")

    @Slot()
    def cancelSwitch(self):
        self.cancelPin()
        self._switch_mode = False
        self.profilesChanged.emit()
        self.app.goHome()

    @Property(list, notify=profilesChanged)
    def profiles(self) -> list:
        return self._profiles

    @Property(int, notify=profilesChanged)
    def profileCount(self) -> int:
        return len(self._profiles)

    @Property(bool, notify=profilesChanged)
    def canAddProfile(self) -> bool:
        return len(self._profiles) < 4

    @Property(bool, notify=pinStateChanged)
    def pinLocked(self) -> bool:
        return self._pin_locked

    @Property(str, notify=pinStateChanged)
    def pinProfileName(self) -> str:
        p = next((p for p in self._profiles if p["id"] == self._pending_profile_id), None)
        return p["name"] if p else "Student"

    @Property(str, notify=pinStateChanged)
    def pinError(self) -> str:
        return self._pin_error

    @Slot(int)
    def selectProfile(self, index: int):
        if not (0 <= index < len(self._profiles)):
            return
        self.selectProfileId(self._profiles[index]["id"])

    @Slot(str)
    def selectProfileId(self, profile_id: str):
        target = next((p for p in self._profiles if p["id"] == profile_id), None)
        if not target:
            return

        if target.get("hasPin"):
            self._pending_profile_id = profile_id
            self._pin_locked = True
            self._pin_error = ""
            self.pinStateChanged.emit()
            return

        self._activate_profile(target)

    def _activate_profile(self, target: dict[str, Any]):
        for p in self._profiles:
            p["isActive"] = (p["id"] == target["id"])
        self.app.activeProfileName = target["name"]
        self.app.activeProfileGrade = target.get("grade", "")
        self._switch_mode = False
        self._pin_locked = False
        self.profilesChanged.emit()
        self.pinStateChanged.emit()

        if self.app.library_controller:
            self.app.library_controller.resetForProfile()
        if self.app.assessment_controller:
            self.app.assessment_controller.resetProfileState()

        self.app.goHome()

    @Slot(str)
    def verifyPin(self, pin: str):
        target = next((p for p in self._profiles if p["id"] == self._pending_profile_id), None)
        if not target:
            self.cancelPin()
            return

        expected_pin = target.get("pin", "1234")
        if pin == expected_pin:
            self._activate_profile(target)
        else:
            self._pin_error = "Incorrect PIN. Try again."
            self.pinStateChanged.emit()

    @Slot()
    def cancelPin(self):
        self._pending_profile_id = None
        self._pin_locked = False
        self._pin_error = ""
        self.pinStateChanged.emit()

    @Slot(str, str)
    def createProfile(self, name: str, grade: str):
        name = name.strip()
        if not name:
            self.app.showMessage("Profile name cannot be empty", "error")
            return

        new_id = f"prof-{len(self._profiles) + 1}"
        new_prof = {
            "index": len(self._profiles),
            "id": new_id,
            "name": name,
            "grade": grade.strip(),
            "isActive": False,
            "hasPin": False,
            "ownershipState": "owned",
        }
        self._profiles.append(new_prof)
        self.profilesChanged.emit()
        self._activate_profile(new_prof)
        self.app.showMessage(f"Profile '{name}' created successfully", "success")
