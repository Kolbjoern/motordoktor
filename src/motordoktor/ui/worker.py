"""The background worker. It owns the connection, so the window never has to wait."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Slot

from motordoktor.diagnostics.results import Failure
from motordoktor.services.session import Session


class Worker(QObject):
    """Lives in its own thread. Everything except `cancel` is called through signals."""

    connected = Signal()
    connecting_failed = Signal(object)  # Failure, or None for an unexpected error
    codes_read = Signal(object)  # CodesByUnit or Failure, or None for an unexpected error
    disconnected = Signal()

    def __init__(self, log_directory: Path) -> None:
        super().__init__()
        self._session = Session(log_directory)

    def cancel(self) -> None:
        """Safe to call from the window's thread."""
        self._session.cancel()

    @Slot(str, int)
    def connect_to(self, host: str, port: int) -> None:
        self._connect(lambda: self._session.connect(host, port))

    @Slot()
    def connect_to_demo(self) -> None:
        self._connect(self._session.connect_demo)

    def _connect(self, connect: Callable[[], Failure | None]) -> None:
        try:
            failure = connect()
        except Exception:
            self._session.close()
            self.connecting_failed.emit(None)
            raise  # shown in the terminal, and never hidden
        if failure:
            self.connecting_failed.emit(failure)
        else:
            self.connected.emit()

    @Slot()
    def read_codes(self) -> None:
        try:
            result = self._session.read_stored_codes()
        except Exception:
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
