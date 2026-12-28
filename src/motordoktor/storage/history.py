"""Cars and their saved readings. The last check that nothing is saved to the wrong car is here."""

import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from motordoktor import __version__
from motordoktor.diagnostics.answers import DataByUnit
from motordoktor.diagnostics.codes import Codes
from motordoktor.diagnostics.details import Details
from motordoktor.diagnostics.freeze_frame import FramesByUnit, FreezeFrame
from motordoktor.diagnostics.results import (
    CanError,
    Disconnected,
    Failure,
    Garbled,
    NoAnswer,
    NotRecorded,
    NotSupported,
    Value,
)
from motordoktor.storage.database import Database, StorageError

CLOCK_TOLERANCE = timedelta(minutes=1)  # a clock may be adjusted a little

ANSWERED = "answered"
FAILURES: dict[str, Failure] = {
    "not_supported": NotSupported(),
    "no_answer": NoAnswer(),
    "not_answered": NoAnswer(car_is_there=True),
    "garbled": Garbled(""),
    "can_error": CanError(),
    "disconnected": Disconnected(),
    "not_recorded": NotRecorded(),
}


@dataclass(frozen=True, slots=True)
class Car:
    id: str = ""
    name: str = ""
    vin: str | None = None
    make: str = ""
    model: str = ""
    year: int | None = None
    engine: str = ""
    registration: str = ""
    notes: str = ""
    protocol: str = ""


COLUMNS = [each.name for each in fields(Car)]


@dataclass(frozen=True, slots=True)
class Reading:
    """What was read, and how. The VINs are those the car gave when it was read."""

    codes: Codes
    raw: dict[str, str]
    vins: tuple[str, ...]
    adapter: str
    protocol: str
    log_file: str
    mileage: int | None = None
    details: Details | None = None
    raw_details: dict[str, str] = field(default_factory=dict)  # for each request


@dataclass(frozen=True, slots=True)
class SavedReading:
    id: str
    time: datetime  # with the local time offset where it was read
    is_clock_wrong: bool
    is_confirmed: bool  # the car itself gave the VIN
    is_complete: bool
    mileage: int | None
    codes: Codes
    details: Details | None = None  # None if it was read by a version that did not ask for them


def _outcome(result: Value[Any] | Failure) -> str:
    if isinstance(result, Value):
        return ANSWERED
    if isinstance(result, NoAnswer):
        return "not_answered" if result.car_is_there else "no_answer"
    return next(name for name, failure in FAILURES.items() if type(failure) is type(result))


def _failure(outcome: str) -> Failure:
    return FAILURES.get(outcome, Garbled(outcome))


def has_all_codes(codes: Codes) -> bool:
    """Whether every question about codes got an answer. "Not supported" is also an answer."""
    results: list[Value[Any] | Failure] = []
    for result in codes.values():
        results += result.values() if isinstance(result, dict) else [result]
    return all(_is_answer(result) for result in results)


def _is_answer(result: Value[Any] | Failure) -> bool:
    return _outcome(result) in (ANSWERED, "not_supported", "not_answered")


def _has_all_details(details: Details) -> bool:
    results: list[Value[Any] | Failure] = [
        *(details.status.values() if isinstance(details.status, dict) else [details.status]),
        *details.frames.values(),
    ]
    if details.frames_problem:
        results.append(details.frames_problem)
    return all(_is_answer(result) for result in results)


def _digits(answer: Value[bytes] | Failure) -> str:
    return answer.value.hex().upper() if isinstance(answer, Value) else ""


def _answer(outcome: str, digits: str) -> Value[bytes] | Failure:
    return Value(bytes.fromhex(digits)) if outcome == ANSWERED else _failure(outcome)


