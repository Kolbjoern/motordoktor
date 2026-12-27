"""The full route from connection to result, with ELM327-emulator."""

import socket
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from motordoktor.diagnostics.results import Disconnected, Value
from motordoktor.services.session import Session
from tests.helpers import read_log, sent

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
    assert session.connect("127.0.0.1", port) is None
    assert session.read_stored_codes() == {"7E8": Value(expected)}
    assert session.read_stored_codes() == {"7E8": Value(expected)}
    session.close()
    assert sent(read_log(tmp_path)) == [
        "ATZ", "ATE0", "ATL0", "ATS0", "ATM0", "ATH1", "ATSP0", "0100", "ATDPN", "03", "03",
    ]  # fmt: skip


def test_emulator_stops_during_a_reading(emulator: Start, tmp_path: Path) -> None:
    port, process = emulator("--delay", "8", "0133")
    session = Session(tmp_path)
    assert session.connect("127.0.0.1", port) is None
    timer = threading.Timer(0.5, process.kill)
    timer.start()
    assert isinstance(session.read_stored_codes(), Disconnected)
    timer.join()
    assert not session.is_connected
    assert sent(read_log(tmp_path))[-1] == "03"
