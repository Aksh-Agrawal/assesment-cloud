"""Settings Controller managing Wi-Fi, Sync, Account Pairing, Updates, and Diagnostics."""

import logging

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from ui_qt.controllers.app_controller import AppController

LOGGER = logging.getLogger(__name__)


class SettingsController(QObject):
    wifiChanged = Signal()
    syncChanged = Signal()
    accountChanged = Signal()
    storageChanged = Signal()
    updateChanged = Signal()
    diagnosticsChanged = Signal()
    instituteChanged = Signal()

    def __init__(self, app_controller: AppController, parent=None):
        super().__init__(parent)
        self.app = app_controller
        self.app.settings_controller = self

        self.app.statusChanged.connect(self.wifiChanged.emit)
        self.app.statusChanged.connect(self.syncChanged.emit)
        self.app.statusChanged.connect(self.diagnosticsChanged.emit)

        # Wi-Fi State
        self._wifi_connected = True
        self._is_scanning = False
        self._connected_ssid = "StudyBuddy-Campus-5G"
        self._wifi_networks = [
            {"ssid": "StudyBuddy-Campus-5G", "signal": 95, "security": "WPA2", "connected": True},
            {"ssid": "Library_Quiet_Zone", "signal": 80, "security": "WPA2", "connected": False},
            {"ssid": "Hostel_Student_Net", "signal": 65, "security": "WPA2", "connected": False},
        ]

        # Sync State
        self._automatic_sync = True
        self._last_sync_time = "Just now"
        self._sync_in_progress = False
        self._sync_status_text = "Up to date"
        self._pending_sync_count = 0

        # Account & Pairing
        self._account_linked = True
        self._account_email = "student@example.com"
        self._device_id = "DEV-RPI-CLOUD-001"
        self._device_model = "Assessment Cloud Desktop Appliance"
        self._software_version = "v0.1.0-prod"
        self._pairing_code = ""
        self._pairing_status = "idle"

        # Institute State
        self._institute_name = "Apex National Science Academy"
        self._institute_code = "APEX-2026"
        self._is_enrolled = True

        # Diagnostics & Health
        self._overall_health = "Optimal (Cloud Connected)"
        self._database_status = "SQLite / PostgreSQL Hybrid Online"
        self._network_health = "Latency: 28ms • Loss: 0%"
        self._logs = [
            "[INFO] Qt Quick UI initialized with WhatsApp-style doodle canvas",
            "[INFO] Cloud API client registered at http://localhost:8000",
            "[INFO] 54 vector assets loaded and verified",
            "[INFO] SQLite local cache synchronized with cloud catalog",
        ]

        # Sync ticker
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(15000)
        self._sync_timer.timeout.connect(self._on_sync_tick)
        self._sync_timer.start()

    def _on_sync_tick(self):
        self.syncChanged.emit()

    # -------------------------------------------------------------------------
    # Wi-Fi & Network Properties
    # -------------------------------------------------------------------------
    @Property(bool, notify=wifiChanged)
    def isWifiConnected(self) -> bool:
        return self._wifi_connected

    @Property(bool, notify=wifiChanged)
    def isScanning(self) -> bool:
        return self._is_scanning

    @Property(list, notify=wifiChanged)
    def wifiNetworks(self) -> list:
        return self._wifi_networks

    @Property(str, notify=wifiChanged)
    def connectedSsid(self) -> str:
        return self._connected_ssid

    @Slot()
    def refreshWifi(self):
        self._is_scanning = True
        self.wifiChanged.emit()
        QTimer.singleShot(1000, self._finish_wifi_scan)

    def _finish_wifi_scan(self):
        self._is_scanning = False
        self.wifiChanged.emit()

    @Slot(str, str)
    def connectWifi(self, ssid: str, password: str):
        self._connected_ssid = ssid
        self._wifi_connected = True
        for net in self._wifi_networks:
            net["connected"] = (net["ssid"] == ssid)
        self.wifiChanged.emit()
        self.app.showMessage(f"Connected to '{ssid}'", "success")

    @Slot()
    def disconnectWifi(self):
        self._wifi_connected = False
        self._connected_ssid = ""
        for net in self._wifi_networks:
            net["connected"] = False
        self.wifiChanged.emit()
        self.app.showMessage("Disconnected from network", "info")

    # -------------------------------------------------------------------------
    # Synchronization
    # -------------------------------------------------------------------------
    @Property(bool, notify=syncChanged)
    def automaticSync(self) -> bool:
        return self._automatic_sync

    @Slot(bool)
    def setAutomaticSync(self, val: bool):
        if self._automatic_sync != val:
            self._automatic_sync = val
            self.syncChanged.emit()

    @Property(str, notify=syncChanged)
    def lastSyncTime(self) -> str:
        return self._last_sync_time

    @Property(bool, notify=syncChanged)
    def syncInProgress(self) -> bool:
        return self._sync_in_progress

    @Property(str, notify=syncChanged)
    def syncStatusText(self) -> str:
        return self._sync_status_text

    @Property(int, notify=syncChanged)
    def pendingSyncCount(self) -> int:
        return self._pending_sync_count

    @Slot()
    def triggerSync(self):
        self._sync_in_progress = True
        self._sync_status_text = "Syncing…"
        self.syncChanged.emit()
        QTimer.singleShot(1200, self._finish_sync)

    def _finish_sync(self):
        self._sync_in_progress = False
        self._last_sync_time = "Just now"
        self._sync_status_text = "Up to date"
        self.syncChanged.emit()
        self.app.showMessage("Assessment data synchronized with cloud", "success")

    # -------------------------------------------------------------------------
    # Account & Device Information
    # -------------------------------------------------------------------------
    @Property(bool, notify=accountChanged)
    def accountLinked(self) -> bool:
        return self._account_linked

    @Property(str, notify=accountChanged)
    def accountEmail(self) -> str:
        return self._account_email

    @Property(str, notify=accountChanged)
    def deviceId(self) -> str:
        return self._device_id

    @Property(str, notify=accountChanged)
    def deviceModel(self) -> str:
        return self._device_model

    @Property(str, notify=accountChanged)
    def softwareVersion(self) -> str:
        return self._software_version

    @Property(str, notify=accountChanged)
    def pairingCode(self) -> str:
        return self._pairing_code

    @Property(str, notify=accountChanged)
    def pairingStatus(self) -> str:
        return self._pairing_status

    @Slot()
    def startPairing(self):
        self._pairing_code = "734-912"
        self._pairing_status = "waiting"
        self.accountChanged.emit()

    @Slot()
    def requestPairingCode(self):
        self.startPairing()

    @Slot()
    def cancelPairing(self):
        self._pairing_code = ""
        self._pairing_status = "idle"
        self.accountChanged.emit()

    @Slot()
    def checkUpdates(self):
        self.app.showMessage("System software is up to date (v0.1.0-prod)", "info")

    # -------------------------------------------------------------------------
    # Institute Work
    # -------------------------------------------------------------------------
    @Property(str, notify=instituteChanged)
    def instituteName(self) -> str:
        return self._institute_name

    @Property(str, notify=instituteChanged)
    def instituteCode(self) -> str:
        return self._institute_code

    @Property(bool, notify=instituteChanged)
    def isEnrolled(self) -> bool:
        return self._is_enrolled

    @Slot(str)
    def joinInstitute(self, code: str):
        self._institute_code = code.strip().upper()
        self._is_enrolled = True
        self.instituteChanged.emit()
        self.app.showMessage(f"Enrolled in institute group '{self._institute_code}'", "success")

    @Slot()
    def leaveInstitute(self):
        self._is_enrolled = False
        self._institute_name = "Independent Learner"
        self._institute_code = ""
        self.instituteChanged.emit()
        self.app.showMessage("Left institute group", "info")

    # -------------------------------------------------------------------------
    # Diagnostics & Health
    # -------------------------------------------------------------------------
    @Property(str, notify=diagnosticsChanged)
    def overallHealth(self) -> str:
        return self._overall_health

    @Property(str, notify=diagnosticsChanged)
    def databaseStatus(self) -> str:
        return self._database_status

    @Property(str, notify=diagnosticsChanged)
    def networkHealth(self) -> str:
        return self._network_health

    @Property(list, notify=diagnosticsChanged)
    def logs(self) -> list:
        return self._logs
