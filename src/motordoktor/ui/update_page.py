"""The page for updating the program and going back to the previous version."""

import sys
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from motordoktor.i18n.translator import Translator
from motordoktor.platform.installation import SYSTEM
from motordoktor.services.release_key import RELEASE_KEY
from motordoktor.services.update import Offer, UpdateError, Updater
from motordoktor.services.versions import Installation, is_newer
from motordoktor.storage.database import OLDEST_PROGRAM
from motordoktor.ui.theme import named

# Own descriptions, self-tests and freeze frames are saved from this version on
FIRST_WITH_DETAILS = "0.7.0"


class UpdateWorker(QObject):
    """Lives in its own thread. Everything except `cancelled` is used through signals."""

    offered = Signal(object)  # Offer, or None if there is nothing newer
    progressed = Signal(int)
    installed = Signal()
    failed = Signal(str)

    def __init__(self, updater: Updater) -> None:
        super().__init__()
        self._updater = updater
        self.cancelled = threading.Event()

    @Slot(str)
    def look(self, path: str) -> None:
        """Look in a file, or on GitHub if the path is empty."""
        try:
            updater = self._updater
            offer = updater.from_file(Path(path)) if path else updater.from_github()
        except Exception as error:
            self._report(error)
        else:
            self.offered.emit(offer)

    @Slot(object)
    def install(self, offer: Offer) -> None:
        try:
            self._updater.install(offer, self.progressed.emit, self.cancelled.is_set)
        except Exception as error:
            self._report(error)
        else:
            self.installed.emit()

    def _report(self, error: Exception) -> None:
        self.failed.emit(error.key if isinstance(error, UpdateError) else "unexpected")
        if not isinstance(error, UpdateError):
            raise error  # shown in the terminal, and never hidden
        print(f"Update: {error}", file=sys.stderr)


