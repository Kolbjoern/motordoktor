"""The full route from connection to result, with ELM327-emulator."""

import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from motordoktor.diagnostics.results import Disconnected, Value
from motordoktor.diagnostics.vehicle import VehicleInfo, different_vins
from motordoktor.services.identify import make_from_vin
from motordoktor.services.reports import list_logs, make_report
from motordoktor.services.session import Session
from tests.helpers import CONNECTING, read_log, read_stored, sent

type Start = Callable[..., tuple[int, subprocess.Popen[str]]]


@pytest.fixture
def emulator() -> Iterator[Start]:
    processes: list[subprocess.Popen[str]] = []

    def start(*arguments: str) -> tuple[int, subprocess.Popen[str]]:
        with socket.create_server(("127.0.0.1", 0)) as server:
            port: int = server.getsockname()[1]
        script = Path(__file__).with_name("run_emulator.py")
        process = subprocess.Popen(
            [sys.executable, str(script), "--port", str(port), *arguments],
            stdout=subprocess.PIPE,
            text=True,
        )
        processes.append(process)
        assert process.stdout
        assert "Emulator on" in process.stdout.readline()
        return port, process

    yield start
    for process in processes:
        process.kill()
        process.wait()
        assert process.stdout
        process.stdout.close()


@pytest.mark.parametrize(
    ("sent_codes", "expected"),
    [
        ([], ()),
        (["0133"], ("P0133",)),
        (["0143", "0196", "0234"], ("P0143", "P0196", "P0234")),
        (["2002", "C100", "4035", "9234", "1131"], ("P2002", "U0100", "C0035", "B1234", "P1131")),
    ],
    ids=["none", "one", "three", "five"],
)
def test_codes_match(
    emulator: Start, tmp_path: Path, sent_codes: list[str], expected: tuple[str, ...]
) -> None:
    port, _ = emulator(*sent_codes)
    session = Session(tmp_path)
    assert isinstance(session.connect("127.0.0.1", port), VehicleInfo)
    assert read_stored(session) == {"7E8": Value(expected)}
    assert read_stored(session) == {"7E8": Value(expected)}
    session.close()
    asked = sent(read_log(tmp_path))
    assert asked[: len(CONNECTING)] == CONNECTING
    assert asked[-6:] == ["03", "07", "0A"] * 2


def test_the_car_describes_itself(emulator: Start, tmp_path: Path) -> None:
    port, _ = emulator()
    session = Session(tmp_path)
    info = session.connect("127.0.0.1", port)
    session.close()
    assert isinstance(info, VehicleInfo)
    assert info.protocol == "6"
    assert info.adapter.voltage.endswith("V")
    assert info.supported.has(0x0C) and info.supported.has(0x5B)  # also from later blocks
    assert info.supported.has(0x7A) is False
    assert isinstance(info.vin, dict) and isinstance(info.vin["7E8"], Value)
    (log,) = list_logs(tmp_path)
    assert info.vin["7E8"].value not in make_report(log.path, anonymous=True)


@pytest.mark.parametrize(("car", "expected"), [("caddy-2014", True), ("no-vin", False)])
def test_choice_of_car(emulator: Start, tmp_path: Path, car: str, expected: bool) -> None:
    port, _ = emulator("--car", car, "0133")
    session = Session(tmp_path)
    info = session.connect("127.0.0.1", port)
    assert isinstance(info, VehicleInfo)
    assert [make_from_vin(vin) for vin in different_vins(info.vin)] == ["Volkswagen"] * expected
    codes = session.scan().codes  # nothing is shown if the car seems to have been changed
    assert codes and codes["stored"] == {"7E8": Value(("P0133",))}
    session.close()


def test_emulator_stops_during_a_reading(emulator: Start, tmp_path: Path) -> None:
    port, process = emulator("--delay", "8", "0133")
    session = Session(tmp_path)
    assert isinstance(session.connect("127.0.0.1", port), VehicleInfo)
    timer = threading.Timer(0.5, process.kill)
    timer.start()
    assert isinstance(read_stored(session), Disconnected)
    timer.join()
    assert not session.is_connected
    assert sent(read_log(tmp_path))[-1] == "03"
