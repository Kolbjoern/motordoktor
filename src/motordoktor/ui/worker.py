"""The background worker. It owns the connection, so the window never has to wait."""

import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from motordoktor.connection.ports import UsbPort
from motordoktor.connection.recording import RecordingError, read_recording
from motordoktor.diagnostics.results import Failure
from motordoktor.diagnostics.vehicle import VehicleInfo
from motordoktor.services.session import Session
from motordoktor.storage.history import History


class Worker(QObject):
    """Lives in its own thread. Everything except `cancel` is called through signals."""

    connected = Signal(object)  # VehicleInfo
    connecting_failed = Signal(object)  # Failure, or None for an unexpected error
    recording_opened = Signal(object)  # Recording, before the replay starts
    recording_failed = Signal()  # the file cannot be read, so there is nothing to connect to
    codes_read = Signal(object)  # Scan, or None for an unexpected error
    disconnected = Signal()

    def __init__(self, log_directory: Path, history: History | None = None) -> None:
        super().__init__()
        self._session = Session(log_directory, history)

    def cancel(self) -> None:
        """Safe to call from the window's thread."""
        self._session.cancel()

    @Slot(str, int)
    def connect_to(self, host: str, port: int) -> None:
        self._connect(lambda: self._session.connect(host, port))

    @Slot(object, int)
    def connect_to_usb(self, port: UsbPort, last_speed: int) -> None:
        self._connect(lambda: self._session.connect_usb(port, last_speed))

    @Slot()
    def connect_to_demo(self) -> None:
        self._connect(self._session.connect_demo)

    @Slot(str, bool)
    def replay(self, path: str, original_speed: bool) -> None:
        try:
            recording = read_recording(Path(path))
        except (OSError, RecordingError) as error:
            print(f"Replay: {error!r}", file=sys.stderr)
            self.recording_failed.emit()
            return
        self.recording_opened.emit(recording)
        self._connect(lambda: self._session.connect_replay(recording, original_speed))

    def _connect(self, connect: Callable[[], VehicleInfo | Failure]) -> None:
        try:
            result = connect()
        except Exception as error:
            self._session.note_program_error(error)
            self._session.close()
            self.connecting_failed.emit(None)
            raise  # shown in the terminal, and never hidden
        if isinstance(result, VehicleInfo):
            self.connected.emit(result)
        else:
            self.connecting_failed.emit(result)

    @Slot(str)
    def use_car(self, car_id: str) -> None:
        self._session.use_car(car_id)

    @Slot(object)
    def read_codes(self, mileage: int | None) -> None:
        try:
            result = self._session.scan(mileage)
        except Exception as error:
            self._session.note_program_error(error)
            self._session.close()
            self.codes_read.emit(None)
            self.disconnected.emit()
            raise
        self.codes_read.emit(result)
        if not self._session.is_connected:
            self.disconnected.emit()

    @Slot()
    def disconnect_now(self) -> None:
        self._session.disconnect()
        self.disconnected.emit()
