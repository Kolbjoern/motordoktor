"""The page that reads fault codes, and says whether they were saved."""

from datetime import datetime

from PySide6.QtCore import QRegularExpression, Signal
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget

from motordoktor.i18n.translator import Translator
from motordoktor.services.session import NotSaved, Scan
from motordoktor.storage.history import History, SavedReading
from motordoktor.ui.codes_view import describe_codes, describe_doubts
from motordoktor.ui.details_view import describe_light
from motordoktor.ui.reading_view import ReadingView
from motordoktor.ui.theme import named


class CodesPage(QWidget):
    read_requested = Signal(object)  # the mileage, or None

    def __init__(self, translate: Translator, history: History | None = None) -> None:
        super().__init__()
        self._translate = translate
        self._is_ready = False
        self._status = ("codes.not_connected", dict[str, object]())
        self._scan: Scan | None = None
        self._car = ""  # the name of the car it is saved to
        self._car_id = ""
        self._time = ""
        self._mark: str | None = None  # text key, when the codes are not from a connected car

        self._title = named(QLabel(), "title")
        self.button = named(QPushButton(), "primary")
        self.button.clicked.connect(self._read)
        self._mileage_label = QLabel()
        self.mileage = QLineEdit(maxLength=9)
        self.mileage.setFixedWidth(150)
        digits = QRegularExpression("[0-9][0-9 ]*")
        self.mileage.setValidator(QRegularExpressionValidator(digits, self))
        self._mileage_label.setBuddy(self.mileage)
        self.status = QLabel(wordWrap=True)
        self.view = ReadingView(translate, history)
        self.table = self.view.table
        self._scope = named(QLabel(wordWrap=True), "note")

        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(self.button)
        top.addSpacing(20)
        top.addWidget(self._mileage_label)
        top.addWidget(self.mileage)
        top.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(self._title)
        layout.addLayout(top)
        layout.addWidget(self.status)
        layout.addWidget(self.view, 1)
        layout.addWidget(self._scope)
        layout.addStretch()
        self.set_state(False, "codes.not_connected")
        self.retranslate()

    def set_state(
        self, is_ready: bool, key: str, *, is_saving: bool = False, **values: object
    ) -> None:
        """Say whether codes can be read. An earlier result stays, with the time it was read."""
        self._is_ready = is_ready
        self.button.setEnabled(is_ready)
        self._mileage_label.setVisible(is_saving)
        self.mileage.setVisible(is_saving)
        if not is_saving:
            self.mileage.clear()  # so that it is never saved to the next car
        if self._scan is None:
            self._status = (key, values)
        self._show()

    def forget(self) -> None:
        """Remove an earlier result, which is from another connection."""
        self._scan = None

    def _read(self) -> None:
        digits = self.mileage.text().replace(" ", "")
        self.read_requested.emit(int(digits) if digits else None)

    def show_reading(self, mark: str | None, car: str, car_id: str) -> None:
        self._mark = mark
        self._car, self._car_id = car, car_id
        self.button.setEnabled(False)
        self._scan = None
        self._status = ("codes.reading", {})
        self._show()

    def show_result(self, scan: Scan | None) -> None:
        self._time = f"{datetime.now():%H:%M}"
        self._scan = scan if scan and scan.codes is not None else None
        # Only used without a result
        self._status = ("failure.other_car" if scan else "failure.unexpected", {})
        self._show()

    def retranslate(self) -> None:
        self._title.setText(self._translate("codes.title"))
        self.button.setText(self._translate("action.read_codes"))
        self._mileage_label.setText(self._translate("codes.mileage"))
        self._scope.setText(self._translate("codes.scope"))
        self.view.retranslate()
        self._show()

    def _show(self) -> None:
        key, values = self._status
        lines = [self._translate(key, **values)]
        if self._scan and self._scan.codes is not None:
            lines = describe_codes(self._scan.codes, self._translate)
            lines += describe_light(self._scan.details, self._translate)
            lines.insert(0, self._translate("codes.time", time=self._time))
            if self._mark:
                # The result stays after disconnecting, so it needs its own mark
                lines.insert(0, self._translate(self._mark))
            else:
                lines.append(self._describe_saving(self._scan.saved))
        self.status.setText("\n".join(lines))
        if self._scan and self._scan.codes is not None:
            # Own descriptions belong to one car, so it must be certain that the codes do too
            is_certain = isinstance(self._scan.saved, SavedReading)
            self.view.show_reading(
                self._scan.codes, self._scan.details, self._car_id if is_certain else ""
            )
        else:
            self.view.show_reading({}, None, self._car_id)
        self.view.setVisible(self._scan is not None)

    def _describe_saving(self, saved: SavedReading | NotSaved) -> str:
        if isinstance(saved, NotSaved):
            return "⚠  " + self._translate(f"history.not_saved.{saved.reason}")
        text = self._translate("history.saved", car=self._car)
        return " ".join([text, *describe_doubts(saved, self._translate)])
