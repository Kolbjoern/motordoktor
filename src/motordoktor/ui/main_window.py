"""The main window: status bar at the top, pages to the left, content to the right."""

import sys
from enum import Enum, auto
from pathlib import Path
from typing import override

from PySide6.QtCore import QThread, QTimer, Signal, Slot
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from motordoktor.connection.ports import UsbPort, find_usb_ports
from motordoktor.connection.recording import Recording
from motordoktor.diagnostics.results import Disconnected, Failure
from motordoktor.diagnostics.vehicle import VehicleInfo, different_vins
from motordoktor.i18n.translator import Translator
from motordoktor.platform.usb import missing_port
from motordoktor.services.identify import Ask, Known, identify, make_from_vin, suggested_name
from motordoktor.services.session import NotSaved, Scan
from motordoktor.services.settings import Settings
from motordoktor.services.versions import Installation
from motordoktor.storage.backup import make_backup
from motordoktor.storage.database import FILE_NAME, Database, StorageError
from motordoktor.storage.history import Car, History
from motordoktor.ui.car_page import CarPage
from motordoktor.ui.cars_page import CarsPage
from motordoktor.ui.codes_page import CodesPage
from motordoktor.ui.failures import failure_key
from motordoktor.ui.history_page import HistoryPage
from motordoktor.ui.logs_page import LogsPage, describe_connection, describe_time
from motordoktor.ui.question import CarQuestion
from motordoktor.ui.settings_page import SettingsPage
from motordoktor.ui.theme import CONNECTED, apply_theme, named
from motordoktor.ui.update_page import UpdatePage
from motordoktor.ui.worker import Worker


class State(Enum):
    DISCONNECTED = auto()
    CONNECTING = auto()
    CONNECTED = auto()
    DISCONNECTING = auto()


class Source(Enum):
    USB = auto()
    EMULATOR = auto()
    DEMO = auto()
    REPLAY = auto()


# Shown together with the codes, when they are not from a connected car
PAGES = ("cars", "codes", "history", "car", "logs", "update", "settings")
MARKS = {Source.DEMO: "codes.demo", Source.REPLAY: "codes.replay"}
LOOK_FOR_ADAPTERS = 2000  # milliseconds between each time
# The symbol, so that colour or text alone is never the only signal
SYMBOLS = {
    State.DISCONNECTED: "○",
    State.CONNECTING: "◌",
    State.CONNECTED: CONNECTED,
    State.DISCONNECTING: "◌",
}
ACTIONS = {
    State.DISCONNECTED: "action.connect",
    State.CONNECTING: "action.cancel",
    State.CONNECTED: "action.disconnect",
    State.DISCONNECTING: "action.disconnect",
}


