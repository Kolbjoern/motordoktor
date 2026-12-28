"""Starts the program."""

import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from motordoktor import __version__
from motordoktor.platform.installation import report_started
from motordoktor.platform.paths import user_data
from motordoktor.services.versions import RESTART, Installation
from motordoktor.ui.main_window import MainWindow

START_TEST = "--start-test"  # used by the version that is about to be replaced


def main() -> int:
    application = QApplication(sys.argv)
    application.setApplicationName("Motordoktor")
    application.setApplicationVersion(__version__)
    application.setDesktopFileName("motordoktor")
    application.setStyle("Fusion")  # looks the same on every system
    if START_TEST in sys.argv:
        return start_test(application)
    window = MainWindow(user_data(), Installation.find())
    window.show()
    QTimer.singleShot(0, report_started)  # after the window has been drawn
    code = application.exec()
    return RESTART if window.restart_requested else code


def start_test(application: QApplication) -> int:
    """Open the window and close it again, without touching the user's data."""
    with tempfile.TemporaryDirectory() as directory:
        window = MainWindow(Path(directory))
        window.show()
        QTimer.singleShot(0, window.close)
        return application.exec()
