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

from motordoktor.diagnostics.codes import Codes, CodesByUnit
from motordoktor.diagnostics.results import Failure, Value
from motordoktor.i18n.translator import Translator
from motordoktor.ui.failures import explain
from motordoktor.ui.theme import named


class CodesPage(QWidget):
    read_requested = Signal()

    def __init__(self, translate: Translator) -> None:
        super().__init__()
        self._translate = translate
        self._status_key = "codes.not_connected"
        self._result: Codes | None = None
        self._time = ""
        self._mark: str | None = None  # text key, when the codes are not from a connected car

        self._title = named(QLabel(), "title")
        self.button = named(QPushButton(), "primary")
        self.button.clicked.connect(self.read_requested)
        self.status = QLabel(wordWrap=True)
        self.table = QTableWidget(0, 3)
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

    def show_result(self, result: Codes | None) -> None:
        self._time = f"{datetime.now():%H:%M}"
        self._result = result
        self._status_key = "failure.unexpected"  # only used without a result
        self._show()

    def retranslate(self) -> None:
        self._title.setText(self._translate("codes.title"))
        self.button.setText(self._translate("action.read_codes"))
        self._scope.setText(self._translate("codes.scope"))
        self.table.setHorizontalHeaderLabels(
            [self._translate(f"codes.column.{name}") for name in ("code", "kind", "unit")]
        )
        self._show()

    def _show(self) -> None:
        rows: list[tuple[str, str, str]] = []
        if self._result is None:
            text = self._translate(self._status_key)
        else:
            text, rows = self._describe(self._result)
            if self._mark:
                # The result stays after disconnecting, so it needs its own mark
                text = self._translate(self._mark) + "\n" + text
        self.status.setText(text)
        self.table.setRowCount(len(rows))
        for row, values in enumerate(rows):
            for column, value in enumerate(values):
                self.table.setItem(row, column, QTableWidgetItem(value))
        self.table.setVisible(bool(rows))

    def _describe(self, codes: Codes) -> tuple[str, list[tuple[str, str, str]]]:
        rows: list[tuple[str, str, str]] = []
        lines = [self._translate("codes.time", time=self._time)]
        failures = [result for result in codes.values() if not isinstance(result, dict)]
        if len(failures) == len(codes) and len(set(map(type, failures))) == 1:
            return "\n".join([*lines, explain(failures[0], self._translate)]), []
        for kind, result in codes.items():
            name = self._translate(f"codes.kind.{kind}")
            found, summary = self._describe_kind(result)
            rows += [(code, name, unit) for code, unit in found]
            lines.append(f"{name}: {summary}")
        return "\n".join(lines), rows

    def _describe_kind(self, result: CodesByUnit | Failure) -> tuple[list[tuple[str, str]], str]:
        """Return the codes with their control units, and one line about them."""
        if not isinstance(result, dict):
            return [], explain(result, self._translate)
        rows: list[tuple[str, str]] = []
        problems: list[str] = []
        for unit, unit_result in result.items():
            name = unit or self._translate("unit.unknown")
            if isinstance(unit_result, Value):
                rows += [(code, name) for code in unit_result.value]
            else:
                problem = explain(unit_result, self._translate)
                problems.append(self._translate("unit.problem", unit=name, problem=problem))
        parts: list[str] = []
        if rows:
            key = "codes.found.one" if len(rows) == 1 else "codes.found.many"
            parts.append(self._translate(key, count=len(rows)))
        elif not problems:
            parts.append(self._translate("codes.none"))
        if problems:
            parts += [self._translate("codes.incomplete"), *problems]
        return rows, " ".join(parts)