class History:
    def __init__(
        self, database: Database, now: Callable[[], datetime] = lambda: datetime.now().astimezone()
    ) -> None:
        self.database = database
        self._now = now

    # Cars

    def cars(self) -> list[Car]:
        rows = self.database.rows(f"SELECT {', '.join(COLUMNS)} FROM car")
        return sorted((Car(*row) for row in rows), key=lambda car: car.name.casefold())

    def car(self, car_id: str) -> Car | None:
        rows = self.database.rows(f"SELECT {', '.join(COLUMNS)} FROM car WHERE id = ?", (car_id,))
        return Car(*rows[0]) if rows else None

    def add_car(self, car: Car) -> Car:
        car = replace(car, id=str(uuid.uuid4()))
        with self.database.transaction() as connection:
            self._check_unique(car)
            time, offset, _ = self._stamp()
            values = [getattr(car, name) for name in COLUMNS]
            marks = ", ".join("?" * (len(values) + 2))
            connection.execute(
                f"INSERT INTO car ({', '.join(COLUMNS)}, created_utc, utc_offset) VALUES ({marks})",
                [*values, time, offset],
            )
        return car

    def change_car(self, car: Car) -> None:
        """The protocol is not changed, since it comes from the car."""
        names = [name for name in COLUMNS if name not in ("id", "protocol")]
        with self.database.transaction() as connection:
            stored = self.car(car.id)
            if stored is None:
                raise StorageError("failed", "the car is not there")
            if stored.vin != car.vin and self.is_vin_locked(car.id):
                raise StorageError("vin_locked")
            self._check_unique(car)
            connection.execute(
                f"UPDATE car SET {', '.join(f'{name} = ?' for name in names)} WHERE id = ?",
                [*(getattr(car, name) for name in names), car.id],
            )
            self._stamp()

    def give_vin(self, car_id: str, vin: str) -> Car:
        """The user says that the connected car, which gave this VIN, is this one."""
        car = self.car(car_id)
        if car is None or car.vin not in (None, vin):
            raise StorageError("wrong_car")
        car = replace(car, vin=vin)
        self.change_car(car)
        return car

    def is_vin_locked(self, car_id: str) -> bool:
        """Changing it would let another car's readings be saved together with these."""
        query = "SELECT 1 FROM session WHERE car_id = ? AND car_confirmed LIMIT 1"
        return bool(self.database.rows(query, (car_id,)))

    def _check_unique(self, car: Car) -> None:
        if not car.name.strip():
            raise StorageError("name_missing")
        for other in self.cars():
            if other.id == car.id:
                continue
            if other.name.casefold() == car.name.casefold():
                raise StorageError("name_taken")
            if car.vin and other.vin == car.vin:
                raise StorageError("vin_taken")

    # Readings

    def save(self, car_id: str, reading: Reading) -> SavedReading:
        """Save everything or nothing. Refused if the VIN is not the one in the profile."""
        with self.database.transaction() as connection:
            car = self.car(car_id)
            if car is None:
                raise StorageError("failed", "the car is not there")
            is_confirmed = len(reading.vins) == 1
            # Without exactly one VIN, the user has said which car it is
            fits = car.vin in reading.vins or not reading.vins
            if not fits and (is_confirmed or car.vin is not None):
                raise StorageError("wrong_car")
            time, offset, clock_wrong = self._stamp()
            session = str(uuid.uuid4())
            is_complete = has_all_codes(reading.codes)
            if reading.details:
                is_complete = is_complete and _has_all_details(reading.details)
            connection.execute(
                """INSERT INTO session (id, car_id, time_utc, utc_offset, clock_wrong, program,
                    adapter, protocol, log_file, car_confirmed, complete, mileage)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session, car_id, time, offset, clock_wrong, __version__, reading.adapter,
                    reading.protocol, reading.log_file, is_confirmed, is_complete,
                    reading.mileage,
                ),
            )  # fmt: skip
            for kind, result in reading.codes.items():
                by_unit = result if isinstance(result, dict) else {}
                outcome = ANSWERED if isinstance(result, dict) else _outcome(result)
                connection.execute(
                    "INSERT INTO reply (session_id, kind, outcome, raw) VALUES (?, ?, ?, ?)",
                    (session, kind, outcome, reading.raw.get(kind, "")),
                )
                for unit, answer in by_unit.items():
                    connection.execute(
                        "INSERT INTO unit_reply (session_id, kind, unit, outcome)"
                        " VALUES (?, ?, ?, ?)",
                        (session, kind, unit, _outcome(answer)),
                    )
                    codes = answer.value if isinstance(answer, Value) else ()
                    connection.executemany(
                        "INSERT INTO code (session_id, kind, unit, position, code)"
                        " VALUES (?, ?, ?, ?, ?)",
                        [(session, kind, unit, n, code) for n, code in enumerate(codes)],
                    )
            if reading.details:
                self._save_details(connection, session, reading.details, reading.raw_details)
            connection.execute(
                "UPDATE car SET protocol = ? WHERE id = ?", (reading.protocol, car_id)
            )
        return self.readings(car_id, session)[0]

    def readings(self, car_id: str, only: str | None = None) -> list[SavedReading]:
        """The last saved first, whatever the clock said."""
        found = self.database.rows(
            """SELECT id, time_utc, utc_offset, clock_wrong, car_confirmed, complete, mileage
                FROM session WHERE car_id = ? AND (? IS NULL OR id = ?) ORDER BY number DESC""",
            (car_id, only, only),
        )
        result = []
        for session, time, offset, clock_wrong, confirmed, complete, mileage in found:
            local = timezone(timedelta(minutes=offset))
            result.append(
                SavedReading(
                    session,
                    datetime.fromisoformat(time).astimezone(local),
                    bool(clock_wrong),
                    bool(confirmed),
                    bool(complete),
                    mileage,
                    self._codes(session),
                    self._details(session),
                )
            )
        return result

    def _codes(self, session: str) -> Codes:
        codes: Codes = {}
        for kind, outcome in self.database.rows(
            "SELECT kind, outcome FROM reply WHERE session_id = ? ORDER BY rowid", (session,)
        ):
            codes[kind] = {} if outcome == ANSWERED else _failure(outcome)
        for kind, unit, outcome in self.database.rows(
            "SELECT kind, unit, outcome FROM unit_reply WHERE session_id = ? ORDER BY rowid",
            (session,),
        ):
            by_unit = codes[kind]
            assert isinstance(by_unit, dict)
            if outcome != ANSWERED:
                by_unit[unit] = _failure(outcome)
                continue
            found = self.database.rows(
                "SELECT code FROM code WHERE session_id = ? AND kind = ? AND unit = ?"
                " ORDER BY position",
                (session, kind, unit),
            )
            by_unit[unit] = Value(tuple(code for (code,) in found))
        return codes

    # The warning light, the self-tests and the freeze frame

    def _save_details(
        self, connection: sqlite3.Connection, session: str, details: Details, raw: dict[str, str]
    ) -> None:
        status = details.status
        problem = details.frames_problem
        connection.executemany(
            "INSERT INTO detail (session_id, kind, outcome) VALUES (?, ?, ?)",
            [
                (session, "status", ANSWERED if isinstance(status, dict) else _outcome(status)),
                (session, "freeze_frame", _outcome(problem) if problem else ANSWERED),
            ],
        )
        connection.executemany(
            "INSERT INTO raw_answer (session_id, request, raw) VALUES (?, ?, ?)",
            [(session, request, answer) for request, answer in raw.items()],
        )
        connection.executemany(
            "INSERT INTO unit_status (session_id, unit, outcome, data) VALUES (?, ?, ?, ?)",
            [
                (session, unit, _outcome(answer), _digits(answer))
                for unit, answer in (status.items() if isinstance(status, dict) else ())
            ],
        )
        for unit, answer in details.frames.items():
            frame = answer.value if isinstance(answer, Value) else FreezeFrame("")
            frame_id = str(uuid.uuid4())
            connection.execute(
                "INSERT INTO freeze_frame (id, session_id, unit, outcome, code)"
                " VALUES (?, ?, ?, ?, ?)",
                (frame_id, session, unit, _outcome(answer), frame.code),
            )
            connection.executemany(
                "INSERT INTO freeze_value (frame_id, value, outcome, data) VALUES (?, ?, ?, ?)",
                [(frame_id, n, _outcome(v), _digits(v)) for n, v in frame.values.items()],
            )

    def _details(self, session: str) -> Details | None:
        rows = self.database.rows
        outcomes = dict(rows("SELECT kind, outcome FROM detail WHERE session_id = ?", (session,)))
        if not outcomes:
            return None
        status: DataByUnit | Failure
        if outcomes["status"] == ANSWERED:
            status = {
                unit: _answer(outcome, data)
                for unit, outcome, data in rows(
                    "SELECT unit, outcome, data FROM unit_status WHERE session_id = ?"
                    " ORDER BY rowid",
                    (session,),
                )
            }
        else:
            status = _failure(outcomes["status"])
        frames: FramesByUnit = {}
        for frame_id, unit, outcome, code in rows(
            "SELECT id, unit, outcome, code FROM freeze_frame WHERE session_id = ? ORDER BY rowid",
            (session,),
        ):
            if outcome != ANSWERED:
                frames[unit] = _failure(outcome)
                continue
            values = rows(
                "SELECT value, outcome, data FROM freeze_value WHERE frame_id = ? ORDER BY value",
                (frame_id,),
            )
            frames[unit] = Value(FreezeFrame(code, {n: _answer(o, data) for n, o, data in values}))
        problem = outcomes["freeze_frame"]
        return Details(status, frames, None if problem == ANSWERED else _failure(problem))

    # The user's own descriptions

    def own_descriptions(self, car_id: str) -> dict[str, str]:
        """For this car only, since the same number may mean something else on another."""
        query = "SELECT code, text FROM own_description WHERE car_id = ? AND text != ''"
        return dict(self.database.rows(query, (car_id,)))

    def describe(self, car_id: str, code: str, text: str) -> None:
        """An empty text removes it. The row stays, so that it is known that it was removed."""
        with self.database.transaction() as connection:
            time, offset, _ = self._stamp()
            connection.execute(
                """INSERT INTO own_description (id, car_id, code, text, changed_utc, utc_offset)
                    VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (car_id, code) DO UPDATE SET
                    text = excluded.text, changed_utc = excluded.changed_utc,
                    utc_offset = excluded.utc_offset""",
                (str(uuid.uuid4()), car_id, code, text.strip(), time, offset),
            )

    # Time

    def is_clock_behind(self) -> bool:
        """The clock is earlier than when something was last saved, so it is or was wrong."""
        last = self.database.meta("last_saved")
        return last is not None and self._now() < datetime.fromisoformat(last) - CLOCK_TOLERANCE

    def _stamp(self) -> tuple[str, int, bool]:
        """The time in UTC, the local offset in minutes, and whether the clock seems wrong.

        Compared with the last thing saved, not the latest time, so that one entry from a clock
        that was years ahead does not make every later entry look wrong.
        """
        now = self._now()
        offset = now.utcoffset() or timedelta()
        time = now.astimezone(UTC).isoformat(timespec="seconds")
        is_behind = self.is_clock_behind()
        self.database.set_meta("last_saved", time)
        return time, int(offset.total_seconds() // 60), is_behind
