"""The page with a car's saved readings. They cannot be changed."""

from PySide6.QtCore import QSignalBlocker, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from motordoktor.diagnostics.results import Value
from motordoktor.i18n.translator import Translator
from motordoktor.storage.database import StorageError
from motordoktor.storage.history import Car, History, SavedReading, has_all_codes
from motordoktor.ui.codes_view import (
    Row,
    describe_codes,
    describe_doubts,
    fill_table,
    make_table,
)
from motordoktor.ui.details_view import describe_light
from motordoktor.ui.reading_view import ReadingView
from motordoktor.ui.theme import CONNECTED, named


class HistoryPage(QWidget):
    selected = Signal(str)  # the ID of the car the user chose

    def __init__(self, translate: Translator, history: History | None) -> None:
        super().__init__()
        self._translate = translate
        self._history = history
        self._readings: list[SavedReading] = []
        self._problem: str | None = None

        self._title = named(QLabel(), "title")
        self.car = QComboBox()
        self.car.setMinimumWidth(320)
        self.car.currentIndexChanged.connect(self._on_chosen)
        self.table = make_table(4, stretched=2)
        self.table.itemSelectionChanged.connect(self._show_reading)
        self.details = QLabel(wordWrap=True)
        self.view = ReadingView(translate, history)
        self.codes = self.view.table
        self.status = named(QLabel(wordWrap=True), "note")
        top = QHBoxLayout()
        top.addWidget(self.car)
        top.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addWidget(self._title)
        layout.addLayout(top)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.details)
        layout.addWidget(self.view, 2)
        layout.addWidget(self.status)
        layout.addStretch()
        self.retranslate()

    def show_cars(self, cars: list[Car], selected: str, connected: str) -> None:
        with QSignalBlocker(self.car):
            self.car.clear()
            for car in cars:
                mark = f"{CONNECTED}  " if car.id == connected else ""
                self.car.addItem(mark + car.name, car.id)
            self.car.setCurrentIndex(self.car.findData(selected) if selected else -1)
        self.refresh()

    def refresh(self) -> None:
        """Read the history again. The reading the user is looking at stays selected."""
        car_id = self.car.currentData()
        shown = self._shown.id if self._shown else ""
        self._readings, self._problem = [], None
        try:
            if self._history and car_id:
                self._readings = self._history.readings(car_id)
        except StorageError as error:
            self._problem = f"history.failed.{error.key}"
        self._fill(shown)

    @property
    def _shown(self) -> SavedReading | None:
        row = self.table.currentRow()
        return self._readings[row] if 0 <= row < len(self._readings) else None

    def _on_chosen(self) -> None:
        self.refresh()
        self.selected.emit(self.car.currentData() or "")

    def retranslate(self) -> None:
        self._title.setText(self._translate("history.title"))
        self.car.setPlaceholderText(self._translate("question.choose"))
        self.table.setHorizontalHeaderLabels(
            [self._translate(f"history.column.{c}") for c in ("time", "mileage", "codes", "note")]
        )
        self.view.retranslate()
        self._fill(self._shown.id if self._shown else "")

    def _fill(self, shown: str) -> None:
        """Show the readings, with the last one selected if the wanted one is not there."""
        ids = [reading.id for reading in self._readings]
        with QSignalBlocker(self.table):
            fill_table(self.table, [self._describe_row(reading) for reading in self._readings])
            if self._readings:
                self.table.selectRow(ids.index(shown) if shown in ids else 0)
        self.table.setVisible(bool(self._readings))
        if self._problem:
            text = self._translate(self._problem)
        elif self.car.currentIndex() < 0:
            text = self._translate("history.choose" if self.car.count() else "cars.none")
        else:
            text = "" if self._readings else self._translate("history.none")
        self.status.setText(text)
        self.status.setVisible(bool(text))
        self._show_reading()

    def _describe_row(self, reading: SavedReading) -> Row:
        found = [
            code
            for result in reading.codes.values()
            if isinstance(result, dict)
            for answer in result.values()
            if isinstance(answer, Value)
            for code in answer.value
        ]
        # The same code may be both pending and stored
        codes = " ".join(dict.fromkeys(found))
        if not codes:
            codes = self._translate(
                "codes.none" if has_all_codes(reading.codes) else "history.no_answer"
            )
        mileage = f"{reading.mileage:,} km".replace(",", " ") if reading.mileage is not None else ""
        doubts = "⚠" if describe_doubts(reading, self._translate) else ""
        return f"{reading.time:%Y-%m-%d %H:%M}", mileage, codes, doubts

    def _show_reading(self) -> None:
        reading = self._shown
        self.details.setVisible(reading is not None)
        if reading:
            lines = describe_codes(reading.codes, self._translate)
            lines += describe_light(reading.details, self._translate)
            doubts = describe_doubts(reading, self._translate)
            if doubts:
                lines.insert(0, "⚠  " + " ".join(doubts))
            self.details.setText("\n".join(lines))
            self.view.show_reading(reading.codes, reading.details, self.car.currentData())
        self.view.setVisible(reading is not None)
