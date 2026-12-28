"""Recognising cars, saving to the right one, and the pages with cars and history."""

import json
import re
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from motordoktor.i18n.translator import load_texts
from motordoktor.services import session as session_module
from motordoktor.services.settings import Settings
from motordoktor.services.versions import Installation
from motordoktor.storage.backup import list_backups
from motordoktor.storage.database import FILE_NAME, Database, StorageError
from motordoktor.storage.history import Car, History
from motordoktor.ui.main_window import MainWindow, State
from tests.cars import VIN_A, VIN_B, VIN_C, gives_vin
from tests.helpers import SILENCE, FakeAdapter

NO_VIN: dict[str, str | None] = {"0900": "7E80649000000000000\r\r>", "0902": "NO DATA\r\r>"}
type Open = Callable[[], MainWindow]


@pytest.fixture
def adapter() -> Iterator[FakeAdapter]:
    made = FakeAdapter({"03": "7E80443010133\r\r>"} | gives_vin(VIN_A))
    yield made
    made.close()


@pytest.fixture
def cars(tmp_path: Path) -> dict[str, Car]:
    """Saved before the window opens."""
    history = History(Database(tmp_path / FILE_NAME))
    made = {
        name: history.add_car(Car(name=name, vin=vin))
        for name, vin in (("RAV4", VIN_A), ("Caddy 2014", VIN_B), ("Without", None))
    }
    history.database.close()
    return made


@pytest.fixture
def open_window(qtbot: QtBot, tmp_path: Path, adapter: FakeAdapter) -> Iterator[Open]:
    Settings(emulator_port=adapter.port).save(tmp_path / "settings.json")
    opened: list[MainWindow] = []

    def create() -> MainWindow:
        window = MainWindow(tmp_path)
        qtbot.addWidget(window)
        window.show()
        opened.append(window)
        return window

    yield create
    for window in opened:
        window.close()


def connect(qtbot: QtBot, window: MainWindow) -> None:
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)


def disconnect(qtbot: QtBot, window: MainWindow) -> None:
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)


def read(qtbot: QtBot, window: MainWindow) -> str:
    window.codes_page.button.click()
    qtbot.waitUntil(lambda: "Leser feilkoder" not in window.codes_page.status.text())
    return window.codes_page.status.text()


def saved(window: MainWindow) -> dict[str, int]:
    assert window._history
    counts = {car.name: len(window._history.readings(car.id)) for car in window._history.cars()}
    return {name: count for name, count in counts.items() if count}


def test_known_car_and_its_history_appear(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car]
) -> None:
    window = open_window()
    connect(qtbot, window)
    assert "RAV4" in window.status.text()
    assert not window.question.isVisible()
    window.codes_page.mileage.setText("123 456")
    assert "historikken til RAV4." in read(qtbot, window)
    window.cars_page.select(cars["RAV4"].id)
    window.show_page("history")
    page = window.history_page
    assert page.car.currentText() == "●  RAV4"
    row = [item.text() for column in range(4) if (item := page.table.item(0, column))]
    assert row[1:] == ["123 456 km", "P0133", ""]
    assert "Lagret: 1 feilkode." in page.details.text() and page.codes.rowCount() == 1
    disconnect(qtbot, window)
    window.close()

    window = open_window()
    connect(qtbot, window)
    window.cars_page.select(cars["RAV4"].id)
    assert window.history_page.table.rowCount() == 1
    assert window.codes_page.mileage.text() == ""


def test_new_car_gets_a_profile(qtbot: QtBot, open_window: Open, adapter: FakeAdapter) -> None:
    window = open_window()
    connect(qtbot, window)
    page = window.cars_page
    assert window.pages.currentWidget() is window.codes_page
    page.list.setCurrentRow(0)
    assert page.current and (page.current.vin, page.current.make) == (VIN_A, "Toyota")
    page.fields["name"].setText("RAV4 2014")
    page.fields["name"].textEdited.emit("")
    page.save_button.click()
    assert "RAV4 2014" in window.status.text()
    assert "historikken til RAV4 2014." in read(qtbot, window)
    disconnect(qtbot, window)
    page.list.setCurrentRow(-1)
    for vin, name in ((VIN_B, "Volkswagen"), (VIN_C, "Volkswagen 2")):
        adapter.replies |= gives_vin(vin)
        page.list.setCurrentRow(-1)
        connect(qtbot, window)
        assert f"●  {name}" in listed(window)
        read(qtbot, window)
        disconnect(qtbot, window)
    assert saved(window) == {"RAV4 2014": 1, "Volkswagen": 1, "Volkswagen 2": 1}


