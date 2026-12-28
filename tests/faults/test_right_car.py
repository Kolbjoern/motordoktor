"""Nothing may be saved to the wrong car, whatever happens to the plug, the adapter or the car."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from motordoktor.adapter import elm327
from motordoktor.connection.recording import Recording, read_recording
from motordoktor.diagnostics.results import Disconnected, NotRecorded, Value
from motordoktor.diagnostics.vehicle import VehicleInfo
from motordoktor.services.reports import make_report
from motordoktor.services.session import NotSaved, Scan, Session
from motordoktor.storage.database import Database
from motordoktor.storage.history import Car, History, SavedReading
from tests.cars import VIN_A, VIN_B, gives_vin, vin_reply
from tests.helpers import HANG_UP, SILENCE, FakeAdapter, frame, read_log, sent
from tools.check_private_data import scan_text

CODES = {"03": "7E80443010133\r\r>"}
NO_VIN: dict[str, str | None] = {"0902": "NO DATA\r\r>"}
BOTH = {"0902": f"{vin_reply(VIN_A)}\r{vin_reply(VIN_B, '7E9')}\r\r>"}


class ChangingAdapter(FakeAdapter):
    """The plug is moved to another car right after a certain command has been answered."""

    def __init__(self, replies: dict[str, str | None]) -> None:
        super().__init__(CODES | replies)
        self.moved_after = ""
        self.count = 1
        self.then: dict[str, str | None] = {}

    def move(self, after: str, then: dict[str, str | None], count: int = 1) -> None:
        self.moved_after, self.then, self.count = after, then, count

    def answered(self, command: str) -> None:
        if command == self.moved_after:
            self.count -= 1
            if not self.count:
                self.replies |= self.then


class Garage:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.history = History(Database(folder / "x.db"))
        self.a = self.history.add_car(Car(name="A", vin=VIN_A))
        self.b = self.history.add_car(Car(name="B", vin=VIN_B))
        self.unknown = self.history.add_car(Car(name="Unknown"))
        self.session = Session(folder / "logs", self.history)
        self.adapters: list[ChangingAdapter] = []

    def connect(self, replies: dict[str, str | None], car: Car | None) -> ChangingAdapter:
        adapter = ChangingAdapter(replies)
        self.adapters.append(adapter)
        assert isinstance(self.session.connect("127.0.0.1", adapter.port), VehicleInfo)
        if car:
            self.session.use_car(car.id)
        return adapter

    def saved(self) -> dict[str, int]:
        cars = {car.name: len(self.history.readings(car.id)) for car in self.history.cars()}
        return {name: count for name, count in cars.items() if count}


@pytest.fixture
def garage(tmp_path: Path) -> Iterator[Garage]:
    made = Garage(tmp_path)
    yield made
    made.session.close()
    for adapter in made.adapters:
        adapter.close()
    made.history.database.close()


def reason(scan: Scan) -> str:
    assert isinstance(scan.saved, NotSaved)
    return scan.saved.reason


def test_saved_to_the_right_car(garage: Garage) -> None:
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    scan = garage.session.scan(1234)
    assert isinstance(scan.saved, SavedReading)
    assert scan.saved.is_confirmed and scan.saved.is_complete and scan.saved.mileage == 1234
    assert scan.codes == scan.saved.codes
    assert scan.saved.codes["stored"] == {"7E8": Value(("P0133",))}
    assert garage.saved() == {"A": 1}
    assert adapter.received[-7:] == ["0902", "03", "07", "0A", "0101", "020200", "0902"]
    ((raw, log, protocol),) = garage.history.database.rows(
        "SELECT raw, log_file, protocol FROM reply JOIN session ON session.id = session_id"
        " WHERE kind = 'stored'"
    )
    assert raw == "7E80443010133" and protocol == "6"
    assert (garage.folder / "logs" / log).is_file()


@pytest.mark.parametrize("after", ["0902", "03", "07", "0A", "0101", "020200"])
def test_plug_moved_to_another_car(garage: Garage, after: str) -> None:
    """The adapter still has power from USB, so the program does not notice it otherwise."""
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    # Not counting when it connected. After the first check, or between two questions
    adapter.move(after, gives_vin(VIN_B))
    scan = garage.session.scan()
    assert scan.codes is None  # they may be from either car
    assert reason(scan) == "wrong_car"
    assert not garage.session.is_connected
    assert garage.saved() == {}
    garage.session.scan()
    assert garage.saved() == {}


def test_plug_moved_between_two_readings(garage: Garage) -> None:
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    garage.session.scan()
    asked = len(adapter.received)
    adapter.replies |= gives_vin(VIN_B)
    assert reason(garage.session.scan()) == "wrong_car"
    assert adapter.received[asked:] == ["0902"]  # no codes are read at all
    assert garage.saved() == {"A": 1}


@pytest.mark.parametrize("after", ["", "0902", "03", "0A", "0101"])
def test_plug_moved_to_a_car_without_vin(garage: Garage, after: str) -> None:
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    if after:
        adapter.move(after, NO_VIN)
    else:
        adapter.replies |= NO_VIN
    scan = garage.session.scan()
    assert scan.codes is not None  # shown, but not saved
    assert reason(scan) == "not_checked"
    assert garage.saved() == {}


def test_plug_moved_from_a_car_without_vin(garage: Garage) -> None:
    adapter = garage.connect(NO_VIN, garage.unknown)
    assert isinstance(garage.session.scan().saved, SavedReading)
    adapter.replies |= gives_vin(VIN_A)
    assert reason(garage.session.scan()) == "wrong_car"
    assert garage.saved() == {"Unknown": 1}


def test_wrong_car_chosen_by_a_mistake_in_the_program(garage: Garage) -> None:
    """The database is the last one to check it."""
    garage.connect(gives_vin(VIN_A), garage.b)
    assert reason(garage.session.scan()) == "wrong_car"
    assert garage.saved() == {}


def test_a_new_connection_has_no_car(garage: Garage) -> None:
    garage.connect(NO_VIN, garage.unknown)
    garage.session.disconnect()
    garage.connect(NO_VIN, None)
    assert reason(garage.session.scan()) == "no_car"
    garage.session.use_car(garage.unknown.id)
    garage.connect(NO_VIN, None)  # without disconnecting first
    assert reason(garage.session.scan()) == "no_car"
    assert garage.saved() == {}


def test_not_confirmed(garage: Garage) -> None:
    garage.connect(NO_VIN, garage.b)
    saved = garage.session.scan().saved
    assert isinstance(saved, SavedReading) and not saved.is_confirmed


def test_different_vins_in_one_car(garage: Garage) -> None:
    adapter = garage.connect(gives_vin(VIN_A) | BOTH, garage.a)
    saved = garage.session.scan().saved
    assert isinstance(saved, SavedReading) and not saved.is_confirmed
    adapter.replies |= gives_vin(VIN_A)  # one of the units does not answer this time
    assert reason(garage.session.scan()) == "not_checked"
    assert garage.session.is_connected


@pytest.mark.parametrize("command", ["07", "0A", "0902"])
def test_unplugged_during_a_reading(garage: Garage, command: str) -> None:
    """What was read before that is from the right car, and is kept."""
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    adapter.move("03", {command: HANG_UP})
    scan = garage.session.scan()
    assert isinstance(scan.saved, SavedReading)
    assert scan.saved.codes["stored"] == {"7E8": Value(("P0133",))}
    assert scan.saved.is_complete == (command == "0902")
    if command != "0902":
        assert isinstance(scan.saved.codes["permanent"], Disconnected)
    assert garage.saved() == {"A": 1}


@pytest.mark.parametrize("reply", [HANG_UP, SILENCE])
def test_nothing_read_is_not_saved(
    garage: Garage, monkeypatch: pytest.MonkeyPatch, reply: str | None
) -> None:
    monkeypatch.setattr(elm327, "REQUEST_TIMEOUT", 0.2)
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    adapter.replies["03"] = reply
    assert reason(garage.session.scan()) == "nothing_read"
    assert garage.saved() == {}


@pytest.mark.parametrize("connect", ["demo", "replay"])
def test_demo_and_replay_are_never_saved(garage: Garage, connect: str) -> None:
    garage.connect(gives_vin(VIN_A), garage.a)
    garage.session.scan()
    garage.session.close()
    (log,) = (garage.folder / "logs").glob("*/*.jsonl")
    if connect == "demo":
        garage.session.connect_demo()
    else:
        garage.session.connect_replay(read_recording(log))
    garage.session.use_car(garage.a.id)
    scan = garage.session.scan()
    assert scan.codes and reason(scan) == "not_real"
    assert garage.saved() == {"A": 1}


@pytest.mark.parametrize("moved", [False, True])
def test_a_replay_shows_the_same(garage: Garage, moved: bool) -> None:
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    if moved:
        adapter.move("07", gives_vin(VIN_B))
    original = garage.session.scan()
    garage.session.close()
    (log,) = (garage.folder / "logs").glob("*/*.jsonl")
    garage.session.connect_replay(read_recording(log))
    assert garage.session.scan().codes == original.codes


def test_no_trace_in_an_anonymised_report(garage: Garage) -> None:
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    garage.session.scan()
    adapter.replies |= gives_vin(VIN_B)
    garage.session.scan()
    (log,) = (garage.folder / "logs").glob("*/*.jsonl")
    original = log.read_text(encoding="utf-8")
    assert scan_text(original, [VIN_A]) and scan_text(original, [VIN_B])
    assert garage.a.id not in original
    text = make_report(log, anonymous=True)
    for vin in (VIN_A, VIN_B):
        assert not [f for f in scan_text(text, [vin]) if "private list" in f.reason]
        assert vin[-6:] not in text and vin[-6:].encode().hex() not in text.lower()
    for event in ('"car check", "detail": "same"', '"detail": "different"', '"detail": "saved"',
                  '"not saved: wrong_car"'):  # fmt: skip
        assert event in text


FREEZE_FRAME: dict[str, str | None] = {
    "0101": f"{frame('4101820FEB42')}\r\r>",
    "020200": "7E8054202000133\r\r>",
    "020000": "7E8074200005800000000\r\r>",
    "020400": "7E8044204008C\r\r>",
    "020500": "7E8044205007E\r\r>",
}


@pytest.mark.parametrize("anonymous", [False, True])
def test_status_and_freeze_frame_in_a_report(garage: Garage, anonymous: bool) -> None:
    """They come out unchanged when the report is replayed, and the VIN does not come out at all."""
    garage.connect(gives_vin(VIN_A) | FREEZE_FRAME, garage.a)
    original = garage.session.scan().details
    garage.session.close()
    (log,) = (garage.folder / "logs").glob("*/*.jsonl")
    text = make_report(log, anonymous=anonymous)
    assert bool([f for f in scan_text(text, [VIN_A]) if "private list" in f.reason]) != anonymous
    assert "freeze frame: " in text and "P0133" in text
    report = garage.folder / "report.jsonl"
    report.write_text(text, encoding="utf-8")
    garage.session.connect_replay(read_recording(report))
    assert original and original.frames and garage.session.scan().details == original


def test_a_log_from_before_the_freeze_frame_was_read(garage: Garage) -> None:
    garage.connect(gives_vin(VIN_A), garage.a)
    garage.session.scan()
    garage.session.close()
    (log,) = (garage.folder / "logs").glob("*/*.jsonl")
    recording = read_recording(log)
    older = tuple(r for r in recording.records if r.get("text") not in ("0101\r", "020200\r"))
    garage.session.connect_replay(Recording(recording.header, older))
    details = garage.session.scan().details
    assert details and isinstance(details.status, NotRecorded)
    assert isinstance(details.frames_problem, NotRecorded)


def test_everything_asked_is_in_the_log(garage: Garage) -> None:
    adapter = garage.connect(gives_vin(VIN_A), garage.a)
    garage.session.scan()
    garage.session.close()
    assert sent(read_log(garage.folder / "logs")) == adapter.received
