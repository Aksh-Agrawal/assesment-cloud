"""Capture development and review screenshots of Qt Quick screens at 800x480 (and 800x600 fallback) for startup-cloud."""

import os
import sys
from pathlib import Path

# Ensure project root is in sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QSG_RENDER_LOOP"] = "basic"

from PySide6.QtCore import QUrl
from PySide6.QtGui import QFont, QFontDatabase, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow  # noqa: F401

from ui_qt.controllers.app_controller import AppController
from ui_qt.controllers.assessment_controller import AssessmentController
from ui_qt.controllers.library_controller import LibraryController
from ui_qt.controllers.profile_controller import ProfileController
from ui_qt.controllers.settings_controller import SettingsController


def capture_all():
    app = QGuiApplication.instance() or QGuiApplication([])

    # Ensure clean font rendering in offscreen mode
    for font_file in ["segoeui.ttf", "segoeuib.ttf", "segoeuisb.ttf", "arial.ttf", "arialbd.ttf"]:
        font_path = Path("C:/Windows/Fonts") / font_file
        if font_path.exists():
            QFontDatabase.addApplicationFont(str(font_path))
    app.setFont(QFont("Segoe UI", 11))

    # Directories for screenshots
    dirs = [
        Path("var/screenshots/qt_800x480"),
        Path("artifacts/pi-ui-review"),
    ]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)

    app_ctrl = AppController("http://localhost:8000")
    prof_ctrl = ProfileController(app_ctrl)
    lib_ctrl = LibraryController(app_ctrl)
    assess_ctrl = AssessmentController(app_ctrl)
    settings_ctrl = SettingsController(app_ctrl)

    engine = QQmlApplicationEngine()
    qml_dir = Path(__file__).resolve().parent / "qml"
    engine.addImportPath(str(qml_dir))

    ctx = engine.rootContext()
    ctx.setContextProperty("appController", app_ctrl)
    ctx.setContextProperty("profileController", prof_ctrl)
    ctx.setContextProperty("libraryController", lib_ctrl)
    ctx.setContextProperty("assessmentController", assess_ctrl)
    ctx.setContextProperty("settingsController", settings_ctrl)

    engine.load(QUrl.fromLocalFile(str(qml_dir / "App.qml")))
    if not engine.rootObjects():
        print("Failed to load QML root object!")
        return 1

    window = engine.rootObjects()[0]
    window.setWidth(800)
    window.setHeight(480)
    window.show()

    def grab_and_save(filename):
        app.processEvents()
        image = window.grabWindow()
        for d in dirs:
            p = d / filename
            image.save(str(p))
        print(f"Captured {filename}: {image.width()}x{image.height()}")

    # 1. Startup screen
    app_ctrl.navigate("startup")
    grab_and_save("01_startup_800x480.png")

    # 2. Profile Picker
    app_ctrl.navigate("profile_picker")
    grab_and_save("02_profile_picker_800x480.png")
    prof_ctrl.selectProfile(0)

    # 3. Home Dashboard (Contextual: ready for new practice)
    app_ctrl.navigate("home")
    grab_and_save("03_home_800x480.png")

    # 4. Subject Selection (Bookshelf)
    app_ctrl.navigate("subjects")
    grab_and_save("04_subjects_800x480.png")

    # 5. Chapters (Biology)
    lib_ctrl.selectSubject("Biology")
    grab_and_save("05_chapters_800x480.png")

    # 6. Question Sets (Packs in Cell Biology)
    lib_ctrl.selectChapter("Cell: The Unit of Life")
    grab_and_save("06_packs_800x480.png")

    # 7. Test Setup
    lib_ctrl.selectPack("pack-bio-cell-1")
    app_ctrl.navigate("test_setup")
    grab_and_save("07_test_setup_800x480.png")

    # 8. Active Question
    assess_ctrl.loadPack(lib_ctrl.selectedPack)
    app_ctrl.navigate("question")
    grab_and_save("08_question_800x480.png")

    # 9. Confidence Screen
    app_ctrl.navigate("confidence")
    grab_and_save("09_confidence_800x480.png")

    # 10. Question Navigator Grid
    app_ctrl.navigate("question_nav")
    grab_and_save("10_question_nav_800x480.png")

    # 11. Results
    assess_ctrl.selectOption("A")
    assess_ctrl.setConfidence("sure")
    assess_ctrl.confirmSubmit()
    grab_and_save("11_result_800x480.png")

    # 12. Review Screen
    app_ctrl.navigate("review")
    grab_and_save("12_review_800x480.png")

    # 13. History
    app_ctrl.navigate("history")
    grab_and_save("13_history_800x480.png")

    # 14. Content Downloads
    app_ctrl.navigate("content")
    grab_and_save("14_content_downloads_800x480.png")

    # 15. Settings Hub
    app_ctrl.navigate("settings")
    grab_and_save("15_settings_800x480.png")

    # 16. Wi-Fi
    app_ctrl.navigate("wifi")
    grab_and_save("16_wifi_800x480.png")

    # 17. Sync
    app_ctrl.navigate("sync")
    grab_and_save("17_sync_800x480.png")

    # 18. Account & Devices
    app_ctrl.navigate("account")
    grab_and_save("18_account_800x480.png")

    # 19. Device Info
    app_ctrl.navigate("device_info")
    grab_and_save("19_device_info_800x480.png")

    # 20. Diagnostics
    app_ctrl.navigate("diagnostics")
    grab_and_save("20_diagnostics_800x480.png")

    # 21. Software Update
    app_ctrl.navigate("software_update")
    grab_and_save("21_software_update_800x480.png")

    # 22. About
    app_ctrl.navigate("about")
    grab_and_save("22_about_800x480.png")

    # 23. Pairing
    app_ctrl.navigate("pairing")
    grab_and_save("23_pairing_800x480.png")

    # 24. Recovery
    app_ctrl.navigate("recovery")
    grab_and_save("24_recovery_800x480.png")

    # 25. Create Profile
    app_ctrl.navigate("create_profile")
    grab_and_save("25_create_profile_800x480.png")

    # 26. Question Detail
    app_ctrl.navigate("question_detail")
    grab_and_save("26_question_detail_800x480.png")

    # 27. Fallback geometry: 800x600 (Home)
    window.setHeight(600)
    app_ctrl.navigate("home")
    grab_and_save("27_home_800x600_fallback.png")

    # 28. Fallback geometry: 800x600 (Question)
    assess_ctrl.loadPack(lib_ctrl.selectedPack)
    app_ctrl.navigate("question")
    grab_and_save("28_question_800x600_fallback.png")

    print("All 28 review screenshots successfully captured at 800x480 and 800x600 fallback.")
    return 0


if __name__ == "__main__":
    sys.exit(capture_all())