@pytest.mark.parametrize("selected", ["Caddy 2014", ""])
def test_known_car_is_only_marked(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], selected: str
) -> None:
    """No question and no switch. It is saved to the connected car, whatever is selected."""
    window = open_window()
    if selected:
        window.cars_page.select(cars[selected].id)
    window.show_page("cars")
    connect(qtbot, window)
    assert not window.question.isVisible()
    assert window.pages.currentWidget() is window.cars_page
    current = window.cars_page.current
    assert (current.name if current else "") == selected
    assert window.history_page.car.currentText() == selected
    assert "●  RAV4" in listed(window)
    assert "historikken til RAV4." in read(qtbot, window)
    assert saved(window) == {"RAV4": 1}


def test_looking_at_another_car_does_not_change_where_it_is_saved(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car]
) -> None:
    window = open_window()
    connect(qtbot, window)
    window.cars_page.list.setCurrentRow(0)
    assert window.cars_page.current and window.cars_page.current.name == "Caddy 2014"
    assert "RAV4" in window.status.text()
    assert "historikken til RAV4." in read(qtbot, window)
    assert saved(window) == {"RAV4": 1}


@pytest.mark.parametrize("answer", ["Without", "Ny bil"])
def test_new_vin_when_a_car_has_none(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter, answer: str
) -> None:
    adapter.replies |= gives_vin(VIN_C)
    window = open_window()
    connect(qtbot, window)
    question = window.question
    assert question.isVisible() and question.choice.currentIndex() == -1
    assert not question.use_button.isEnabled()  # nothing is chosen beforehand
    choices = [question.choice.itemText(i) for i in range(question.choice.count())]
    assert choices == ["Without", "Ny bil"]
    question.choice.setCurrentText(answer)
    question.choice.setCurrentIndex(choices.index(answer))
    question.use_button.click()
    read(qtbot, window)
    assert saved(window) == {"Without" if answer == "Without" else "Volkswagen": 1}
    assert VIN_C in [car.vin for car in window._read_cars()]


def test_car_without_vin(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter
) -> None:
    adapter.replies |= NO_VIN
    window = open_window()
    connect(qtbot, window)
    question = window.question
    assert question.choice.count() == 4  # all three, and a new one
    question.choice.setCurrentIndex(question.choice.findText("Without"))
    question.use_button.click()
    assert "ikke bekreftet" in read(qtbot, window)
    assert saved(window) == {"Without": 1}
    window.cars_page.select(cars["Without"].id)
    item = window.history_page.table.item(0, 3)
    assert item and item.text() == "⚠"
    assert "ikke bekreftet" in window.history_page.details.text()


def test_reading_without_saving(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter
) -> None:
    adapter.replies |= NO_VIN
    window = open_window()
    connect(qtbot, window)
    window.question.refuse_button.click()
    assert not window.codes_page.mileage.isVisible()
    text = read(qtbot, window)
    assert "Lagret: 1 feilkode" in text and "Ikke lagret" in text
    assert saved(window) == {}


def test_plug_moved_to_another_car(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter
) -> None:
    window = open_window()
    connect(qtbot, window)
    read(qtbot, window)
    adapter.replies |= gives_vin(VIN_B)
    read(qtbot, window)
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    assert "annet understellsnummer" in window.problem.text()
    assert window.codes_page.table.rowCount() == 0
    assert saved(window) == {"RAV4": 1}


def test_disconnecting_during_a_reading(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter
) -> None:
    adapter.replies["07"] = SILENCE
    window = open_window()
    connect(qtbot, window)
    window.codes_page.button.click()
    qtbot.waitUntil(lambda: "07" in adapter.received)
    disconnect(qtbot, window)
    text = window.codes_page.status.text()
    assert "historikken til RAV4. Lesingen er ufullstendig." in text
    assert saved(window) == {"RAV4": 1}


def test_mileage_is_never_kept_for_the_next_car(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter
) -> None:
    window = open_window()
    connect(qtbot, window)
    window.codes_page.mileage.setText("1000")
    disconnect(qtbot, window)
    adapter.replies |= gives_vin(VIN_B)
    window.cars_page.list.setCurrentRow(-1)
    connect(qtbot, window)
    assert "Caddy 2014" in window.status.text()
    assert window.codes_page.mileage.text() == ""


