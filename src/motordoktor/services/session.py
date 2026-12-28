"""One connection to a car, from connecting to disconnecting. Works without a window.

A connection belongs to one car. What is read is only saved to that car, and only if the car gives
the same VIN right before and not another one right after, since the plug can be moved to another
car while the adapter stays connected.
"""

import contextlib
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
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
from motordoktor.diagnostics.details import Details
from motordoktor.diagnostics.freeze_frame import FramesByUnit, read_freeze_frames
from motordoktor.diagnostics.results import Disconnected, Failure, NotRecorded
from motordoktor.diagnostics.status import REQUEST as STATUS_REQUEST
from motordoktor.diagnostics.status import read_status
from motordoktor.diagnostics.vehicle import VehicleInfo, ask_vin, different_vins, read_vehicle
from motordoktor.storage.database import StorageError
from motordoktor.storage.history import History, Reading, SavedReading


class Check(Enum):
    """Whether the car is the same as when the connection was made."""

    SAME = "same"
    DIFFERENT = "different"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class NotSaved:
    """The reason is the end of a text key, "history.not_saved.…"."""

    reason: str


@dataclass(frozen=True, slots=True)
class Scan:
    codes: Codes | None  # None if it is another car than when the connection was made
    saved: SavedReading | NotSaved
    details: Details | None = None


class Session:
    """Must be used from one thread only, except for `cancel`."""

    def __init__(self, log_directory: Path, history: History | None = None) -> None:
        self._log_directory = log_directory
        self._history = history
        self._car: str | None = None
        self._vins: tuple[str, ...] = ()  # those the car gave when the connection was made
        self._is_real = False  # the demo and replays are never saved
        self._raw: dict[str, str] = {}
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
        return self._connect(
            f"tcp {host}:{port}", lambda log: TcpConnection(host, port, log), is_real=True
        )

    def connect_usb(self, port: UsbPort, last_speed: int = 0) -> VehicleInfo | Failure:
        return self._connect(
            f"serial {port.device} {port.name}",
            lambda log: UsbConnection(port.device, last_speed, log),
            is_real=True,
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
        self,
        description: str,
        open_connection: Callable[[CommunicationLog], Connection],
        *,
        is_real: bool = False,
    ) -> VehicleInfo | Failure:
        self.close()
        self._is_real = False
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
        self._vins = different_vins(info.vin)
        self._is_real = is_real
        return info

    def use_car(self, car_id: str) -> None:
        """Save what is read from this connection to a car, until disconnecting."""
        self._car = car_id

    def scan(self, mileage: int | None = None) -> Scan:
        """Read the codes and what belongs to them. Saved if it is certain which car it is from."""
        car, vins, is_real, adapter = self._car, self._vins, self._is_real, self._adapter
        log = self._log.path if self._log else None
        before = self._check_car()
        if before is Check.DIFFERENT:
            return self._stop_with_another_car()
        codes = self.read_codes()
        raw = dict(self._raw)
        details, raw_details = self._read_details()
        after = self._check_car()
        if after is Check.DIFFERENT:
            return self._stop_with_another_car()
        if not is_real or not adapter or not log:
            return self._not_saved(codes, details, "not_real")
        if self._history is None:
            return self._not_saved(codes, details, "no_history")
        if car is None:
            return self._not_saved(codes, details, "no_car")
        # Without an answer afterwards, the plug may have been moved to a car that gives no VIN. If
        # the connection was lost instead, what was read before that is from the right car.
        if before is not Check.SAME or (self.is_connected and after is not Check.SAME):
            return self._not_saved(codes, details, "not_checked")
        if not any(isinstance(result, dict) for result in codes.values()):
            return self._not_saved(codes, details, "nothing_read")
        reading = Reading(
            codes, raw, vins, adapter.info.name, adapter.protocol,
            log.relative_to(self._log_directory).as_posix(), mileage, details, raw_details,
        )  # fmt: skip
        try:
            saved = self._history.save(car, reading)
        except StorageError as error:
            return self._not_saved(codes, details, error.key)
        self._event("history", "saved")
        return Scan(codes, saved, details)

    def _not_saved(self, codes: Codes, details: Details, reason: str) -> Scan:
        self._event("history", f"not saved: {reason}")
        return Scan(codes, NotSaved(reason), details)

    def _stop_with_another_car(self) -> Scan:
        """What was read may be from either car, so it is not even shown."""
        self._event("history", "not saved: wrong_car")
        self.close()
        return Scan(None, NotSaved("wrong_car"))

    def _check_car(self) -> Check:
        if self._adapter is None:
            return Check.UNKNOWN
        try:
            vins = different_vins(ask_vin(self._adapter))
        except (ConnectionLostError, CancelledError, OSError) as error:
            self._disconnected(error)
            return Check.UNKNOWN
        if vins == self._vins:
            result = Check.SAME  # also when the car has never given one
        elif vins and not set(vins) & set(self._vins):
            result = Check.DIFFERENT
        else:  # no answer this time, or only one of two control units answered
            result = Check.UNKNOWN
        self._event("car check", result.value)
        return result

    def read_codes(self) -> Codes:
        """Read every kind of code. If the connection is lost, what was read is kept."""
        self._event("user action", "read codes")
        codes: Codes = {}
        self._raw = {}
        for kind in SERVICES:
            codes[kind] = self._read_codes(kind)
            self._event("result", f"{kind}: {codes[kind]}")
        return codes

    def _read_codes(self, kind: str) -> CodesByUnit | Failure:
        if self._adapter is None:
            return Disconnected()
        try:
            codes = read_codes(self._adapter, kind)
            self._raw[kind] = "\r".join(self._adapter.last_lines)
            return codes
        except NoRecordedAnswerError as error:
            return NotRecorded(str(error))
        except (ConnectionLostError, CancelledError, OSError) as error:
            return self._disconnected(error)

    def _read_details(self) -> tuple[Details, dict[str, str]]:
        """Read the warning light, the self-tests and the freeze frame, with the raw answers."""
        raw: dict[str, str] = {}
        if self._adapter is None:
            return Details(Disconnected(), {}, Disconnected()), raw
        frames: FramesByUnit = {}
        try:
            status = read_status(self._adapter)
            raw[STATUS_REQUEST] = "\r".join(self._adapter.last_lines)
        except (ConnectionLostError, CancelledError, OSError) as error:
            lost = self._disconnected(error)
            return Details(lost, {}, lost), raw
        self._event("result", f"status: {status}")
        problem: Failure | None
        try:
            problem = read_freeze_frames(self._adapter, frames, raw)
        except (ConnectionLostError, CancelledError, OSError) as error:
            problem = self._disconnected(error)
        self._event("result", f"freeze frame: {frames} {problem or ''}")
        return Details(status, frames, problem), raw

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
        self._car = None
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
