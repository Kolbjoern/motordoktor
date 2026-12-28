"""The page with earlier communication logs: replay them, or make a problem report."""

import sys
from pathlib import Path
from typing import override

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from motordoktor.connection.recording import REPLAY, Recording, RecordingError
from motordoktor.i18n.translator import Translator
from motordoktor.services.anonymise import NotAnonymousError
from motordoktor.services.reports import (
    SUFFIX,
    LogFile,
    ReportPlaceError,
    list_logs,
    make_report,
    save_report,
    suggested_name,
)
from motordoktor.ui.theme import named

LARGE = 1_000_000_000  # bytes, for all logs together
LONGEST_PREVIEW = 500_000  # characters. More would make the window slow
ERROR_KEYS: dict[type[Exception], str] = {
    RecordingError: "logs.failed.unreadable",
    UnicodeDecodeError: "logs.failed.unreadable",
    NotAnonymousError: "logs.failed.not_anonymous",
    ReportPlaceError: "logs.failed.place",
}


def describe_connection(recording: Recording, translate: Translator) -> str:
    kind, _, address = recording.connection.removeprefix(REPLAY).partition(" ")
    if kind == "demo":
        text = "DEMO"
    elif kind == "tcp":
        text = f"{translate('logs.emulator')} {address}".strip()
    elif kind == "serial":
        text = address or translate("logs.usb")
    else:
        text = kind
    return f"REPLAY ({text})" if recording.connection.startswith(REPLAY) else text


def describe_time(recording: Recording) -> str:
    return f"{recording.started:%Y-%m-%d %H:%M}" if recording.started else "?"


class LogsWorker(QObject):
    """Lives in its own thread, since a USB drive may be slow. Used through signals."""

    listed = Signal(object)  # list[LogFile]
    saved = Signal(str, str)  # where, and the text if it must be checked by the user
    failed = Signal(str)  # text key

    def __init__(self, directory: Path) -> None:
        super().__init__()
        self._directory = directory

    @Slot()
    def list(self) -> None:
        self.listed.emit(list_logs(self._directory))

    @Slot(str, str, bool)
    def save(self, log: str, target: str, anonymous: bool) -> None:
        try:
            text = make_report(Path(log), anonymous)
            path = save_report(text, Path(target), self._directory)
        except Exception as error:
            key = "logs.failed.disk" if isinstance(error, OSError) else "logs.failed.unexpected"
            self.failed.emit(ERROR_KEYS.get(type(error), key))
            if type(error) not in ERROR_KEYS and not isinstance(error, OSError):
                raise  # shown in the terminal, and never hidden
            print(f"Report: {error!r}", file=sys.stderr)
        else:
            self.saved.emit(str(path), text if anonymous else "")


