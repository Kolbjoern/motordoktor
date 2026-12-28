"""Everything that was read at one time: codes with explanations, tests and freeze frame.

Used both for a new reading and in the history. The user's choice of tab, code and what is being
written is kept when something else changes.
"""

from collections.abc import Callable

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from motordoktor.diagnostics.code_texts import find_text, is_makers_own, source
from motordoktor.diagnostics.codes import Codes
from motordoktor.diagnostics.details import Details
from motordoktor.i18n.translator import Translator
from motordoktor.storage.database import StorageError
from motordoktor.storage.history import History
from motordoktor.ui.codes_view import Row, code_headers, code_rows, fill_table, make_table
from motordoktor.ui.details_view import describe_frames, describe_tests, frame_rows
from motordoktor.ui.theme import named

TABS = ("codes", "tests", "freeze_frame")


def scrolled(widget: QWidget) -> QScrollArea:
    area = QScrollArea(widgetResizable=True)
    area.setFrameShape(QScrollArea.Shape.NoFrame)
    area.setWidget(widget)
    return area


class ReadingView(QWidget):
    described = Signal()  # the user saved an own description

    def __init__(self, translate: Translator, history: History | None) -> None:
        super().__init__()
        self._translate = translate
        self._history = history
        self._codes: Codes = {}
        self._details: Details | None = None
        self._car = ""  # own descriptions belong to one car. Empty if it has no profile
        self._own: dict[str, str] = {}
        self._rows: list[Row] = []
        self._chosen: Row | None = None  # also when the table is empty while reading again
        self._drafts: dict[tuple[str, str], str] = {}  # written, but not saved
        self._problem: str | None = None

        self.table = make_table(4, stretched=1)
        self.table.itemSelectionChanged.connect(self._on_chosen)
        self.explanation = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignTop)
        self.explanation.setTextFormat(Qt.TextFormat.PlainText)
        self.explanation.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._own_label = QLabel()
        self.own_text = QLineEdit(maxLength=300)
        self.own_text.textEdited.connect(self._on_written)
        self.own_button = QPushButton()
        self.own_button.clicked.connect(self.save)
        self.own_status = named(QLabel(wordWrap=True), "note")
        own_row = QHBoxLayout()
        own_row.addWidget(self.own_text, 1)
        own_row.addWidget(self.own_button)
        side = QWidget()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(12, 0, 0, 0)
        side_layout.addWidget(scrolled(self.explanation), 1)
        side_layout.addWidget(self._own_label)
        side_layout.addLayout(own_row)
        side_layout.addWidget(self.own_status)
        codes = QSplitter()
        codes.setChildrenCollapsible(False)
        codes.addWidget(self.table)
        codes.addWidget(side)
        codes.setSizes([520, 420])

        self.tests = QLabel(wordWrap=True, alignment=Qt.AlignmentFlag.AlignTop)
        self.tests.setTextFormat(Qt.TextFormat.PlainText)
        self.frame_status = QLabel(wordWrap=True)
        self.frame = make_table(3, stretched=0)
        frame = QWidget()
        frame_layout = QVBoxLayout(frame)
        frame_layout.setContentsMargins(0, 0, 0, 0)
        frame_layout.addWidget(self.frame_status)
        frame_layout.addWidget(self.frame, 1)
        frame_layout.addStretch()

        self.tabs = QTabWidget()
        for page in (codes, scrolled(self.tests), frame):
            self.tabs.addTab(page, "")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tabs)
        self.retranslate()

    def show_reading(self, codes: Codes, details: Details | None, car_id: str) -> None:
        """Show nothing with empty codes. The same code stays chosen if it is there."""
        self._codes, self._details, self._car = codes, details, car_id
        self.refresh()

    def refresh(self) -> None:
        """Read the own descriptions again, and show everything."""
        self._own = {}
        if self._history and self._car:
            try:
                self._own = self._history.own_descriptions(self._car)
            except StorageError as error:
                self._problem = f"history.failed.{error.key}"
        self._show()

    def retranslate(self) -> None:
        for number, name in enumerate(TABS):
            self.tabs.setTabText(number, self._translate(f"reading.tab.{name}"))
        self.table.setHorizontalHeaderLabels(code_headers(self._translate))
        self.frame.setHorizontalHeaderLabels(
            [self._translate(f"freeze_frame.column.{name}") for name in ("value", "read", "unit")]
        )
        self._own_label.setText(self._translate("own.title"))
        self.own_button.setText(self._translate("own.save"))
        self._show()

    def _show(self) -> None:
        self._rows = code_rows(self._codes, self._own, self._translate)
        keys = [_key(row) for row in self._rows]
        with QSignalBlocker(self.table):
            fill_table(self.table, self._rows)
            self.table.clearSelection()
            self.table.setCurrentCell(-1, -1)
            if self._chosen and _key(self._chosen) in keys:
                self.table.selectRow(keys.index(_key(self._chosen)))
        self.table.setVisible(bool(self._rows))
        self.tests.setText("\n".join(describe_tests(self._details, self._translate)))
        self.frame_status.setText("\n".join(describe_frames(self._details, self._translate)))
        rows = frame_rows(self._details, self._translate)
        fill_table(self.frame, rows)
        self.frame.setVisible(bool(rows))
        self._explain()

    @property
    def _code(self) -> str:
        row = self.table.currentRow()
        return self._rows[row][0] if 0 <= row < len(self._rows) else ""

    def _on_chosen(self) -> None:
        row = self.table.currentRow()
        if 0 <= row < len(self._rows):
            self._chosen = self._rows[row]
        self._problem = None
        self._explain()

    def _explain(self) -> None:
        code = self._code
        if code:
            text = "\n\n".join(explain_code(code, self._own.get(code, ""), self._translate))
        else:
            text = self._translate("codes.choose") if self._rows else ""
        self.explanation.setText(text)
        can_describe = bool(code and self._car and self._history)
        self._own_label.setVisible(can_describe)
        self.own_text.setVisible(can_describe)
        self.own_button.setVisible(can_describe)
        saved = self._own.get(code, "")
        written = self._drafts.get((self._car, code), saved)
        if self.own_text.text() != written:
            self.own_text.setText(written)
        self.own_button.setEnabled(written != saved)
        note = self._translate(self._problem or "own.note") if can_describe else ""
        self.own_status.setText(note)
        self.own_status.setVisible(bool(note))

    def _on_written(self, text: str) -> None:
        self._problem = None
        key = (self._car, self._code)
        if text == self._own.get(self._code, ""):
            self._drafts.pop(key, None)
        else:
            self._drafts[key] = text
        self._explain()

    def save(self) -> None:
        """Save the description that is shown."""
        self._save([(self._car, self._code)])

    def save_all(self) -> None:
        """Also those written for other codes. Used when the program is closed."""
        self._save(list(self._drafts))

    def _save(self, keys: list[tuple[str, str]]) -> None:
        self._problem = None
        for car, code in keys:
            text = self._drafts.get((car, code))
            if text is None or not self._history:
                continue
            try:
                self._history.describe(car, code, text)
            except StorageError as error:
                self._problem = f"history.failed.{error.key}"
                break
            del self._drafts[car, code]
        problem = self._problem
        self.refresh()
        self._problem = problem
        self._explain()
        self.described.emit()


def _key(row: Row) -> tuple[str, str, str]:
    code, _, kind, unit = row
    return code, kind, unit


def explain_code(code: str, own: str, translate: Callable[..., str]) -> list[str]:
    """Return paragraphs. Says plainly what is not known, and never another make's meaning."""
    lines = [code]
    if own:
        lines.append(translate("own.shown", text=own))
    if is_makers_own(code):
        return [*lines, translate("codes.makers_own"), translate("codes.makers_own.explained")]
    text = find_text(code)
    if text is None:
        return [*lines, translate("codes.unknown"), translate("codes.unknown.explained")]
    lines.append(text.title)
    if text.text:
        lines.append(text.text)
    for key, items in (("codes.causes", text.causes), ("codes.symptoms", text.symptoms)):
        if items:
            lines.append("\n".join([translate(key), *(f"•  {item}" for item in items)]))
    lines.append(translate("codes.source", date=source().date))
    return lines