def test_demo_has_no_car(qtbot: QtBot, open_window: Open, cars: dict[str, Car]) -> None:
    window = open_window()
    window.cars_page.select(cars["RAV4"].id)
    window.demo_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "DEMO" in window.status.text() and not window.question.isVisible()
    assert "Lagres ikke" in read(qtbot, window)
    assert saved(window) == {}


# The page with cars


def write(window: MainWindow, name: str, text: str) -> None:
    field = window.cars_page.fields[name]
    field.setText(text)
    field.textEdited.emit(text)


def test_add_and_change_a_car_without_connecting(open_window: Open) -> None:
    window = open_window()
    window.show_page("cars")
    page = window.cars_page
    assert "Ingen biler" in page.status.text()
    page.new_button.click()
    page.save_button.click()
    assert page.status.text() == load_texts("nb")["history.failed.name_missing"]
    write(window, "name", "RAV4")
    write(window, "year", "2014")
    write(window, "vin", VIN_A[:-1])
    page.notes.setPlainText("Made up")
    page.save_button.click()
    assert "17" in page.status.text() and page.list.count() == 0  # warned
    page.save_button.click()
    assert page.status.text() == "Lagret." and page.list.count() == 1
    assert page.current and page.current.year == 2014 and page.current.notes == "Made up"

    write(window, "engine", "1AD-FTV")
    assert not page.list.isEnabled()  # so that what is written is not lost
    page.undo_button.click()
    assert page.fields["engine"].text() == "" and page.list.isEnabled()

    write(window, "engine", "1AD-FTV")
    window.close()  # saved then too
    assert open_window().cars_page._read_cars()[0].engine == "1AD-FTV"


def test_connecting_while_writing_about_another_car(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car]
) -> None:
    window = open_window()
    window.cars_page.new_button.click()
    write(window, "name", "Something new")
    connect(qtbot, window)
    assert "RAV4" in window.status.text()
    assert window.cars_page.fields["name"].text() == "Something new"
    read(qtbot, window)
    window.cars_page.save_button.click()
    assert saved(window) == {"RAV4": 1}
    assert "RAV4" in window.status.text()


def listed(window: MainWindow) -> list[str]:
    page = window.cars_page.list
    return [page.item(row).text() for row in range(page.count())]


@pytest.mark.parametrize("is_writing", [False, True])
def test_connecting_does_not_change_what_is_shown(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], adapter: FakeAdapter, is_writing: bool
) -> None:
    """The owner does not want to be interrupted. The connected car is only marked."""
    window = open_window()
    page, history = window.cars_page, window.history_page
    page.select(cars["RAV4"].id)
    connect(qtbot, window)
    read(qtbot, window)
    read(qtbot, window)
    disconnect(qtbot, window)
    history.table.selectRow(1)
    window.show_page("settings")
    if is_writing:
        write(window, "name", "Renamed")
    adapter.replies |= gives_vin(VIN_C)
    connect(qtbot, window)
    window.question.choice.setCurrentIndex(window.question.choice.count() - 1)
    window.question.use_button.click()

    assert "Volkswagen" in window.status.text()
    assert listed(window) == ["Caddy 2014", "RAV4", "●  Volkswagen", "Without"]
    assert window.pages.currentWidget() is window.settings_page
    assert page.current and page.current.name == "RAV4"
    assert page.fields["name"].text() == ("Renamed" if is_writing else "RAV4")
    assert history.car.currentText() == "RAV4" and history.table.currentRow() == 1
    assert "historikken til Volkswagen." in read(qtbot, window)
    assert history.table.currentRow() == 1
    assert saved(window) == {"RAV4": 2, "Volkswagen": 1}
    if is_writing:
        page.save_button.click()
        assert page.current.name == "Renamed" and "●  Volkswagen" in listed(window)
    disconnect(qtbot, window)
    assert not [name for name in listed(window) if "●" in name]
    assert window.pages.currentWidget() is window.settings_page


def test_vin_from_the_car_cannot_be_changed(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car]
) -> None:
    window = open_window()
    connect(qtbot, window)
    read(qtbot, window)
    window.cars_page.select(cars["RAV4"].id)
    assert window.cars_page.fields["vin"].isReadOnly()
    window.cars_page.select(cars["Caddy 2014"].id)
    assert not window.cars_page.fields["vin"].isReadOnly()


