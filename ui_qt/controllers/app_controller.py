"""Central Application Controller bridging cloud and device services to QML views."""

import logging
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ui_qt.controllers.cloud_client import CloudClient

LOGGER = logging.getLogger(__name__)


class AppController(QObject):
    screenChanged = Signal()
    activeProfileChanged = Signal()
    statusChanged = Signal()
    messageChanged = Signal()
    startupProgressChanged = Signal()
    keyboardVisibilityChanged = Signal()
    keyboardSubmitted = Signal(str)

    def __init__(self, base_url: str = "http://localhost:8000", parent=None):
        super().__init__(parent)
        self.cloud_client = CloudClient(base_url)

        self._screen = "startup"
        self._screen_history: list[str] = []
        self._message = ""
        self._notification_type = "info"

        # Virtual Keyboard State
        self._keyboard_visible = False
        self._keyboard_target = ""
        self._keyboard_text = ""
        self._keyboard_is_password = False

        # Status & Network
        self._is_online = True
        self._network_label = "Checking…"
        self._sync_label = "Up to date"

        # Active Profile Info
        self._active_profile_name = "Development Student"
        self._active_profile_grade = "Grade 11 • Biology"

        # Sub-controllers (attached during initialization)
        self.profile_controller: Any = None
        self.library_controller: Any = None
        self.assessment_controller: Any = None
        self.settings_controller: Any = None

        # Startup sequence state
        self._startup_progress = 0.0
        self._startup_status = "Initializing Student Assessment Cloud Client…"
        self._startup_detail = "Verifying cloud service and local storage"
        self._is_checking = True
        self._startup_step = 0

        # Background timer to advance startup
        self._startup_timer = QTimer(self)
        self._startup_timer.setInterval(250)
        self._startup_timer.timeout.connect(self._on_startup_tick)
        self._startup_timer.start()

        # Network status polling timer
        self._network_timer = QTimer(self)
        self._network_timer.setInterval(10000)
        self._network_timer.timeout.connect(self._poll_network)
        self._network_timer.start()

    def _on_startup_tick(self):
        self._startup_step += 1
        if self._startup_step == 1:
            self._startup_progress = 0.35
            self._startup_status = "Connecting to Cloud Assessment Service…"
            self._startup_detail = "Target: " + self.cloud_client.base_url
            self.startupProgressChanged.emit()
        elif self._startup_step == 2:
            self._startup_progress = 0.75
            self._startup_status = "Synchronizing Question Library Catalog…"
            self._startup_detail = "Loading subjects, chapters, and question sets"
            self.startupProgressChanged.emit()
        elif self._startup_step >= 3:
            self._startup_timer.stop()
            self._startup_progress = 1.0
            self._startup_status = "Ready"
            self._startup_detail = "System initialized successfully"
            self._is_checking = False
            self.startupProgressChanged.emit()
            self._poll_network()
            # Advance to home screen
            self.navigate("home")

    def _poll_network(self):
        health = self.cloud_client.check_health()
        if health.get("status") == "healthy" or health.get("status") == "ok":
            self._is_online = True
            self._network_label = "Online"
        else:
            self._is_online = False
            self._network_label = "Offline"
        self.statusChanged.emit()

    # -------------------------------------------------------------------------
    # Screen Router & Navigation
    # -------------------------------------------------------------------------
    @Property(str, notify=screenChanged)
    def screen(self) -> str:
        return self._screen

    @Slot(str)
    def navigate(self, screen_name: str):
        if screen_name == self._screen:
            return
        if self._screen not in {"startup", "recovery"}:
            self._screen_history.append(self._screen)
        self._screen = screen_name
        self.screenChanged.emit()

    @Slot()
    def goHome(self):
        self._screen_history.clear()
        self._screen = "home"
        self.screenChanged.emit()

    @Slot(str)
    def triggerAction(self, action_name: str):
        if action_name == "ACTION_HOME":
            self.goHome()
        elif action_name == "ACTION_BACK":
            if self._screen_history:
                self._screen = self._screen_history.pop()
                self.screenChanged.emit()
            else:
                self.goHome()

    # -------------------------------------------------------------------------
    # Status & Profile Properties
    # -------------------------------------------------------------------------
    @Property(str, notify=activeProfileChanged)
    def activeProfileName(self) -> str:
        return self._active_profile_name

    @activeProfileName.setter
    def activeProfileName(self, name: str):
        if self._active_profile_name != name:
            self._active_profile_name = name
            self.activeProfileChanged.emit()

    @Property(str, notify=activeProfileChanged)
    def activeProfileGrade(self) -> str:
        return self._active_profile_grade

    @activeProfileGrade.setter
    def activeProfileGrade(self, grade: str):
        if self._active_profile_grade != grade:
            self._active_profile_grade = grade
            self.activeProfileChanged.emit()

    @Property(str, notify=statusChanged)
    def networkLabel(self) -> str:
        return self._network_label

    @Property(str, notify=statusChanged)
    def syncLabel(self) -> str:
        return self._sync_label

    @Property(bool, notify=statusChanged)
    def isOnline(self) -> bool:
        return self._is_online

    @Property(bool)
    def isAssessmentActive(self) -> bool:
        if self.assessment_controller:
            return bool(getattr(self.assessment_controller, "isActive", False))
        return False

    # -------------------------------------------------------------------------
    # Messages & Notifications
    # -------------------------------------------------------------------------
    @Property(str, notify=messageChanged)
    def message(self) -> str:
        return self._message

    @Property(str, notify=messageChanged)
    def notificationType(self) -> str:
        return self._notification_type

    @Slot()
    def clearMessage(self):
        if self._message:
            self._message = ""
            self.messageChanged.emit()

    @Slot(str)
    @Slot(str, str)
    def showMessage(self, msg: str, notif_type: str = "info"):
        self._message = msg
        self._notification_type = notif_type
        self.messageChanged.emit()

    # -------------------------------------------------------------------------
    # Startup Sequence Properties
    # -------------------------------------------------------------------------
    @Property(float, notify=startupProgressChanged)
    def startupProgress(self) -> float:
        return self._startup_progress

    @Property(str, notify=startupProgressChanged)
    def startupStatusText(self) -> str:
        return self._startup_status

    @Property(str, notify=startupProgressChanged)
    def startupDetailText(self) -> str:
        return self._startup_detail

    @Property(bool, notify=startupProgressChanged)
    def isChecking(self) -> bool:
        return self._is_checking

    @Slot()
    def advanceStartup(self):
        self._startup_timer.stop()
        self._startup_progress = 1.0
        self._is_checking = False
        self.startupProgressChanged.emit()
        self.navigate("home")

    # -------------------------------------------------------------------------
    # Virtual Keyboard
    # -------------------------------------------------------------------------
    @Property(bool, notify=keyboardVisibilityChanged)
    def keyboardVisible(self) -> bool:
        return self._keyboard_visible

    @Property(str, notify=keyboardVisibilityChanged)
    def keyboardTarget(self) -> str:
        return self._keyboard_target

    @Property(str, notify=keyboardVisibilityChanged)
    def keyboardText(self) -> str:
        return self._keyboard_text

    @Property(bool, notify=keyboardVisibilityChanged)
    def keyboardIsPassword(self) -> bool:
        return self._keyboard_is_password

    @Slot(str)
    @Slot(str, str)
    @Slot(str, str, bool)
    def openKeyboard(self, target: str, initial_text: str = "", is_password: bool = False):
        self._keyboard_target = target
        self._keyboard_text = initial_text
        self._keyboard_is_password = is_password
        self._keyboard_visible = True
        self.keyboardVisibilityChanged.emit()

    @Slot()
    def closeKeyboard(self):
        if self._keyboard_visible:
            self._keyboard_visible = False
            self.keyboardVisibilityChanged.emit()

    @Slot(str)
    def handleVirtualKeyPress(self, key: str):
        if key == "BACKSPACE":
            if self._keyboard_text:
                self._keyboard_text = self._keyboard_text[:-1]
                self.keyboardVisibilityChanged.emit()
        elif key == "SPACE":
            self._keyboard_text += " "
            self.keyboardVisibilityChanged.emit()
        elif key == "ENTER":
            submitted = self._keyboard_text
            self.closeKeyboard()
            self.keyboardSubmitted.emit(submitted)
        elif len(key) == 1:
            self._keyboard_text += key
            self.keyboardVisibilityChanged.emit()

    @Slot(str)
    def submitKeyboard(self, text: str):
        self._keyboard_text = text
        self.closeKeyboard()
        self.keyboardSubmitted.emit(text)

    def close(self):
        self._startup_timer.stop()
        self._network_timer.stop()
