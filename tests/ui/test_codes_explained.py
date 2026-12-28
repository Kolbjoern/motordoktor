"""Explanations, own descriptions, and that the user's choices are left alone."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from motordoktor.i18n.translator import load_texts
from motordoktor.services.settings import Settings
from motordoktor.storage.database import FILE_NAME, Database, StorageError
from motordoktor.storage.history import Car, History
from motordoktor.ui.main_window import MainWindow, State
from motordoktor.ui.reading_view import ReadingView
from tests.cars import VIN_A, VIN_B, gives_vin
from tests.helpers import FakeAdapter

MAKERS_OWN = load_texts("nb")["codes.makers_own"]


@pytest.fixture
def adapter(tmp_path: Path) -> Iterator[FakeAdapter]:
    made = FakeAdapter({"03": "7E80643020401 1351\r\r>".replace(" ", "")} | gives_vin(VIN_A))
    Settings(emulator_port=made.port).save(tmp_path / "settings.json")
    history = History(Database(tmp_path / FILE_NAME))
    history.add_car(Car(name="A", vin=VIN_A))
    history.add_car(Car(name="B", vin=VIN_B))
    history.database.close()
    yield made
    made.close()


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path, adapter: FakeAdapter) -> Iterator[MainWindow]:
    made = MainWindow(tmp_path)
    qtbot.addWidget(made)
    made.show()
    yield made
    made.close()


def connect(qtbot: QtBot, window: MainWindow) -> None:
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)


def disconnect(qtbot: QtBot, window: MainWindow) -> None:
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)


def read(qtbot: QtBot, window: MainWindow) -> str:
    window.codes_page.button.click()
    qtbot.waitUntil(lambda: "Leser" not in window.codes_page.status.text())
    return window.codes_page.status.text()


def meanings(view: ReadingView) -> dict[str, str]:
    items = [(view.table.item(n, 0), view.table.item(n, 1)) for n in range(view.table.rowCount())]
    return {code.text(): meaning.text() for code, meaning in items if code and meaning}


def write(view: ReadingView, text: str) -> None:
    view.own_text.setText(text)
    view.own_text.textEdited.emit(text)


def own(tmp_path: Path) -> dict[str, dict[str, str]]:
    history = History(Database(tmp_path / FILE_NAME))
    found = {car.name: history.own_descriptions(car.id) for car in history.cars()}
    history.database.close()
    return found


def test_codes_are_explained(qtbot: QtBot, window: MainWindow) -> None:
    connect(qtbot, window)
    read(qtbot, window)
    view = window.codes_page.view
    assert meanings(view)["P1351"] == MAKERS_OWN
    assert "EGR" in meanings(view)["P0401"]
    view.table.selectRow(0)
    assert "Mulige årsaker (ikke en fasit)" in view.explanation.text()
    view.table.selectRow(1)
    assert MAKERS_OWN in view.explanation.text() and "årsaker" not in view.explanation.text()


def test_nothing_is_moved_by_a_new_reading(qtbot: QtBot, window: MainWindow) -> None:
    connect(qtbot, window)
    read(qtbot, window)
    view = window.codes_page.view
    view.table.selectRow(1)
    write(view, "Not finished")
    read(qtbot, window)
    assert view.table.currentRow() == 1 and view.own_text.text() == "Not finished"
    view.tabs.setCurrentIndex(2)
    read(qtbot, window)
    assert view.tabs.currentIndex() == 2
    disconnect(qtbot, window)
    assert view.tabs.currentIndex() == 2 and view.table.currentRow() == 1
    assert view.own_text.text() == "Not finished"


def test_own_description_is_only_for_that_car(
    qtbot: QtBot, window: MainWindow, adapter: FakeAdapter, tmp_path: Path
) -> None:
    connect(qtbot, window)
    read(qtbot, window)
    view = window.codes_page.view
    view.table.selectRow(1)
    write(view, "Glow plug relay")
    view.own_button.click()
    assert meanings(view)["P1351"] == f"{MAKERS_OWN}\nEgen beskrivelse: Glow plug relay"
    history = window.history_page
    history.car.setCurrentIndex(history.car.findText("●  A"))
    history.table.selectRow(0)
    assert "Glow plug relay" in meanings(history.view)["P1351"]
    disconnect(qtbot, window)

    adapter.replies |= gives_vin(VIN_B)
    connect(qtbot, window)
    read(qtbot, window)
    assert meanings(view)["P1351"] == MAKERS_OWN
    view.table.selectRow(1)
    assert view.own_text.text() == "" and "Glow" not in view.explanation.text()
    assert own(tmp_path) == {"A": {"P1351": "Glow plug relay"}, "B": {}}


def test_removed_and_saved_when_closing(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    connect(qtbot, window)
    read(qtbot, window)
    view = window.codes_page.view
    view.table.selectRow(1)
    write(view, "Mine")
    view.own_button.click()
    write(view, "")
    view.own_button.click()
    assert meanings(view)["P1351"] == MAKERS_OWN and own(tmp_path)["A"] == {}
    write(view, "Written, not saved")
    view.table.selectRow(0)
    write(view, "Another")
    window.close()
    assert own(tmp_path)["A"] == {"P1351": "Written, not saved", "P0401": "Another"}


def test_not_saved_is_said_and_nothing_is_lost(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect(qtbot, window)
    read(qtbot, window)
    view = window.codes_page.view
    view.table.selectRow(1)
    write(view, "Mine")

    def full(*_: object) -> None:
        raise StorageError("failed", "disk is full")

    monkeypatch.setattr(History, "describe", full)
    view.own_button.click()
    assert "Kunne ikke lagre" in view.own_status.text() and view.own_text.text() == "Mine"
    assert view.own_button.isEnabled()
    monkeypatch.undo()


def test_no_own_description_when_the_car_is_not_certain(
    qtbot: QtBot, window: MainWindow, adapter: FakeAdapter
) -> None:
    connect(qtbot, window)
    adapter.replies["0902"] = "NO DATA\r\r>"  # as if the plug was moved
    assert "Ikke lagret" in read(qtbot, window)
    view = window.codes_page.view
    view.table.selectRow(1)
    assert not view.own_text.isVisible()


def test_demo_shows_everything(qtbot: QtBot, window: MainWindow) -> None:
    window.demo_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "varsellampe er tent (7E8)" in read(qtbot, window)
    view = window.codes_page.view
    found = meanings(view)
    assert found["P1351"] == MAKERS_OWN and found["U0FFF"] == load_texts("nb")["codes.unknown"]
    view.table.selectRow(0)
    assert not view.own_text.isVisible()  # not a car that has a profile
    assert "Partikkelfilter: ikke fullført" in view.tests.text()
    assert "P2463" in view.frame_status.text() and view.frame.rowCount() == 14


def test_older_readings_in_the_history(qtbot: QtBot, tmp_path: Path) -> None:
    """From 0.6.0, which did not ask for this. It must not look like the car had nothing."""
    old = sqlite3.connect(tmp_path / FILE_NAME)
    fixture = Path(__file__).parents[1] / "fixtures" / "database-0.6.0.sql"
    old.executescript(fixture.read_text(encoding="utf-8"))
    old.close()
    window = MainWindow(tmp_path)
    qtbot.addWidget(window)
    window.show()
    page = window.history_page
    page.car.setCurrentIndex(page.car.findText("Test"))
    page.table.selectRow(0)
    assert page.view.tests.text() == "Dette ble ikke lest den gangen."
    assert page.view.frame_status.text() == "Dette ble ikke lest den gangen."
    assert "varsellampe" not in page.details.text()
    window.close()