def test_what_the_user_writes_is_never_logged(
    qtbot: QtBot, open_window: Open, tmp_path: Path
) -> None:
    window = open_window()
    connect(qtbot, window)
    private = {"name": "Grandma", "registration": "ZZ" + "00123", "engine": "Secret"}
    for name, text in private.items():
        write(window, name, text)
    window.cars_page.notes.setPlainText("Private")
    window.cars_page.save_button.click()
    window.codes_page.mileage.setText("987654")
    read(qtbot, window)
    disconnect(qtbot, window)
    (log,) = (tmp_path / "logs").glob("*/*.jsonl")
    text = log.read_text(encoding="utf-8")
    assert '"saved"' in text
    for value in (*private.values(), "Private", "987654"):
        assert value not in text


# When something is wrong


def test_wrong_clock(qtbot: QtBot, open_window: Open, cars: dict[str, Car], tmp_path: Path) -> None:
    history = History(
        Database(tmp_path / FILE_NAME), lambda: datetime.now().astimezone() + timedelta(days=9)
    )
    history.add_car(Car(name="Later"))
    history.database.close()
    window = open_window()
    assert window.notice.isVisible() and "Klokken" in window.notice.text()
    connect(qtbot, window)
    assert "Klokken" in read(qtbot, window)
    assert not window.notice.isVisible()  # compared with what was saved last


@pytest.mark.parametrize("problem", ["damaged", "too_new"])
def test_history_that_cannot_be_opened(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], tmp_path: Path, problem: str
) -> None:
    path = tmp_path / FILE_NAME
    if problem == "damaged":
        path.write_bytes(b"x" * 9000)
    else:
        database = Database(path)
        with database.transaction():
            database.set_meta("oldest_program", "9.8.7")
        database.close()
    before = path.read_bytes()
    window = open_window()
    assert window.notice.isVisible()
    assert ("9.8.7" in window.notice.text()) == (problem == "too_new")
    connect(qtbot, window)
    text = read(qtbot, window)
    assert "Lagret: 1 feilkode" in text and "historikken ikke kunne åpnes" in text
    for page in ("cars", "history"):
        window.show_page(page)
    assert not window.cars_page.new_button.isEnabled()
    window.close()
    assert path.read_bytes() == before


def test_every_problem_has_a_text() -> None:
    texts = load_texts("nb")
    source = Path(session_module.__file__).read_text(encoding="utf-8")
    reasons = set(re.findall(r'_not_saved\(codes, details, "(\w+)"', source))
    assert len(reasons) >= 5
    keys = {"failed", "damaged", "too_new", "wrong_car"}
    for reason in reasons | keys:
        assert f"history.not_saved.{reason}" in texts
    more = {"name_missing", "name_taken", "vin_taken", "vin_locked"}
    for key in keys | more:
        assert f"history.failed.{key}" in texts


def test_history_becomes_unusable_while_open(
    qtbot: QtBot, open_window: Open, cars: dict[str, Car], monkeypatch: pytest.MonkeyPatch
) -> None:
    window = open_window()
    connect(qtbot, window)

    def full(*_: object) -> None:
        raise StorageError("failed", "disk is full")

    monkeypatch.setattr(History, "save", full)
    text = read(qtbot, window)
    assert "Lagret: 1 feilkode" in text and "Kunne ikke lagre" in text
    monkeypatch.undo()
    assert "historikken til RAV4." in read(qtbot, window)


# Roll back


@pytest.mark.parametrize(("older", "knows"), [("0.5.0", False), ("0.6.0", True), ("0.7.0", True)])
def test_going_back_says_what_happens_to_the_history(
    qtbot: QtBot, tmp_path: Path, cars: dict[str, Car], older: str, knows: bool
) -> None:
    app = tmp_path / "app"
    folder = app / "versions" / older
    folder.mkdir(parents=True)
    (folder / "package.json").write_text(json.dumps({"version": older, "launcher": 2}))
    (app / "state.json").write_text(json.dumps({"current": "0.7.1", "previous": older}))
    window = MainWindow(tmp_path, Installation(app, 2, running="0.7.1"))
    qtbot.addWidget(window)
    window.show()
    window.update_page.back_button.click()
    text = window.update_page.status.text()
    assert older in text and ("historikk" in text) == (not knows)
    assert ("beskrivelser" in text) == (older == "0.6.0")
    window._back_up("0.7.2")  # what the updater calls
    assert len(list_backups(tmp_path / "backups")) == 1
    window.close()
