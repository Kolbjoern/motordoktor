"""The warning light, self-tests, freeze frame and own descriptions in the history."""

from pathlib import Path

import pytest

from motordoktor.diagnostics.codes import Codes
from motordoktor.diagnostics.details import Details
from motordoktor.diagnostics.results import Disconnected, Garbled, NoAnswer, NotSupported, Value
from motordoktor.storage.database import Database, StorageError
from motordoktor.storage.history import Car, History, Reading
from tests.cars import VIN_A, VIN_B
from tests.helpers import frame
from tests.storage.test_database import DETAILS

RAW = {"0101": frame("4101820FEB42"), "020200": "7E8054202000401"}


def reading(details: Details, vin: str = VIN_A) -> Reading:
    codes: Codes = {"stored": {"7E8": Value(("P0401",))}}
    return Reading(codes, {}, (vin,), "Fake", "6", "x.jsonl", None, details, RAW)


@pytest.fixture
def history(tmp_path: Path) -> History:
    return History(Database(tmp_path / "x.db"))


@pytest.mark.parametrize(
    "details",
    [
        DETAILS,
        Details(Disconnected(), {}, Disconnected()),
        Details(NotSupported(), {"7E8": Garbled("")}, NoAnswer(car_is_there=True)),
        Details({}, {}),
    ],
)
def test_comes_back_unchanged(history: History, details: Details) -> None:
    car = history.add_car(Car(name="A", vin=VIN_A))
    assert history.save(car.id, reading(details)).details == details
    assert history.readings(car.id)[0].details == details
    assert dict(history.database.rows("SELECT request, raw FROM raw_answer")) == RAW
    history.database.close()


def test_nothing_is_saved_to_the_wrong_car(history: History) -> None:
    car = history.add_car(Car(name="A", vin=VIN_A))
    with pytest.raises(StorageError, match="wrong_car"):
        history.save(car.id, reading(DETAILS, VIN_B))
    for table in ("session", "detail", "raw_answer", "unit_status", "freeze_frame"):
        assert history.database.rows(f"SELECT * FROM {table}") == []
    history.database.close()


def test_own_descriptions(history: History) -> None:
    a, b = (history.add_car(Car(name=name)) for name in "AB")
    history.describe(a.id, "P1351", " First ")
    history.describe(a.id, "P1351", "Second")
    history.describe(a.id, "P1352", "Third")
    history.describe(a.id, "P1352", "")
    assert history.own_descriptions(a.id) == {"P1351": "Second"}
    assert history.own_descriptions(b.id) == {}
    history.database.close()
