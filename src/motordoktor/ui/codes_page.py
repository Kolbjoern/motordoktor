"""The page that shows stored fault codes."""

from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from motordoktor.diagnostics.codes import CodesByUnit
from motordoktor.diagnostics.results import (
    Disconnected,
    Failure,
    Garbled,
    NoAnswer,
    NotRecorded,
    NotSupported,
    Value,
)
from motordoktor.i18n.translator import Translator
from motordoktor.ui.theme import named

FAILURE_TEXTS: dict[type, str] = {
    NotSupported: "failure.not_supported",
    NoAnswer: "failure.no_answer",
    Garbled: "failure.garbled",
    Disconnected: "failure.disconnected",
    NotRecorded: "failure.not_recorded",
}


class CodesPage(QWidget):
    read_requested = Signal()

    def __init__(self, translate: Translator) -> None:
        super().__init__()
        self._translate = translate
        self._status_key = "codes.not_connected"
        self._result: CodesByUnit | Failure | None = None
        self._time = ""
        self._mark: str | None = None  # text key, when the codes are not from a connected car

        self._title = named(QLabel(), "title")
        self.button = named(QPushButton(), "primary")
        self.button.clicked.connect(self.read_requested)
        self.status = QLabel(wordWrap=True)
        self.table = QTableWidget(0, 2)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self._scope = named(QLabel(wordWrap=True), "note")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(self._title)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(self.status)
        layout.addWidget(self.table, 1)
        layout.addWidget(self._scope)
        layout.addStretch()
        self.set_ready(False)
        self.retranslate()

    def set_ready(self, ready: bool) -> None:
        """Allow reading. An earlier result stays, since it shows when it was read."""
        self.button.setEnabled(ready)
        if self._result is None:
            self._status_key = "codes.ready" if ready else "codes.not_connected"
        self._show()

    def show_reading(self, mark: str | None) -> None:
        self._mark = mark
        self.button.setEnabled(False)
        self._result = None
        self._status_key = "codes.reading"
        self._show()

    def show_result(self, result: CodesByUnit | Failure | None) -> None:
        self._time = f"{datetime.now():%H:%M}"
        self._result = result
        self._status_key = "failure.unexpected"  # only used without a result
        self._show()

    def retranslate(self) -> None:
        self._title.setText(self._translate("codes.title"))
        self.button.setText(self._translate("action.read_codes"))
        self._scope.setText(self._translate("codes.scope"))
        self.table.setHorizontalHeaderLabels(
            [self._translate("codes.column.code"), self._translate("codes.column.unit")]
        )
        self._show()

    def _show(self) -> None:
        rows: list[tuple[str, str]] = []
        if self._result is None:
            text = self._translate(self._status_key)
        elif not isinstance(self._result, dict):
            text = self._translate(FAILURE_TEXTS[type(self._result)])
        else:
            text, rows = self._describe(self._result)
        if self._result is not None and self._mark:
            # The result stays after disconnecting, so it needs its own mark
            text = self._translate(self._mark) + "\n" + text
        self.status.setText(text)
        self.table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.setVisible(bool(rows))

    def _describe(self, result: CodesByUnit) -> tuple[str, list[tuple[str, str]]]:
        rows: list[tuple[str, str]] = []
        problems: list[str] = []
        for unit, unit_result in result.items():
            name = unit or self._translate("unit.unknown")
            if isinstance(unit_result, Value):
                rows += [(code, name) for code in unit_result.value]
            else:
                problem = self._translate(FAILURE_TEXTS[type(unit_result)])
                problems.append(self._translate("unit.problem", unit=name, problem=problem))

        lines: list[str] = []
        if rows:
            key = "codes.found.one" if len(rows) == 1 else "codes.found.many"
            lines.append(self._translate(key, count=len(rows), time=self._time))
        elif not problems:
            lines.append(self._translate("codes.none", time=self._time))
        if problems:
            lines += [self._translate("codes.incomplete"), *problems]
        return "\n".join(lines), rows
