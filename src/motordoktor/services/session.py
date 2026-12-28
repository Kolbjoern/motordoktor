"""One connection to a car, from connecting to disconnecting. Works without a window."""

import contextlib
import threading
from collections.abc import Callable
from pathlib import Path

from motordoktor.adapter.elm327 import CancelledError, Elm327
from motordoktor.connection.base import Connection, ConnectionLostError
from motordoktor.connection.demo import DemoConnection
from motordoktor.connection.log import CommunicationLog
from motordoktor.connection.recording import REPLAY, Recording
from motordoktor.connection.replay import NoRecordedAnswerError, ReplayConnection
from motordoktor.connection.tcp import TcpConnection
from motordoktor.diagnostics.codes import CodesByUnit, read_stored_codes
from motordoktor.diagnostics.results import Disconnected, Failure, NotRecorded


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

    def connect(self, host: str, port: int) -> Failure | None:
        """Connect and find the car. Returns None when it works."""
        return self._connect(f"tcp {host}:{port}", lambda log: TcpConnection(host, port, log))

    def connect_demo(self) -> Failure | None:
        """Connect to the made-up car. The log is marked as a demo."""
        return self._connect("demo", DemoConnection)

    def connect_replay(self, recording: Recording, original_speed: bool = False) -> Failure | None:
        """Connect to what a car answered earlier. The log is marked as a replay."""
        return self._connect(
            REPLAY + recording.connection.removeprefix(REPLAY),
            lambda log: ReplayConnection(recording, original_speed, log),
        )

    def _connect(
        self, description: str, open_connection: Callable[[CommunicationLog], Connection]
    ) -> Failure | None:
        self.close()
        try:
            self._log = CommunicationLog(self._log_directory, description)
            self._connection = open_connection(self._log)
            adapter = Elm327(self._connection, self._cancelled.is_set)
            adapter.set_up()
            failure = adapter.find_car()
        except NoRecordedAnswerError as error:
            failure = NotRecorded(str(error))
        except (ConnectionLostError, CancelledError, OSError) as error:
            return self._disconnected(error)
        if failure:
            self._event("connecting failed", str(failure))
            self.close()
            return failure
        self._adapter = adapter
        return None

    def read_stored_codes(self) -> CodesByUnit | Failure:
        if self._adapter is None:
            return Disconnected()
        self._event("user action", "read stored codes")
        try:
            result = read_stored_codes(self._adapter)
        except NoRecordedAnswerError as error:
            result = NotRecorded(str(error))
        except (ConnectionLostError, CancelledError, OSError) as error:
            return self._disconnected(error)
        self._event("result", str(result))
        return result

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
        return Disconnected(detail)

    def _event(self, name: str, detail: str) -> None:
        """Note something in the log. A full disk must not stop a clean disconnect."""
        if self._log:
            with contextlib.suppress(OSError):
                self._log.event(name, detail=detail)
