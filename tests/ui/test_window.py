from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QElapsedTimer, QTimer
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from motordoktor import __version__
from motordoktor.services.settings import Settings
from motordoktor.ui.main_window import MainWindow, State
from tests.helpers import HANG_UP, SILENCE, FakeAdapter

DEMO_CODES = ["P0401", "P2463", "P0671", "P1351", "U0100", "U0FFF", "P0299", "P0401"]


@pytest.fixture
def server() -> Iterator[FakeAdapter]:
    adapter = FakeAdapter({"03": "7E8 10 08 43 03 01 43 01 96\r7E8 21 02 34 00 00 00 00 00\r\r>"})
    yield adapter
    adapter.close()


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path, server: FakeAdapter) -> Iterator[MainWindow]:
    Settings(emulator_port=server.port).save(tmp_path / "settings.json")
    main_window = MainWindow(tmp_path)
    qtbot.addWidget(main_window)
    main_window.show()
    yield main_window
    main_window.close()


def connect(qtbot: QtBot, window: MainWindow) -> None:
    window.connect_button.click()
    assert window.state is State.CONNECTING
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    window.question.refuse_button.click()  # this car gives no VIN


def codes(window: MainWindow) -> list[str]:
    table = window.codes_page.table
    items = [table.item(row, 0) for row in range(table.rowCount())]
    return [item.text() for item in items if item]


def read(qtbot: QtBot, window: MainWindow) -> str:
    window.codes_page.button.click()
    qtbot.waitUntil(lambda: "Leser" not in window.codes_page.status.text())
    return window.codes_page.status.text()


def test_connect_read_and_disconnect(qtbot: QtBot, window: MainWindow) -> None:
    assert not window.codes_page.button.isEnabled()
    connect(qtbot, window)
    assert "Tilkoblet" in window.status.text()
    assert "Lagret: 3 feilkoder." in read(qtbot, window)
    assert codes(window) == ["P0143", "P0196", "P0234"]
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    assert codes(window) == ["P0143", "P0196", "P0234"]  # what was read is kept
    assert not window.codes_page.button.isEnabled()


def test_demo_is_always_marked(qtbot: QtBot, window: MainWindow, server: FakeAdapter) -> None:
    window.demo_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "DEMO" in window.status.text()
    assert not window.demo_button.isVisible()
    assert "DEMO" in read(qtbot, window)
    assert codes(window) == DEMO_CODES
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    assert "DEMO" in window.codes_page.status.text()  # the codes are still shown
    assert server.received == []

    connect(qtbot, window)
    assert "DEMO" not in window.status.text()
    assert "DEMO" not in read(qtbot, window)


def test_version_is_shown(window: MainWindow) -> None:
    assert __version__ in window.settings_page.version.text()


@pytest.mark.parametrize(
    ("reply", "text"),
    [
        ("7E8024300\r\r>", "Lagret: Ingen feilkoder."),
        ("7E80443010133\r\r>", "Lagret: 1 feilkode."),
        ("NO DATA\r\r>", "Lagret: Bilen svarer, men ikke på dette"),
        ("CAN ERROR\r\r>", "gang på gang"),
        ("7E8037F0311\r\r>", "7E8: Støttes ikke"),
        ("7E8024300\rxx\r\r>", "ufullstendig"),
        (HANG_UP, "Forbindelsen til adapteren ble brutt"),
    ],
)
def test_result_texts(
    qtbot: QtBot, window: MainWindow, server: FakeAdapter, reply: str | None, text: str
) -> None:
    server.replies["03"] = reply
    connect(qtbot, window)
    status = read(qtbot, window)
    assert text in status
    assert ("Lagret: Ingen feilkoder" in status) == (reply == "7E8024300\r\r>")
    if reply is HANG_UP:
        qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)


def test_failed_connection_is_explained(
    qtbot: QtBot, window: MainWindow, server: FakeAdapter
) -> None:
    server.close()
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    assert "Kunne ikke koble til" in window.problem.text()
    assert window.problem.isVisible()


def test_window_does_not_freeze_and_can_cancel(
    qtbot: QtBot, window: MainWindow, server: FakeAdapter
) -> None:
    """A timer in the window must keep running while the car is silent."""
    server.replies["0100"] = SILENCE
    clock = QElapsedTimer()
    clock.start()
    longest = 0

    def tick() -> None:
        nonlocal longest
        longest = max(longest, clock.restart())

    timer = QTimer(interval=10)
    timer.timeout.connect(tick)
    window.connect_button.click()
    timer.start()
    qtbot.wait(1000)
    timer.stop()
    assert window.state is State.CONNECTING
    assert 0 < longest < 200
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED, timeout=2000)
    assert not window.problem.isVisible()


def test_closing_during_a_reading_is_quick(
    qtbot: QtBot, window: MainWindow, server: FakeAdapter
) -> None:
    server.replies["03"] = SILENCE
    connect(qtbot, window)
    window.codes_page.button.click()
    qtbot.wait(200)
    clock = QElapsedTimer()
    clock.start()
    window.close()
    assert clock.elapsed() < 2000


@pytest.mark.parametrize("theme", ["dark", "light"])
@pytest.mark.parametrize("language", ["nb", "en"])
def test_every_page_fits(qtbot: QtBot, window: MainWindow, theme: str, language: str) -> None:
    settings = window.settings_page
    settings.theme.setCurrentIndex(settings.theme.findData(theme))
    settings.language.setCurrentIndex(settings.language.findData(language))
    for row in range(window.navigation.count()):
        window.navigation.setCurrentRow(row)
        QApplication.processEvents()
        assert window.pages.currentIndex() == row
        page = window.pages.currentWidget()
        assert page and page.isVisible()
    assert window.minimumSizeHint().width() <= 1366
    assert window.minimumSizeHint().height() <= 700  # 768 minus the title bar and a panel


def test_settings_are_saved_and_used(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    settings = window.settings_page
    settings.language.setCurrentIndex(settings.language.findData("en"))
    settings.theme.setCurrentIndex(settings.theme.findData("light"))
    assert window.connect_button.text() == "Connect"
    stored = Settings.load(tmp_path / "settings.json")
    assert (stored.language, stored.theme) == ("en", "light")
