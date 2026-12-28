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
    installation = Installation.find()
    window = MainWindow(user_data(), installation)
    problem = window.history_problem
    # A new version that cannot use the history is given up, and the launcher returns to the one
    # before. A damaged file is no better there, so then the window opens and explains it.
    if problem and problem.key != "damaged" and installation and installation.is_on_trial:
        print(f"History: {problem}", file=sys.stderr)
        window.close()
        return 1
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
        code = application.exec()
        if window.history_problem:
            print(f"History: {window.history_problem}", file=sys.stderr)
            return 1
        return code
