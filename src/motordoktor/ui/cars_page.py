"""The page with the saved cars. A car can also be added without being connected."""

from dataclasses import replace

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QIntValidator
from PySide6.QtWidgets import (
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from motordoktor.i18n.translator import Translator
from motordoktor.services.identify import is_usual_vin, tidy_vin
from motordoktor.storage.database import StorageError
from motordoktor.storage.history import Car, History
from motordoktor.ui.theme import CONNECTED, named

FIELDS = ("name", "registration", "make", "model", "year", "engine", "vin")
ID = Qt.ItemDataRole.UserRole


class CarsPage(QWidget):
    selected = Signal(str)  # the car's ID, or "" for none
    changed = Signal()  # a car was added or changed
    history_requested = Signal()

    def __init__(self, translate: Translator, history: History | None) -> None:
        super().__init__()
        self._translate = translate
        self._history = history
        self._car: Car | None = None  # the one that is shown. Without an ID, it is not saved yet
        self._is_vin_locked = False
        self._warned_about: str | None = None  # an unusual VIN that may be saved if confirmed
        self._status: tuple[str, dict[str, object]] | None = None
        self._connected = ""  # the ID of the connected car

        self._title = named(QLabel(), "title")
        self.list = named(QListWidget(), "cars")
        self.list.setFixedWidth(250)
        self.list.currentItemChanged.connect(self._on_selected)
        self.new_button = QPushButton()
        self.new_button.clicked.connect(self._start_new)
        self._labels = {name: named(QLabel(), "note") for name in (*FIELDS, "notes")}
        self.fields = {name: QLineEdit(maxLength=100) for name in FIELDS}
        self.fields["year"].setValidator(QIntValidator(1900, 2100, self))
        self.notes = QPlainTextEdit()
        self.notes.setMinimumHeight(60)
        for name, field in self.fields.items():
            self._labels[name].setBuddy(field)
            field.textEdited.connect(self._on_edited)
        self._labels["notes"].setBuddy(self.notes)
        self.notes.textChanged.connect(self._on_edited)
        self.save_button = named(QPushButton(), "primary")
        self.save_button.clicked.connect(self.save)
        self.undo_button = QPushButton()
        self.undo_button.clicked.connect(self._undo)
        self.history_button = QPushButton()
        self.history_button.clicked.connect(self.history_requested)
        self.status = QLabel(wordWrap=True)

        self._form = QWidget()
        grid = QGridLayout(self._form)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(12)
        for index, name in enumerate(FIELDS[:6]):
            row, column = divmod(index, 2)
            grid.addWidget(self._labels[name], row, column * 2)
            grid.addWidget(self.fields[name], row, column * 2 + 1)
        grid.addWidget(self._labels["vin"], 3, 0)
        grid.addWidget(self.fields["vin"], 3, 1, 1, 3)
        grid.addWidget(self._labels["notes"], 4, 0, Qt.AlignmentFlag.AlignTop)
        grid.addWidget(self.notes, 4, 1, 1, 3)
        grid.setRowStretch(4, 1)
        buttons = QHBoxLayout()
        buttons.setSpacing(12)
        for button in (self.save_button, self.undo_button, self.history_button):
            buttons.addWidget(button)
        buttons.addStretch()
        left = QVBoxLayout()
        left.setSpacing(12)
        left.addWidget(self.list, 1)
        left.addWidget(self.new_button)
        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self._form, 1)
        right.addWidget(self.status)
        right.addLayout(buttons)
        body = QHBoxLayout()
        body.setSpacing(24)
        body.addLayout(left)
        body.addLayout(right, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(self._title)
        layout.addLayout(body, 1)
        self.refresh()
        self.retranslate()

    @property
    def current(self) -> Car | None:
        """The selected car, as it is saved."""
        return self._car if self._car and self._car.id else None

    @property
    def is_editing(self) -> bool:
        return self._car is not None and (not self._car.id or self._typed() != self._car)

    def select(self, car_id: str) -> None:
        """Ignored while the user is writing, so that nothing written is lost."""
        if not self.is_editing and (not self.current or self.current.id != car_id):
            self.refresh(car_id)

    def mark_connected(self, car_id: str) -> None:
        """Mark the connected car in the list. What the user is looking at is not changed."""
        if car_id == self._connected:
            return
        self._connected = car_id
        self._fill_list(self.current.id if self.current else "")  # it may be a new one
        self._show()

    def refresh(self, car_id: str | None = None) -> None:
        """Read the cars again, and show one of them."""
        car = self._fill_list(car_id or (self.current.id if self.current else ""))
        self._show_car(car)
        self.selected.emit(car.id if car else "")

    def _fill_list(self, wanted: str) -> Car | None:
        """Return the car that is wanted, if it is there."""
        car = None
        with QSignalBlocker(self.list):
            self.list.clear()
            for each in self._read_cars():
                item = QListWidgetItem(each.name)
                if each.id == self._connected:
                    item.setText(f"{CONNECTED}  {each.name}")
                    item.setToolTip(self._translate("cars.connected"))
                item.setData(ID, each.id)
                self.list.addItem(item)
                if each.id == wanted:
                    self.list.setCurrentItem(item)
                    car = each
        return car

    def _read_cars(self) -> list[Car]:
        try:
            return self._history.cars() if self._history else []
        except StorageError as error:
            self._status = (f"history.failed.{error.key}", {})
            return []

    def _on_selected(self, item: QListWidgetItem | None) -> None:
        self._status = None
        car_id = item.data(ID) if item else ""
        cars = {car.id: car for car in self._read_cars()}
        self._show_car(cars.get(car_id))
        self.selected.emit(car_id)

    def _start_new(self) -> None:
        self._status = None
        with QSignalBlocker(self.list):
            self.list.setCurrentRow(-1)
        self._show_car(Car())
        self.selected.emit("")
        self.fields["name"].setFocus()

    def _show_car(self, car: Car | None) -> None:
        self._car = car
        self._is_vin_locked = False
        if car and car.id and self._history:
            try:
                self._is_vin_locked = self._history.is_vin_locked(car.id)
            except StorageError:
                self._is_vin_locked = True
        for name, field in self.fields.items():
            value = getattr(car, name) if car else None
            field.setText("" if value is None else str(value))
        with QSignalBlocker(self.notes):
            self.notes.setPlainText(car.notes if car else "")
        self.fields["vin"].setReadOnly(self._is_vin_locked)
        self._warned_about = None
        self._show()

    def _typed(self) -> Car:
        """The car as it is written in the form."""
        assert self._car
        text = {name: field.text().strip() for name, field in self.fields.items()}
        return replace(
            self._car,
            name=text["name"],
            registration=text["registration"],
            make=text["make"],
            model=text["model"],
            year=int(text["year"]) if text["year"] else None,
            engine=text["engine"],
            vin=tidy_vin(text["vin"]),
            notes=self.notes.toPlainText().strip(),
        )

    def _on_edited(self) -> None:
        self._status = None
        self._show()

    def _undo(self) -> None:
        self._status = None
        self.refresh()

    def save(self) -> bool:
        """Return whether it is saved. An unusual VIN is only saved when asked again."""
        if not self.is_editing or not self._history:
            return True
        car = self._typed()
        assert self._car
        is_new_vin = car.vin is not None and car.vin != self._car.vin
        if is_new_vin and not is_usual_vin(car.vin or "") and self._warned_about != car.vin:
            self._warned_about = car.vin
            self._status = ("cars.unusual_vin", {"length": len(car.vin or "")})
            self._show()
            return False
        try:
            if car.id:
                self._history.change_car(car)
            else:
                car = self._history.add_car(car)
        except StorageError as error:
            self._status = (f"history.failed.{error.key}", {})
            self._show()
            return False
        self._status = ("cars.saved", {})
        self.refresh(car.id)
        self.changed.emit()
        return True

    def retranslate(self) -> None:
        self._title.setText(self._translate("cars.title"))
        for name, label in self._labels.items():
            label.setText(self._translate(f"cars.{name}"))
        self.new_button.setText(self._translate("cars.action.new"))
        self.save_button.setText(self._translate("cars.action.save"))
        self.undo_button.setText(self._translate("cars.action.undo"))
        self.history_button.setText(self._translate("cars.action.history"))
        self._show()

    def _show(self) -> None:
        is_editing = self.is_editing
        self._form.setVisible(self._car is not None)
        # Another car cannot be chosen before what is written is saved or undone
        self.list.setDisabled(is_editing)
        self.new_button.setDisabled(is_editing or self._history is None)
        self.save_button.setVisible(self._car is not None)
        self.save_button.setEnabled(is_editing)
        self.undo_button.setVisible(is_editing)
        self.history_button.setVisible(self.current is not None and not is_editing)
        if self._status:
            key, values = self._status
            self.status.setText(self._translate(key, **values))
        elif self._car is None:
            key = "cars.choose" if self.list.count() else "cars.none"
            self.status.setText(self._translate(key))
        else:
            self.status.setText(self._translate("cars.vin_locked") if self._is_vin_locked else "")
        self.status.setVisible(bool(self.status.text()))