class LogsPage(QWidget):
    replay_requested = Signal(str, bool)  # path, and whether to use the original speed
    _list_requested = Signal()
    _save_requested = Signal(str, str, bool)

    def __init__(self, translate: Translator, directory: Path) -> None:
        super().__init__()
        self._translate = translate
        self._logs: list[LogFile] = []
        self._can_replay = True
        self._is_saving = False
        self._status: tuple[str, dict[str, object]] | None = None

        self._title = named(QLabel(), "title")
        self.table = QTableWidget(0, 4)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.itemSelectionChanged.connect(self._show)

        self.replay_button = named(QPushButton(), "primary")
        self.replay_button.clicked.connect(self._replay_selected)
        self.file_button = QPushButton()
        self.file_button.clicked.connect(self._replay_file)
        self.original_speed = QCheckBox()
        self.complete_button = QPushButton()
        self.complete_button.clicked.connect(lambda: self._save(anonymous=False))
        self.anonymous_button = QPushButton()
        self.anonymous_button.clicked.connect(lambda: self._save(anonymous=True))
        self.status = QLabel(wordWrap=True)
        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.hide()
        self.note = named(QLabel(wordWrap=True), "note")

        replaying = QHBoxLayout()
        reporting = QHBoxLayout()
        for row, widgets in (
            (replaying, (self.replay_button, self.file_button, self.original_speed)),
            (reporting, (self.complete_button, self.anonymous_button)),
        ):
            row.setSpacing(12)
            for widget in widgets:
                row.addWidget(widget)
            row.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addWidget(self._title)
        layout.addWidget(self.table, 1)
        layout.addLayout(replaying)
        layout.addLayout(reporting)
        layout.addWidget(self.status)
        layout.addWidget(self.preview, 1)
        layout.addWidget(self.note)

        self._thread = QThread(self)
        self._worker = LogsWorker(directory)
        self._worker.moveToThread(self._thread)
        self._list_requested.connect(self._worker.list)
        self._save_requested.connect(self._worker.save)
        self._worker.listed.connect(self._on_listed)
        self._worker.saved.connect(self._on_saved)
        self._worker.failed.connect(self._on_failed)
        self._thread.start()
        self.retranslate()

    def stop(self) -> None:
        """Wait for a report that is being saved."""
        self._thread.quit()
        self._thread.wait()

    @override
    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.refresh()

    def refresh(self) -> None:
        self._list_requested.emit()

    def set_can_replay(self, can_replay: bool) -> None:
        self._can_replay = can_replay
        self._show()

    @property
    def selected(self) -> LogFile | None:
        row = self.table.currentRow()
        return self._logs[row] if 0 <= row < len(self._logs) else None

    def _replay_selected(self) -> None:
        if self.selected:
            self.replay_requested.emit(str(self.selected.path), self.original_speed.isChecked())

    def _replay_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, self._translate("logs.choose_file"), "", f"Motordoktor (*{SUFFIX})"
        )
        if path:
            self.replay_requested.emit(path, self.original_speed.isChecked())

    def _save(self, *, anonymous: bool) -> None:
        log = self.selected
        if not log:
            return
        key = "logs.file_name.anonymous" if anonymous else "logs.file_name.complete"
        name = suggested_name(log, self._translate(key))
        target, _ = QFileDialog.getSaveFileName(
            self, self._translate("logs.save_as"), name, f"Motordoktor (*{SUFFIX})"
        )
        if target:
            self._is_saving = True
            self._set_status("logs.saving")
            self._save_requested.emit(str(log.path), target, anonymous)

    @Slot(object)
    def _on_listed(self, logs: list[LogFile]) -> None:
        selected = self.selected.path if self.selected else None
        self._logs = logs
        paths = [log.path for log in logs]
        self._fill_table()
        if logs:
            self.table.selectRow(paths.index(selected) if selected in paths else 0)
        self._show()

    @Slot(str, str)
    def _on_saved(self, path: str, text: str) -> None:
        self._is_saving = False
        self._set_status("logs.saved.anonymous" if text else "logs.saved.complete", path=path)
        if len(text) > LONGEST_PREVIEW:
            text = text[:LONGEST_PREVIEW] + "\n" + self._translate("logs.preview_cut")
        self.preview.setPlainText(text)
        self.preview.setVisible(bool(text))

    @Slot(str)
    def _on_failed(self, key: str) -> None:
        self._is_saving = False
        self._set_status(key)

    def _set_status(self, key: str, **values: object) -> None:
        self._status = (key, values)
        self.preview.hide()
        self._show()

    def retranslate(self) -> None:
        self._title.setText(self._translate("logs.title"))
        self.replay_button.setText(self._translate("logs.action.replay"))
        self.file_button.setText(self._translate("logs.action.replay_file"))
        self.original_speed.setText(self._translate("logs.original_speed"))
        self.complete_button.setText(self._translate("logs.action.complete"))
        self.anonymous_button.setText(self._translate("logs.action.anonymous"))
        self.table.setHorizontalHeaderLabels(
            [self._translate(f"logs.column.{c}") for c in ("time", "connection", "version", "size")]
        )
        row = self.table.currentRow()
        self._fill_table()
        if row >= 0:
            self.table.selectRow(row)
        self._show()

    def _fill_table(self) -> None:
        self.table.setRowCount(len(self._logs))
        for row, log in enumerate(self._logs):
            if log.recording:
                what = describe_connection(log.recording, self._translate)
                values = [describe_time(log.recording), what, log.recording.program]
            else:
                values = ["?", self._translate("logs.damaged"), "?"]
            for column, value in enumerate([*values, f"{-(-log.size // 1000)} kB"]):
                item = QTableWidgetItem(value)
                if column == 3:
                    item.setTextAlignment(
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                    )
                self.table.setItem(row, column, item)

    def _show(self) -> None:
        log = self.selected
        is_readable = log is not None and log.recording is not None
        self.replay_button.setEnabled(self._can_replay and is_readable)
        self.file_button.setEnabled(self._can_replay)
        for button in (self.complete_button, self.anonymous_button):
            button.setEnabled(is_readable and not self._is_saving)
        self.status.setVisible(self._status is not None)
        if self._status:
            key, values = self._status
            self.status.setText(self._translate(key, **values))
        total = sum(log.size for log in self._logs)
        if total > LARGE:
            note = self._translate("logs.large", size=f"{total / 1e9:.1f}")
        elif not self._logs:
            note = self._translate("logs.none")
        else:
            note = self._translate("logs.note" if self._can_replay else "logs.connected")
        self.note.setText(note)
