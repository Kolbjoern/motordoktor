"""Cars and their saved readings. The last check that nothing is saved to the wrong car is here."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass, fields, replace
from datetime import UTC, datetime, timedelta, timezone

from motordoktor import __version__
from motordoktor.diagnostics.codes import Codes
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


COLUMNS = [field.name for field in fields(Car)]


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


@dataclass(frozen=True, slots=True)
class SavedReading:
    id: str
    time: datetime  # with the local time offset where it was read
    is_clock_wrong: bool
    is_confirmed: bool  # the car itself gave the VIN
    is_complete: bool
    mileage: int | None
    codes: Codes


def _outcome(result: Value[tuple[str, ...]] | Failure) -> str:
    if isinstance(result, Value):
        return ANSWERED
    if isinstance(result, NoAnswer):
        return "not_answered" if result.car_is_there else "no_answer"
    return next(name for name, failure in FAILURES.items() if type(failure) is type(result))


def _is_complete(codes: Codes) -> bool:
    """Whether every question got an answer. "Not supported" is also an answer."""
    results: list[Value[tuple[str, ...]] | Failure] = []
    for result in codes.values():
        results += result.values() if isinstance(result, dict) else [result]
    fine = (ANSWERED, "not_supported", "not_answered")
    return all(_outcome(result) in fine for result in results)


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
            is_complete = _is_complete(reading.codes)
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
                )
            )
        return result

    def _codes(self, session: str) -> Codes:
        codes: Codes = {}
        for kind, outcome in self.database.rows(
            "SELECT kind, outcome FROM reply WHERE session_id = ? ORDER BY rowid", (session,)
        ):
            codes[kind] = {} if outcome == ANSWERED else FAILURES.get(outcome, Garbled(outcome))
        for kind, unit, outcome in self.database.rows(
            "SELECT kind, unit, outcome FROM unit_reply WHERE session_id = ? ORDER BY rowid",
            (session,),
        ):
            by_unit = codes[kind]
            assert isinstance(by_unit, dict)
            if outcome != ANSWERED:
                by_unit[unit] = FAILURES.get(outcome, Garbled(outcome))
                continue
            found = self.database.rows(
                "SELECT code FROM code WHERE session_id = ? AND kind = ? AND unit = ?"
                " ORDER BY position",
                (session, kind, unit),
            )
            by_unit[unit] = Value(tuple(code for (code,) in found))
        return codes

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
