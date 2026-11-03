"""Tests for startup-cloud/ui_qt controllers, components, and QML screens."""

import os
from pathlib import Path

import pytest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QSG_RENDER_LOOP"] = "basic"

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine, QQmlComponent

from ui_qt.controllers.app_controller import AppController
from ui_qt.controllers.assessment_controller import AssessmentController
from ui_qt.controllers.library_controller import LibraryController
from ui_qt.controllers.profile_controller import ProfileController
from ui_qt.controllers.settings_controller import SettingsController


@pytest.fixture(scope="session")
def qapp():
    return QGuiApplication.instance() or QGuiApplication([])


@pytest.fixture
def controllers():
    app_ctrl = AppController("http://localhost:8000")
    prof_ctrl = ProfileController(app_ctrl)
    lib_ctrl = LibraryController(app_ctrl)
    assess_ctrl = AssessmentController(app_ctrl)
    settings_ctrl = SettingsController(app_ctrl)
    return {
        "app": app_ctrl,
        "profile": prof_ctrl,
        "library": lib_ctrl,
        "assessment": assess_ctrl,
        "settings": settings_ctrl,
    }


def test_app_controller_navigation(controllers):
    app = controllers["app"]
    assert app.screen == "startup"
    app.advanceStartup()
    assert app.screen == "home"

    app.navigate("subjects")
    assert app.screen == "subjects"

    app.triggerAction("ACTION_BACK")
    assert app.screen == "home"


def test_profile_controller(controllers):
    prof = controllers["profile"]
    app = controllers["app"]
    assert prof.profileCount >= 1
    assert prof.canAddProfile is True

    prof.createProfile("Test Student", "Grade 12")
    assert app.activeProfileName == "Test Student"
    assert app.activeProfileGrade == "Grade 12"


def test_library_controller(controllers):
    lib = controllers["library"]
    assert "Biology" in lib.subjects
    lib.selectSubject("Biology")
    assert lib.selectedSubject == "Biology"
    assert len(lib.chapters) >= 1
    assert len(lib.packs) >= 1


def test_assessment_controller_lifecycle(controllers):
    lib = controllers["library"]
    assess = controllers["assessment"]

    pack = lib.selectedPack
    assess.loadPack(pack)
    assert assess.isActive is True
    assert assess.questionIndex == 1
    assert assess.totalQuestions >= 1

    # Select option A
    assess.selectOption("A")
    assert assess.selectedOption == "A"
    assert assess.answeredCount == 1

    # Rate confidence
    assess.setConfidence("sure")
    assert assess.selectedConfidence == "sure"

    # Toggle review flag
    assess.toggleMarkReview()
    assert assess.isMarkedForReview is True
    assert assess.markedCount == 1

    # Submit
    assess.confirmSubmit()
    assert assess.isActive is False
    assert assess.score >= 0
    assert assess.scorePercent >= 0
    assert len(assess.reviewItems) >= 1


def test_settings_controller(controllers):
    settings = controllers["settings"]
    assert settings.isWifiConnected is True
    assert len(settings.wifiNetworks) >= 1
    assert settings.overallHealth != ""


def test_qml_app_engine_loads_all_screens(qapp, controllers):
    engine = QQmlApplicationEngine()
    qml_dir = Path(__file__).resolve().parents[1] / "ui_qt/qml"
    engine.addImportPath(str(qml_dir))

    ctx = engine.rootContext()
    ctx.setContextProperty("appController", controllers["app"])
    ctx.setContextProperty("profileController", controllers["profile"])
    ctx.setContextProperty("libraryController", controllers["library"])
    ctx.setContextProperty("assessmentController", controllers["assessment"])
    ctx.setContextProperty("settingsController", controllers["settings"])

    main_qml = qml_dir / "App.qml"
    engine.load(QUrl.fromLocalFile(str(main_qml)))
    assert len(engine.rootObjects()) == 1, "Failed to load App.qml"

    # Test loading each individual screen
    screens_dir = qml_dir / "screens"
    for qml_file in screens_dir.glob("*.qml"):
        comp = QQmlComponent(engine, QUrl.fromLocalFile(str(qml_file)))
        assert not comp.isError(), f"Error in {qml_file.name}: {[e.toString() for e in comp.errors()]}"
