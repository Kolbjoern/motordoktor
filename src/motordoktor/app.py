"""Starts the program."""

import sys

from PySide6.QtWidgets import QApplication

from motordoktor import __version__
from motordoktor.platform.paths import user_data
from motordoktor.ui.main_window import MainWindow


def main() -> int:
    application = QApplication(sys.argv)
    application.setApplicationName("Motordoktor")
    application.setApplicationVersion(__version__)
    application.setDesktopFileName("motordoktor")
    application.setStyle("Fusion")  # looks the same on every system
    window = MainWindow(user_data())
    window.show()
    return application.exec()