class MainWindow(QMainWindow):
    _connect_requested = Signal(str, int)
    _usb_requested = Signal(object, int)
    _demo_requested = Signal()
    _replay_requested = Signal(str, bool)
    _car_chosen = Signal(str)
    _read_requested = Signal(object)
    _disconnect_requested = Signal()

    def __init__(self, data_directory: Path, installation: Installation | None = None) -> None:
        super().__init__()
        self.restart_requested = False
        self._is_updating = False
        self._settings_path = data_directory / "settings.json"
        self._settings = Settings.load(self._settings_path)
        self._translate = Translator(self._settings.language)
        self.state = State.DISCONNECTED
        self._address = ""
        self._source = Source.EMULATOR
        self._recording: Recording | None = None  # the one that is replayed
        self._problem: tuple[str, str] | None = None  # text key and address
        self._data_directory = data_directory
        self.history_problem: StorageError | None = None
        self._history = self._open_history()
        self._car: Car | None = None  # the connected car, which is where readings are saved
        self._question: Ask | None = None  # must be answered before anything is read

        self.status = QLabel()
        self._has_emulator = installation is None  # only on a developer's computer
        self._ports: list[UsbPort] = []
        self._missing: str | None = None
        self.adapters = QComboBox()
        self.adapters.setMinimumWidth(260)
        self.connect_button = QPushButton()
        self.connect_button.clicked.connect(self._toggle_connection)
        self.demo_button = QPushButton()
        self.demo_button.clicked.connect(self._connect_demo)
        bar = named(QFrame(), "bar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(20, 10, 20, 10)
        bar_layout.addWidget(self.status, 1)
        bar_layout.addWidget(self.adapters)
        bar_layout.addWidget(self.demo_button)
        bar_layout.addWidget(self.connect_button)

        self.problem = named(QLabel(wordWrap=True), "problem")
        self.problem.setContentsMargins(28, 16, 28, 0)

        self.notice = named(QLabel(wordWrap=True), "notice")
        self.notice.setContentsMargins(28, 16, 28, 0)
        self.question = CarQuestion(self._translate)
        self.question.answered.connect(self._on_car_answered)
        self.question.refused.connect(self._on_saving_refused)

        self.navigation = named(QListWidget(), "navigation")
        self.navigation.setFixedWidth(210)
        self.navigation.addItems([""] * len(PAGES))
        self.cars_page = CarsPage(self._translate, self._history)
        self.history_page = HistoryPage(self._translate, self._history)
        self.car_page = CarPage(self._translate)
        self.codes_page = CodesPage(self._translate, self._history)
        self.logs_page = LogsPage(self._translate, data_directory / "logs")
        self.update_page = UpdatePage(self._translate, installation, self._back_up)
        self.settings_page = SettingsPage(self._translate, self._settings, self._has_emulator)
        self.pages = QStackedWidget()
        for page in PAGES:
            self.pages.addWidget(getattr(self, f"{page}_page"))
        self.navigation.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.show_page("codes")

        content = QVBoxLayout()
        content.setSpacing(0)
        content.addWidget(self.notice)
        content.addWidget(self.problem)
        content.addWidget(self.question)
        content.addWidget(self.pages, 1)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.navigation)
        body.addLayout(content, 1)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(bar)
        layout.addLayout(body, 1)
        self.setCentralWidget(central)
        self.resize(1100, 680)

        self._thread = QThread(self)
        self._worker = Worker(data_directory / "logs", self._history)
        self._worker.moveToThread(self._thread)
        self._connect_requested.connect(self._worker.connect_to)
        self._usb_requested.connect(self._worker.connect_to_usb)
        self._demo_requested.connect(self._worker.connect_to_demo)
        self._replay_requested.connect(self._worker.replay)
        self._car_chosen.connect(self._worker.use_car)
        self._read_requested.connect(self._worker.read_codes)
        self._disconnect_requested.connect(self._worker.disconnect_now)
        self._worker.connected.connect(self._on_connected)
        self._worker.connecting_failed.connect(self._on_connecting_failed)
        self._worker.recording_opened.connect(self._on_recording_opened)
        self._worker.recording_failed.connect(self._on_recording_failed)
        self._worker.codes_read.connect(self._on_codes_read)
        self._worker.disconnected.connect(self._on_disconnected)
        self._thread.start()

        self.cars_page.selected.connect(self._show_selected_car)
        self.cars_page.changed.connect(self._on_cars_changed)
        self.cars_page.history_requested.connect(lambda: self.show_page("history"))
        self.history_page.selected.connect(self.cars_page.select)
        self.codes_page.view.described.connect(self.history_page.view.refresh)
        self.history_page.view.described.connect(self.codes_page.view.refresh)
        self._show_selected_car("")
        self.codes_page.read_requested.connect(self._read_codes)
        self.logs_page.replay_requested.connect(self._replay)
        self.settings_page.changed.connect(self._apply_settings)
        self.update_page.busy_changed.connect(self._on_update_busy)
        self.update_page.restart_requested.connect(self._restart)
        self._apply_appearance()
        self._look_for_adapters()
        self._timer = QTimer(self, interval=LOOK_FOR_ADAPTERS)
        self._timer.timeout.connect(self._look_for_adapters)
        self._timer.start()

    @override
    def closeEvent(self, event: QCloseEvent) -> None:
        self._timer.stop()
        self.cars_page.save()  # what is written, if it can be saved
        self.codes_page.view.save_all()
        self.history_page.view.save_all()
        self.hide()  # stopping an update may take a few seconds
        self.update_page.stop()
        self.logs_page.stop()
        self._worker.cancel()
        self._disconnect_requested.emit()
        self._thread.quit()  # after everything already waiting in the thread
        self._thread.wait()
        if self._history:  # last, since a reading that was interrupted is also saved
            self._history.database.close()
        super().closeEvent(event)

    def show_page(self, name: str) -> None:
        self.navigation.setCurrentRow(PAGES.index(name))

    def _open_history(self) -> History | None:
        """Without it, codes can still be read, but nothing is saved. The file is left as it is."""
        try:
            path = self._data_directory / FILE_NAME
            return History(Database(path, before_migration=self._back_up_before_migration))
        except StorageError as error:
            print(f"History: {error}", file=sys.stderr)
            self.history_problem = error
            return None

    def _back_up_before_migration(self, database: Database) -> None:
        """An older version may have made the update without a backup."""
        make_backup(self._data_directory, database, "before changing the layout")

    def _back_up(self, version: str) -> None:
        """Called from the thread that updates."""
        database = self._history.database if self._history else None
        make_backup(self._data_directory, database, f"before {version}")

    def _restart(self) -> None:
        self.restart_requested = True
        self.close()

    def _on_update_busy(self, busy: bool) -> None:
        self._is_updating = busy
        self.cars_page.setDisabled(busy)  # so that nothing is changed after the backup
        self._show_whether_logs_can_be_replayed()
        self._show_state()

    def _look_for_adapters(self) -> None:
        """An adapter may be plugged in at any time. This only reads the system's list."""
        if self.state is not State.DISCONNECTED:
            return
        ports = find_usb_ports(self._settings.last_adapter)
        missing = None if ports else missing_port()
        if (ports, missing) != (self._ports, self._missing) or not self.adapters.count():
            self._ports, self._missing = ports, missing
            self._fill_adapters()

    def _fill_adapters(self) -> None:
        selected = self.adapters.currentData()
        self.adapters.clear()
        for port in self._ports:
            self.adapters.addItem(f"{port.name} ({port.device.rpartition('/')[2]})", port)
        if self._has_emulator:
            self.adapters.addItem(self._translate("adapter.emulator"), "emulator")
        if not self.adapters.count():
            self.adapters.addItem(self._translate("adapter.none"), None)
        kept = [i for i in range(self.adapters.count()) if self.adapters.itemData(i) == selected]
        # A new adapter is chosen over the emulator, but not over another adapter
        if kept and isinstance(selected, UsbPort):
            self.adapters.setCurrentIndex(kept[0])
        self._show_state()

    def _toggle_connection(self) -> None:
        self._problem = None
        chosen = self.adapters.currentData()
        if self.state is State.DISCONNECTED and isinstance(chosen, UsbPort):
            self._source = Source.USB
            self._address = chosen.name
            self._adapter = chosen
            self._set_state(State.CONNECTING)
            is_same = chosen.kind == self._settings.last_adapter
            self._usb_requested.emit(chosen, self._settings.last_speed if is_same else 0)
        elif self.state is State.DISCONNECTED:
            host, port = self._settings.emulator_host, self._settings.emulator_port
            self._address = f"{host}:{port}"
            self._source = Source.EMULATOR
            self._set_state(State.CONNECTING)
            self._connect_requested.emit(host, port)
        else:
            self._set_state(State.DISCONNECTING)
            self._worker.cancel()
            self._disconnect_requested.emit()

    def _connect_demo(self) -> None:
        self._problem = None
        self._source = Source.DEMO
        self._set_state(State.CONNECTING)
        self._demo_requested.emit()

    def _replay(self, path: str, original_speed: bool) -> None:
        self._problem = None
        self._source = Source.REPLAY
        self._recording = None
        self._set_state(State.CONNECTING)
        self._replay_requested.emit(path, original_speed)

    @Slot(object)
    def _on_recording_opened(self, recording: Recording) -> None:
        self._recording = recording

    @Slot()
    def _on_recording_failed(self) -> None:
        if self.state is State.CONNECTING:
            self._problem = ("failure.recording", "")
            self._set_state(State.DISCONNECTED)

    def _read_codes(self, mileage: int | None) -> None:
        name, car_id = (self._car.name, self._car.id) if self._car else ("", "")
        self.codes_page.show_reading(MARKS.get(self._source), name, car_id)
        self._read_requested.emit(mileage)

    # Which car it is

    def _identify(self, info: VehicleInfo) -> None:
        """Find the connected car's profile. The demo and replays have none."""
        if not self._history or self._source not in (Source.USB, Source.EMULATOR):
            return
        vins = different_vins(info.vin)
        selected = self.cars_page.current
        try:
            result = identify(vins, selected, self._history.cars())
            if isinstance(result, Known):
                self._use_car(result.car)
            elif isinstance(result, Ask):
                self._question = result
                self.question.ask(result, selected)
            else:
                self._add_car(result.vin)
        except StorageError as error:
            self._problem = (f"history.failed.{error.key}", "")

    def _add_car(self, vin: str | None) -> None:
        assert self._history
        make = make_from_vin(vin) if vin else ""
        name = suggested_name(make, self._history.cars(), self._translate("cars.new_name"))
        self._use_car(self._history.add_car(Car(name=name, make=make, vin=vin)))

    @Slot(object)
    def _on_car_answered(self, car: Car | None) -> None:
        if not self._question or not self._history or self.state is not State.CONNECTED:
            return
        vin = self._question.vin
        try:
            if car is None:
                self._add_car(vin)
            else:
                self._use_car(self._history.give_vin(car.id, vin) if vin else car)
        except StorageError as error:
            self._problem = (f"history.failed.{error.key}", "")
        self._show_state()

    def _use_car(self, car: Car) -> None:
        """From now on, everything read from this connection is saved to this car."""
        self._car = car
        self._stop_asking()
        self._car_chosen.emit(car.id)
        self._mark_connected_car()
        self._show_whether_codes_can_be_read()

    @Slot()
    def _on_saving_refused(self) -> None:
        self._stop_asking()
        self._show_whether_codes_can_be_read()
        self._show_state()

    def _stop_asking(self) -> None:
        self._question = None
        self.question.ask(None)

    def _show_selected_car(self, car_id: str) -> None:
        self.history_page.show_cars(self._read_cars(), car_id, self._car.id if self._car else "")

    def _mark_connected_car(self) -> None:
        """Show which car is connected, without changing what the user is looking at."""
        self.cars_page.mark_connected(self._car.id if self._car else "")
        self._show_selected_car(self.history_page.car.currentData() or "")

    def _on_cars_changed(self) -> None:
        """The connected car may have got another name."""
        if self._car:
            cars = {car.id: car for car in self._read_cars()}
            self._car = cars.get(self._car.id, self._car)
        self._show_whether_codes_can_be_read()
        self._show_state()

    def _read_cars(self) -> list[Car]:
        try:
            return self._history.cars() if self._history else []
        except StorageError:
            return []

    def _show_whether_codes_can_be_read(self) -> None:
        page = self.codes_page
        if self.state is not State.CONNECTED:
            page.set_state(False, "codes.not_connected")
        elif self._question:
            page.set_state(False, "codes.which_car")
        elif self._car:
            page.set_state(True, "codes.ready_car", is_saving=True, car=self._car.name)
        else:
            page.set_state(True, "codes.ready")

    @Slot(object)
    def _on_connected(self, info: VehicleInfo) -> None:
        if self.state is State.CONNECTING:  # and not cancelled in the meantime
            self.codes_page.forget()
            self._set_state(State.CONNECTED)
            self._identify(info)
            self._show_whether_codes_can_be_read()
            self._show_state()
            self.car_page.show_car(info, MARKS.get(self._source))
            if self._source is Source.USB:
                self._settings.last_adapter = self._adapter.kind
                self._settings.last_speed = info.adapter.speed or 0
                self._save_settings()
            if self._source is Source.REPLAY:
                self.show_page("codes")

    @Slot(object)
    def _on_connecting_failed(self, failure: Failure | None) -> None:
        if self.state is not State.CONNECTING:
            return
        if failure is None or self._source is Source.DEMO:
            key = "failure.unexpected"
        elif isinstance(failure, Disconnected) and self._source is Source.REPLAY:
            key = "failure.replay_disconnected"
        elif isinstance(failure, Disconnected):
            is_usb = self._source is Source.USB
            key = "failure.adapter" if is_usb else "failure.cannot_connect"
            if failure.reason:
                key = failure_key(failure)
        else:
            key = failure_key(failure)
        self._problem = (key, self._address)
        self._set_state(State.DISCONNECTED)

    @Slot(object)
    def _on_codes_read(self, scan: Scan | None) -> None:
        if scan and scan.codes is None:
            self._problem = ("failure.other_car", "")
        self.codes_page.show_result(scan)
        if scan and not isinstance(scan.saved, NotSaved):
            self.history_page.refresh()
        self._show_whether_codes_can_be_read()
        self._show_state()

    @Slot()
    def _on_disconnected(self) -> None:
        if self.state is State.CONNECTING:  # a late message about the previous connection
            return
        self._set_state(State.DISCONNECTED)

    def _set_state(self, state: State) -> None:
        self.state = state
        if state is not State.CONNECTED:
            self._car = None
            self._mark_connected_car()
            self._stop_asking()
        self._show_whether_codes_can_be_read()
        if state is not State.CONNECTED:
            self.car_page.show_car(None)
        self.update_page.set_disconnected(state is State.DISCONNECTED)
        self._show_whether_logs_can_be_replayed()
        if self.logs_page.isVisible():
            self.logs_page.refresh()
        self._show_state()

    def _show_whether_logs_can_be_replayed(self) -> None:
        self.logs_page.set_can_replay(self.state is State.DISCONNECTED and not self._is_updating)

    def _show_state(self) -> None:
        key = f"status.{self.state.name.lower()}"
        values: dict[str, object] = {"address": self._address}
        if self._source is Source.DEMO and self.state is State.CONNECTED:
            key = "status.demo"
        elif self._car:
            key = "status.car"
            values["car"] = self._car.name
        elif self._source is Source.USB and self.state is State.CONNECTED:
            key = "status.usb"
        elif self._source is Source.REPLAY and self.state is not State.DISCONNECTED:
            key = "status.replay"
            if self._recording:
                values["time"] = describe_time(self._recording)
                values["source"] = describe_connection(self._recording, self._translate)
            else:
                key = "status.replay_opening"
        text = self._translate(key, **values)
        self.status.setText(f"{SYMBOLS[self.state]}  {text}")
        self.connect_button.setText(self._translate(ACTIONS[self.state]))
        self.connect_button.setEnabled(
            self.state is not State.DISCONNECTING
            and not self._is_updating
            and (self.state is not State.DISCONNECTED or self.adapters.currentData() is not None)
        )
        self.adapters.setVisible(self.state is State.DISCONNECTED)
        self.adapters.setDisabled(self._is_updating or self.adapters.currentData() is None)
        self.demo_button.setText(self._translate("action.demo"))
        self.demo_button.setDisabled(self._is_updating)
        self.demo_button.setVisible(self.state is State.DISCONNECTED)
        if self._problem:
            key, address = self._problem
            mark = "REPLAY: " if self._source is Source.REPLAY else ""
            self.problem.setText(f"⚠  {mark}{self._translate(key, address=address)}")
        elif self._missing and self.state is State.DISCONNECTED:
            self.problem.setText("⚠  " + self._translate(f"failure.port.{self._missing}"))
        self._show_notice()
        self.problem.setVisible(
            self._problem is not None
            or (self._missing is not None and self.state is State.DISCONNECTED)
        )

    def _show_notice(self) -> None:
        """What applies to everything that is saved."""
        lines = []
        if self.history_problem:
            key = f"history.problem.{self.history_problem.key}"
            lines.append(self._translate(key, version=self.history_problem.detail))
        try:
            if self._history and self._history.is_clock_behind():
                lines.append(self._translate("history.check_clock"))
        except StorageError:
            pass  # shown when something is read or saved
        self.notice.setText("\n".join(f"⚠  {line}" for line in lines))
        self.notice.setVisible(bool(lines))

    def _apply_settings(self) -> None:
        self._translate.set_language(self._settings.language)
        self._apply_appearance()
        self._fill_adapters()
        self._save_settings()

    def _save_settings(self) -> None:
        try:
            self._settings.save(self._settings_path)
        except OSError:
            self.settings_page.problem.show()
        else:
            self.settings_page.problem.hide()

    def _apply_appearance(self) -> None:
        application = QApplication.instance()
        assert isinstance(application, QApplication)
        apply_theme(application, self._settings.theme)
        self.setWindowTitle(self._translate("app.name"))
        for row, page in enumerate(PAGES):
            self.navigation.item(row).setText(self._translate(f"nav.{page}"))
        self.cars_page.retranslate()
        self.history_page.retranslate()
        self.question.retranslate()
        self.car_page.retranslate()
        self.codes_page.retranslate()
        self.logs_page.retranslate()
        self.update_page.retranslate()
        self.settings_page.retranslate()
        self._show_state()
