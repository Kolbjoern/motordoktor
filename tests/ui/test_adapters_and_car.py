"""Choosing an adapter, and the page about the car."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from motordoktor.adapter.elm327 import AdapterInfo
from motordoktor.connection.ports import UsbPort
from motordoktor.diagnostics.results import Disconnected, Failure, NotSupported, Value
from motordoktor.diagnostics.vehicle import SupportedValues, VehicleInfo, VinByUnit
from motordoktor.services.session import Session
from motordoktor.services.settings import Settings
from motordoktor.services.versions import Installation
from motordoktor.ui import main_window
from motordoktor.ui.main_window import MainWindow, State

PORT = UsbPort("/dev/ttyUSB0", "OBDLink EX", "0403:6015")
OTHER = UsbPort("/dev/ttyUSB1", "Other", "1a86:7523")
INFO = VehicleInfo(
    AdapterInfo("OBDLink EX r1", 115200, "12.4V", ("ATM0",)),
    "6",
    SupportedValues({"7E8": frozenset({1, 0x0C, 0x20, 0x7A})}),
    NotSupported(),
)


class System:
    def __init__(self) -> None:
        self.ports: list[UsbPort] = []
        self.missing: str | None = None
        self.result: VehicleInfo | Failure = INFO
        self.used: list[tuple[UsbPort, int]] = []


@pytest.fixture
def system(monkeypatch: pytest.MonkeyPatch) -> System:
    fake = System()
    monkeypatch.setattr(main_window, "find_usb_ports", lambda _: list(fake.ports))
    monkeypatch.setattr(main_window, "missing_port", lambda: fake.missing)
    monkeypatch.setattr(main_window, "LOOK_FOR_ADAPTERS", 20)

    def connect(_: Session, port: UsbPort, last_speed: int) -> VehicleInfo | Failure:
        fake.used.append((port, last_speed))
        return fake.result

    monkeypatch.setattr(Session, "connect_usb", connect)
    return fake


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path, system: System) -> Iterator[MainWindow]:
    """As on the garage computer, where there is no emulator."""
    made = MainWindow(tmp_path, Installation(tmp_path / "app", 2))
    qtbot.addWidget(made)
    made.show()
    yield made
    made.close()


def test_adapter_is_found_when_it_is_plugged_in(
    qtbot: QtBot, window: MainWindow, system: System, tmp_path: Path
) -> None:
    assert not window.connect_button.isEnabled()
    assert "Fant ingen" in window.adapters.currentText()
    assert not window.settings_page.host.isVisibleTo(window.settings_page)
    system.ports = [PORT]
    qtbot.waitUntil(window.connect_button.isEnabled)
    assert window.adapters.currentText() == "OBDLink EX (ttyUSB0)"
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "OBDLink EX" in window.status.text()
    assert not window.adapters.isVisible()
    settings = Settings.load(tmp_path / "settings.json")
    assert (settings.last_adapter, settings.last_speed) == (PORT.kind, 115200)

    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert system.used == [(PORT, 0), (PORT, 115200)]


def test_choice_is_kept_when_another_is_plugged_in(
    qtbot: QtBot, window: MainWindow, system: System
) -> None:
    system.ports = [OTHER]
    qtbot.waitUntil(lambda: window.adapters.currentData() == OTHER)
    system.ports = [PORT, OTHER]
    qtbot.waitUntil(lambda: window.adapters.count() == 2)
    assert window.adapters.currentData() == OTHER
    system.ports = []
    qtbot.waitUntil(lambda: not window.connect_button.isEnabled())


def test_adapter_without_a_port_is_explained(
    qtbot: QtBot, window: MainWindow, system: System
) -> None:
    system.missing = "brltty"
    qtbot.waitUntil(window.problem.isVisible)
    assert "brltty" in window.problem.text()
    system.missing = None
    qtbot.waitUntil(lambda: not window.problem.isVisible())


@pytest.mark.parametrize(
    ("reason", "text"),
    [("access", "ikke tilgang"), ("busy", "annet program"), ("", "virket ikke som ventet")],
)
def test_failed_adapter_is_explained(
    qtbot: QtBot, window: MainWindow, system: System, reason: str, text: str
) -> None:
    system.ports = [PORT]
    system.result = Disconnected("x", reason)
    qtbot.waitUntil(window.connect_button.isEnabled)
    window.connect_button.click()
    qtbot.waitUntil(lambda: bool(system.used) and window.state is State.DISCONNECTED)
    assert text in window.problem.text()


def test_car_page(qtbot: QtBot, window: MainWindow, system: System) -> None:
    window.navigation.setCurrentRow(0)
    page = window.car_page
    assert page.isVisible() and page.status.isVisible()
    system.ports = [PORT]
    qtbot.waitUntil(window.connect_button.isEnabled)
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    texts = {row: label.text() for row, label in page.values.items()}
    assert "115200" in texts["adapter"] and "ATM0" in texts["adapter"]
    assert "CAN" in texts["protocol"]
    assert texts["filter"].split("\n") == [
        "01 7A: støttes",
        "01 7B: støttes ikke",
        "01 7C: støttes ikke",
    ]
    assert texts["supported"] == "7E8 (3): 01 0C 7A"
    assert not page.status.isVisible()
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    assert not page.values["vin"].isVisible()  # never mistaken for the next car


def test_different_vins_and_unknown_values(qtbot: QtBot, window: MainWindow) -> None:
    vin: VinByUnit = {"7E8": Value("A"), "7E9": Value("B")}
    supported = SupportedValues({"7E8": frozenset({1})}, is_complete=False)
    window.car_page.show_car(VehicleInfo(INFO.adapter, "6", supported, vin), "codes.demo")
    assert "A (7E8)" in window.car_page.values["vin"].text()
    assert "B (7E9)" in window.car_page.values["vin"].text()
    assert "01 7A: ukjent" in window.car_page.values["filter"].text()
    assert "ufullstendig" in window.car_page.values["supported"].text()
    assert "DEMO" in window.car_page.status.text()
