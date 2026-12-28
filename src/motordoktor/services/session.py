"""One connection to a car, from connecting to disconnecting. Works without a window."""

import contextlib
import threading
import traceback
from collections.abc import Callable
from pathlib import Path

from motordoktor.adapter.elm327 import CancelledError, Elm327
from motordoktor.connection.base import Connection, ConnectionLostError, NoRecordedAnswerError
from motordoktor.connection.demo import DemoConnection
from motordoktor.connection.log import CommunicationLog
from motordoktor.connection.port import TcpConnection, UsbConnection
from motordoktor.connection.ports import UsbPort
from motordoktor.connection.recording import REPLAY, Recording
from motordoktor.connection.replay import ReplayConnection
from motordoktor.diagnostics.codes import SERVICES, Codes, CodesByUnit, read_codes
from motordoktor.diagnostics.results import Disconnected, Failure, NotRecorded
from motordoktor.diagnostics.vehicle import VehicleInfo, read_vehicle


class Session:
    """Must be used from one thread only, except for `cancel`."""

    def __init__(self, log_directory: Path) -> None:
        self._log_directory = log_directory
        self._cancelled = threading.Event()
        self._log: CommunicationLog | None = None
        self._connection: Connection | None = None
        self._adapter: Elm327 | None = None

    @property
    def is_connected(self) -> bool:
        return self._adapter is not None

    def cancel(self) -> None:
        """Make a waiting request give up. Can be called from any thread.

        Nothing more is sent until `disconnect` has been called.
        """
        self._cancelled.set()

    def connect(self, host: str, port: int) -> VehicleInfo | Failure:
        """Connect to the emulator, find the car and ask what it is."""
        return self._connect(f"tcp {host}:{port}", lambda log: TcpConnection(host, port, log))

    def connect_usb(self, port: UsbPort, last_speed: int = 0) -> VehicleInfo | Failure:
        return self._connect(
            f"serial {port.device} {port.name}",
            lambda log: UsbConnection(port.device, last_speed, log),
        )

    def connect_demo(self) -> VehicleInfo | Failure:
        """Connect to the made-up car. The log is marked as a demo."""
        return self._connect("demo", DemoConnection)

    def connect_replay(
        self, recording: Recording, original_speed: bool = False
    ) -> VehicleInfo | Failure:
        """Connect to what a car answered earlier. The log is marked as a replay."""
        return self._connect(
            REPLAY + recording.connection.removeprefix(REPLAY),
            lambda log: ReplayConnection(recording, original_speed, log),
        )

    def _connect(
        self, description: str, open_connection: Callable[[CommunicationLog], Connection]
    ) -> VehicleInfo | Failure:
        self.close()
        try:
            self._log = CommunicationLog(self._log_directory, description)
            self._connection = open_connection(self._log)
            adapter = Elm327(self._connection, self._cancelled.is_set)
            adapter.set_up()
            failure = adapter.find_car()
            info = None if failure else read_vehicle(adapter)
        except NoRecordedAnswerError as error:
            failure, info = NotRecorded(str(error)), None
        except (ConnectionLostError, CancelledError, OSError) as error:
            return self._disconnected(error)
        if info is None:
            assert failure
            self._event("connecting failed", str(failure))
            self.close()
            return failure
        self._event("result", str(info))
        self._adapter = adapter
        return info

    def read_codes(self) -> Codes:
        """Read every kind of code. If the connection is lost, what was read is kept."""
        self._event("user action", "read codes")
        codes: Codes = {}
        for kind in SERVICES:
            codes[kind] = self._read_codes(kind)
            self._event("result", f"{kind}: {codes[kind]}")
        return codes

    def _read_codes(self, kind: str) -> CodesByUnit | Failure:
        if self._adapter is None:
            return Disconnected()
        try:
            return read_codes(self._adapter, kind)
        except NoRecordedAnswerError as error:
            return NotRecorded(str(error))
        except (ConnectionLostError, CancelledError, OSError) as error:
            return self._disconnected(error)

    def note_program_error(self, error: Exception) -> None:
        """Log an error in the program itself, so that it is part of a problem report."""
        if self._log:
            steps = traceback.extract_tb(error.__traceback__)
            where = " < ".join(f"{Path(s.filename).name}:{s.lineno}" for s in reversed(steps))
            with contextlib.suppress(OSError):
                self._log.event("program error", where=where, detail=repr(error))

    def disconnect(self) -> None:
        """Close, and allow a new connection after `cancel`."""
        self.close()
        self._cancelled.clear()

    def close(self) -> None:
        self._adapter = None
        if self._connection:
            self._connection.close()
            self._connection = None
        if self._log:
            self._event("closed", "")
            with contextlib.suppress(OSError):
                self._log.close()
            self._log = None

    def _disconnected(self, error: Exception) -> Disconnected:
        detail = str(error) or type(error).__name__
        self._event("disconnected", detail)
        self.close()
        return Disconnected(detail, getattr(error, "reason", ""))

    def _event(self, name: str, detail: str) -> None:
        """Note something in the log. A full disk must not stop a clean disconnect."""
        if self._log:
            with contextlib.suppress(OSError):
                self._log.event(name, detail=detail)