class UpdatePage(QWidget):
    busy_changed = Signal(bool)  # nothing else may be started while an update is installed
    restart_requested = Signal()
    _look_requested = Signal(str)
    _install_requested = Signal(object)

    def __init__(
        self,
        translate: Translator,
        installation: Installation | None,
        back_up: Callable[[str], object],
    ) -> None:
        super().__init__()
        self._translate = translate
        self._installation = installation
        self._is_disconnected = True
        self._is_busy = False
        self._offer: Offer | None = None
        self._going_back_to: str | None = None
        self._status: tuple[str, dict[str, object]] | None = None

        self._title = named(QLabel(), "title")
        self.version = QLabel()
        self.github_button = QPushButton()
        self.github_button.clicked.connect(lambda: self._look(""))
        self.file_button = QPushButton()
        self.file_button.clicked.connect(self._choose_file)
        self.back_button = QPushButton()
        self.back_button.clicked.connect(self._ask_to_go_back)
        self.status = QLabel(wordWrap=True)
        self.changes = QPlainTextEdit(readOnly=True)
        self.progress = QProgressBar()
        self.confirm_button = named(QPushButton(), "primary")
        self.confirm_button.clicked.connect(self._confirm)
        self.cancel_button = QPushButton()
        self.cancel_button.clicked.connect(self._cancel)
        self.note = named(QLabel(wordWrap=True), "note")

        choices = QHBoxLayout()
        answers = QHBoxLayout()
        for row, buttons in (
            (choices, (self.github_button, self.file_button, self.back_button)),
            (answers, (self.confirm_button, self.cancel_button)),
        ):
            row.setSpacing(12)
            for button in buttons:
                row.addWidget(button)
            row.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(self._title)
        layout.addWidget(self.version)
        layout.addLayout(choices)
        layout.addWidget(self.status)
        layout.addWidget(self.changes, 1)
        layout.addWidget(self.progress)
        layout.addLayout(answers)
        layout.addWidget(self.note)
        layout.addStretch()

        self._thread = QThread(self)
        self._worker: UpdateWorker | None = None
        if installation:
            self._worker = UpdateWorker(Updater(installation, RELEASE_KEY, back_up))
            self._worker.moveToThread(self._thread)
            self._look_requested.connect(self._worker.look)
            self._install_requested.connect(self._worker.install)
            self._worker.offered.connect(self._on_offered)
            self._worker.progressed.connect(self._on_progress)
            self._worker.installed.connect(self._on_installed)
            self._worker.failed.connect(self._on_failed)
            self._thread.start()
        self.retranslate()

    def stop(self) -> None:
        """Stop an update that is being installed. The current version is kept."""
        if self._worker:
            self._worker.cancelled.set()
        self._thread.quit()
        self._thread.wait()

    def set_disconnected(self, disconnected: bool) -> None:
        self._is_disconnected = disconnected
        self._show()

    def _look(self, path: str) -> None:
        self._offer = self._going_back_to = None
        self._set_busy(True, "update.looking")
        self._look_requested.emit(path)

    def _choose_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            self._translate("update.choose_file"),
            "",
            f"Motordoktor (*-{SYSTEM}.update)",
        )
        if path:
            self._look(path)

    def _ask_to_go_back(self) -> None:
        self._offer = None
        self._going_back_to = self._installation.can_go_back_to if self._installation else None
        if self._going_back_to:
            # An older version ignores the file with the history, and leaves it as it is
            is_too_old = is_newer(OLDEST_PROGRAM, than=self._going_back_to)
            key = "update.ask_back_no_history" if is_too_old else "update.ask_back"
            if not is_too_old and is_newer(FIRST_WITH_DETAILS, than=self._going_back_to):
                key = "update.ask_back_fewer_details"
            self._set_status(key, version=self._going_back_to)
        self._show()

    def _confirm(self) -> None:
        if self._going_back_to:
            self._go_back()
        elif self._offer and self._worker:
            self._worker.cancelled.clear()
            self.progress.setValue(0)
            self._set_busy(True, "update.installing", version=self._offer.manifest.version)
            self._install_requested.emit(self._offer)

    def _go_back(self) -> None:
        assert self._installation
        self._going_back_to = None
        try:
            changed = self._installation.go_back()
        except OSError as error:
            print(f"Going back: {error}", file=sys.stderr)
            self._set_busy(False, "update.failed.disk")
            return
        if changed:
            self.restart_requested.emit()
        else:
            self._set_busy(False, "update.failed.busy")

    def _cancel(self) -> None:
        if self._is_busy and self._worker:
            self._worker.cancelled.set()
        else:
            self._offer = self._going_back_to = self._status = None
            self._show()

    @Slot(object)
    def _on_offered(self, offer: Offer | None) -> None:
        self._offer = offer
        if offer:
            self._set_busy(False, "update.found", version=offer.manifest.version)
        else:
            self._set_busy(False, "update.none")

    @Slot(int)
    def _on_progress(self, percent: int) -> None:
        self.progress.setValue(percent)

    @Slot()
    def _on_installed(self) -> None:
        self.restart_requested.emit()

    @Slot(str)
    def _on_failed(self, key: str) -> None:
        self._offer = None
        self._set_busy(False, f"update.failed.{key}")

    def _set_status(self, key: str, **values: object) -> None:
        self._status = (key, values)

    def _set_busy(self, busy: bool, key: str, **values: object) -> None:
        self._is_busy = busy
        self._set_status(key, **values)
        self._show()
        self.busy_changed.emit(busy)

    def retranslate(self) -> None:
        self._title.setText(self._translate("update.title"))
        self.github_button.setText(self._translate("update.action.github"))
        self.file_button.setText(self._translate("update.action.file"))
        self.cancel_button.setText(self._translate("action.cancel"))
        self._show()

    def _show(self) -> None:
        is_usable = self._installation is not None and self._is_disconnected and not self._is_busy
        older = self._installation.can_go_back_to if self._installation else None
        self.github_button.setEnabled(is_usable)
        self.file_button.setEnabled(is_usable)
        self.back_button.setEnabled(is_usable)
        self.back_button.setVisible(older is not None)
        self.back_button.setText(self._translate("update.action.back", version=older))

        running = self._installation.running if self._installation else None
        self.version.setVisible(running is not None)
        self.version.setText(self._translate("settings.version", version=running))
        self.status.setVisible(self._status is not None)
        if self._status:
            key, values = self._status
            self.status.setText(self._translate(key, **values))

        is_installing = self._is_busy and self._offer is not None
        is_asking = not self._is_busy and bool(self._offer or self._going_back_to)
        self.changes.setVisible(self._offer is not None)
        self.changes.setPlainText(self._offer.manifest.changes if self._offer else "")
        self.progress.setVisible(is_installing)
        self.confirm_button.setVisible(is_asking)
        self.confirm_button.setEnabled(is_usable)
        key = "update.action.go_back" if self._going_back_to else "update.action.install"
        self.confirm_button.setText(self._translate(key))
        self.cancel_button.setVisible(is_asking or is_installing)

        if self._installation is None:
            note = "update.not_installed"
        elif not self._is_disconnected:
            note = "update.connected"
        else:
            note = "update.note"
        self.note.setText(self._translate(note))
        self.note.setAlignment(Qt.AlignmentFlag.AlignTop)
