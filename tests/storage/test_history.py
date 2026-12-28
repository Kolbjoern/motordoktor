"""Cars and readings, and the last check before anything is saved to a car."""

from collections.abc import Iterator
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from motordoktor.diagnostics.codes import Codes
from motordoktor.diagnostics.results import (
    CanError,
    Disconnected,
    Garbled,
    NoAnswer,
    NotSupported,
    Value,
)
from motordoktor.storage.database import Database, StorageError
from motordoktor.storage.history import Car, History, Reading
from tests.cars import VIN_A, VIN_B

NORWAY = timezone(timedelta(hours=1))
START = datetime(2027, 1, 4, 18, 30, tzinfo=NORWAY)
CODES: Codes = {"stored": {"7E8": Value(("P0133", "P0133")), "7E9": Value(())}}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def history(tmp_path: Path, clock: Clock) -> Iterator[History]:
    made = History(Database(tmp_path / "x.db"), clock)
    yield made
    made.database.close()


def reading(*vins: str, codes: Codes = CODES) -> Reading:
    return Reading(codes, {"stored": "7E8…"}, vins, "Fake", "6", "2027/x.jsonl", 1234)


def test_what_is_saved_comes_back(history: History, clock: Clock) -> None:
    car = history.add_car(Car(name="A", vin=VIN_A, make="Toyota", year=2014, notes="x\ny"))
    assert history.cars() == [car]
    saved = history.save(car.id, reading(VIN_A))
    assert saved.codes == CODES
    assert (saved.time, saved.time.utcoffset()) == (START, timedelta(hours=1))
    assert (saved.is_confirmed, saved.is_complete, saved.is_clock_wrong) == (True, True, False)
    assert saved.mileage == 1234
    assert history.readings(car.id) == [saved]
    assert history.database.rows("SELECT raw FROM reply") == [("7E8…",)]
    stored = history.car(car.id)
    assert stored == replace(car, protocol="6")


@pytest.mark.parametrize(
    ("codes", "is_complete"),
    [
        ({"stored": {"7E8": NotSupported()}}, True),
        ({"stored": {"7E8": Value(())}, "permanent": NoAnswer(car_is_there=True)}, True),
        ({"stored": {"7E8": Value(()), "": Garbled("")}}, False),
        ({"stored": {"7E8": Value(("P0001",))}, "pending": Disconnected()}, False),
        ({"stored": CanError(), "pending": {"7E8": NoAnswer()}}, False),
    ],
)
def test_a_missing_answer_never_becomes_no_codes(
    history: History, codes: Codes, is_complete: bool
) -> None:
    car = history.add_car(Car(name="A"))
    saved = history.save(car.id, reading(codes=codes))
    assert saved.codes == codes
    assert saved.is_complete == is_complete


# The right car


@pytest.mark.parametrize(
    ("stored", "read", "is_saved"),
    [
        (VIN_A, (VIN_A,), True),
        (VIN_A, (VIN_B,), False),
        (None, (VIN_A,), False),  # it must first be stored in the profile
        (VIN_A, (), True),  # the user has said that it is this one
        (None, (), True),
        (None, (VIN_A, VIN_B), True),
        (VIN_A, (VIN_A, VIN_B), True),
        ("OTHER", (VIN_A, VIN_B), False),
    ],
)
def test_saving_is_refused_for_another_vin(
    history: History, stored: str | None, read: tuple[str, ...], is_saved: bool
) -> None:
    car = history.add_car(Car(name="A", vin=stored))
    if is_saved:
        assert history.save(car.id, reading(*read)).is_confirmed == (len(read) == 1)
        return
    with pytest.raises(StorageError, match="wrong_car"):
        history.save(car.id, reading(*read))
    assert history.readings(car.id) == []


def test_vin_can_be_corrected_only_until_something_is_saved(history: History) -> None:
    car = history.add_car(Car(name="A", vin="TYPED WRONG"))
    car = replace(car, vin=None)
    history.change_car(car)
    history.save(car.id, reading())  # not confirmed, so it says nothing about the VIN
    car = history.give_vin(car.id, VIN_A)
    history.save(car.id, reading(VIN_A))
    for vin in (VIN_B, None):
        with pytest.raises(StorageError, match="vin_locked"):
            history.change_car(replace(car, vin=vin))
    history.change_car(replace(car, name="B"))
    with pytest.raises(StorageError, match="wrong_car"):
        history.give_vin(car.id, VIN_B)
    assert [(c.name, c.vin) for c in history.cars()] == [("B", VIN_A)]


def test_cars_cannot_be_confused(history: History) -> None:
    history.add_car(Car(name="Caddy", vin=VIN_A))
    other = history.add_car(Car(name="Caddy 2"))
    for car, key in (
        (replace(other, name="CADDY"), "name_taken"),
        (replace(other, name=" "), "name_missing"),
        (replace(other, vin=VIN_A), "vin_taken"),
    ):
        with pytest.raises(StorageError, match=key) as error:
            history.change_car(car)
        assert VIN_A not in str(error.value)
        with pytest.raises(StorageError, match=key):
            history.add_car(car)
    assert len(history.cars()) == 2


# The clock


def test_wrong_clock(history: History, clock: Clock) -> None:
    car = history.add_car(Car(name="A"))
    history.save(car.id, reading())
    assert not history.is_clock_behind()
    clock.now = START - timedelta(seconds=30)  # adjusted a little
    assert not history.is_clock_behind()
    clock.now = datetime(2010, 1, 1, tzinfo=NORWAY)
    assert history.is_clock_behind()
    history.save(car.id, reading())
    clock.now = START + timedelta(days=1)
    assert not history.is_clock_behind()
    history.save(car.id, reading())
    # In the order they were made, although one says 2010
    found = [(r.time.year, r.time.day, r.is_clock_wrong) for r in history.readings(car.id)]
    assert found == [(2027, 5, False), (2010, 1, True), (2027, 4, False)]


def test_changing_to_summer_time_is_not_a_wrong_clock(history: History, clock: Clock) -> None:
    summer = timezone(timedelta(hours=2))
    clock.now = datetime(2027, 10, 31, 2, 59, tzinfo=summer)
    car = history.add_car(Car(name="A"))
    clock.now = datetime(2027, 10, 31, 2, 5, tzinfo=NORWAY)
    assert not history.is_clock_behind()
    assert not history.save(car.id, reading()).is_clock_wrong
