"""Finding the speed, testing the adapter, and what the car says about itself.

The USB adapter is simulated with a pseudo-terminal. It cannot show how a real adapter, its driver
or unplugging behaves. That is tested by hand.
"""

import contextlib
import errno
import json
import os
import pty
import termios
import threading
import tty
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import serial

from motordoktor.adapter import elm327
from motordoktor.adapter.elm327 import parse_reply
from motordoktor.connection.ports import UsbPort
from motordoktor.connection.recording import read_recording
from motordoktor.diagnostics.results import (
    CanError,
    Disconnected,
    Garbled,
    NoAnswer,
    NotRecorded,
    NotSupported,
    Value,
)
from motordoktor.diagnostics.vehicle import VehicleInfo, decode_vin
from motordoktor.services.reports import make_report
from motordoktor.services.session import Session
from tests.helpers import SETUP_REPLIES, FakeAdapter, read_log, read_stored, sent
from tools.check_private_data import scan_text

VIN = "ZZZ" + "ABCDE" + "9" + "X" + "0" * 4 + "123"
V = VIN.encode().hex().upper()
CAN_VIN = f"7E81014490201{V[:6]}\r7E821{V[6:20]}\r7E822{V[20:]}\r\r>"
WITH_VIN = {"0900": "7E80649004000000000\r\r>", "0902": CAN_VIN}


class FakeUsbAdapter:
    """Answers only when the program uses the right speed. Otherwise it sends noise."""

    def __init__(self, speed: int, noise: bytes = b"") -> None:
        self.replies: dict[str, str | None] = dict(SETUP_REPLIES)
        self._speed = getattr(termios, f"B{speed}")
        self._noise = noise
        self._own, other = pty.openpty()
        tty.setraw(other)
        self._other = other
        self.port = UsbPort(os.ttyname(other), "Fake", "0403:6015")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        waiting = b""
        with contextlib.suppress(OSError):
            while True:
                data = os.read(self._own, 1024)
                if termios.tcgetattr(self._other)[4] != self._speed:
                    waiting += b"\xf0"  # it hears something, but not the end of the line
                    os.write(self._own, self._noise)
                    continue
                waiting += data
                while b"\r" in waiting:
                    line, _, waiting = waiting.partition(b"\r")
                    reply = self.replies.get(line.decode("latin-1"), "?\r\r>")
                    if line.startswith(b"AT") and line.decode() not in self.replies:
                        reply = "OK\r\r>"
                    if reply is None:  # unplugged
                        self.unplug()
                        return
                    os.write(self._own, reply.encode("latin-1"))

    def unplug(self) -> None:
        for descriptor in (self._own, self._other):
            with contextlib.suppress(OSError):
                os.close(descriptor)


@pytest.fixture
def usb() -> Iterator[Callable[..., FakeUsbAdapter]]:
    made: list[FakeUsbAdapter] = []

    def make(speed: int, noise: bytes = b"") -> FakeUsbAdapter:
        made.append(FakeUsbAdapter(speed, noise))
        return made[-1]

    yield make
    for adapter in made:
        adapter.unplug()


@pytest.mark.parametrize("noise", [b"", b"\xf8\x80\x00>"])
@pytest.mark.parametrize("speed", [115200, 38400, 9600])
def test_speed_is_found(
    usb: Callable[..., FakeUsbAdapter],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    speed: int,
    noise: bytes,
) -> None:
    monkeypatch.setattr(elm327, "SPEED_TIMEOUT", 0.2)
    adapter = usb(speed, noise)
    session = Session(tmp_path / "a")
    info = session.connect_usb(adapter.port)
    codes = session.read_codes()
    session.close()
    assert isinstance(info, VehicleInfo)
    assert info.adapter.speed == speed

    # A replay goes through the same speeds, without waiting for answers that never came
    (log,) = (tmp_path / "a").glob("*/*.jsonl")
    session = Session(tmp_path / "b")
    assert session.connect_replay(read_recording(log)) == info
    assert session.read_codes() == codes
    session.close()
    assert sent(read_log(tmp_path / "b")) == sent(read_log(tmp_path / "a"))


def test_last_speed_is_tried_first(usb: Callable[..., FakeUsbAdapter], tmp_path: Path) -> None:
    session = Session(tmp_path)
    assert isinstance(session.connect_usb(usb(9600).port, last_speed=9600), VehicleInfo)
    session.close()
    assert [r["baud"] for r in read_log(tmp_path) if r.get("event") == "speed"] == ["9600"]


def test_something_else_than_an_adapter(
    usb: Callable[..., FakeUsbAdapter], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(elm327, "SPEED_TIMEOUT", 0.05)
    session = Session(tmp_path)
    assert isinstance(session.connect_usb(usb(300).port), Disconnected)
    assert set(sent(read_log(tmp_path))) == {"ATI"}  # nothing was sent to a car


def test_unplugged_between_two_kinds_of_codes(
    usb: Callable[..., FakeUsbAdapter], tmp_path: Path
) -> None:
    adapter = usb(115200)
    adapter.replies |= {"03": "7E80443010133\r\r>", "07": None}
    session = Session(tmp_path)
    assert isinstance(session.connect_usb(adapter.port), VehicleInfo)
    codes = session.read_codes()
    assert codes["stored"] == {"7E8": Value(("P0133",))}  # what was read is kept
    assert isinstance(codes["pending"], Disconnected)
    assert isinstance(codes["permanent"], Disconnected)
    assert not session.is_connected


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (serial.SerialException(errno.EACCES, "Permission denied"), "access"),
        (serial.SerialException(errno.EBUSY, "Busy"), "busy"),
        (serial.SerialException(errno.ENOENT, "No such file"), ""),
    ],
)
def test_port_that_cannot_be_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception, reason: str
) -> None:
    def fail(*_: object, **__: object) -> None:
        raise error

    monkeypatch.setattr(serial, "Serial", fail)
    result = Session(tmp_path).connect_usb(UsbPort("/dev/ttyUSB0", "x", ""))
    assert isinstance(result, Disconnected) and result.reason == reason


def test_port_used_by_another_window(usb: Callable[..., FakeUsbAdapter], tmp_path: Path) -> None:
    port = usb(115200).port
    first, second = Session(tmp_path / "a"), Session(tmp_path / "b")
    assert isinstance(first.connect_usb(port), VehicleInfo)
    result = second.connect_usb(port)
    first.close()
    assert isinstance(result, Disconnected) and result.reason == "busy"


@pytest.fixture
def server() -> Iterator[FakeAdapter]:
    adapter = FakeAdapter()
    yield adapter
    adapter.close()


def test_what_the_adapter_lacks_is_noted(server: FakeAdapter, tmp_path: Path) -> None:
    server.replies |= {
        "ATM0": "?\r\r>",
        "ATS0": "?\r\r>",
        "0100": "7E8 06 41 00 BE 3F A8 12\r\r>",
        "STDI": "OBDLink EX r1.2.3\r\r>",
        "ATRV": "OK\r\r>",
    }
    session = Session(tmp_path)
    info = session.connect("127.0.0.1", server.port)
    session.close()
    assert isinstance(info, VehicleInfo)
    assert info.adapter.missing == ("ATS0", "ATM0")
    assert info.adapter.name == "OBDLink EX r1.2.3" and info.adapter.is_obdlink
    assert info.adapter.voltage == ""  # not made up from an answer that is not a voltage


@pytest.mark.parametrize(
    ("replies", "times", "expected"),
    [
        ({"03": "NO DATA\r\r>", "0100": "NO DATA\r\r>"}, 3, NoAnswer("NO DATA")),
        ({"03": "NO DATA\r\r>"}, 3, NoAnswer("NO DATA", car_is_there=True)),
        ({"03": "CAN ERROR\r\r>"}, 3, CanError("CAN ERROR")),
        ({"03": "7E8037F0311\r\r>"}, 1, {"7E8": NotSupported()}),
        ({"03": "BUFFER FULL\r\r>"}, 1, Garbled("BUFFER FULL")),
    ],
)
def test_a_few_attempts(
    server: FakeAdapter,
    tmp_path: Path,
    replies: dict[str, str | None],
    times: int,
    expected: object,
) -> None:
    session = Session(tmp_path)
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)
    server.replies |= replies
    assert read_stored(session) == expected
    session.close()
    assert server.received.count("03") == times


def test_can_error_while_looking_for_the_car(server: FakeAdapter, tmp_path: Path) -> None:
    server.replies["0100"] = "SEARCHING...\rCAN ERROR\r\r>"
    assert isinstance(Session(tmp_path).connect("127.0.0.1", server.port), CanError)
    assert server.received.count("0100") == 3


def test_supported_values_from_two_units(server: FakeAdapter, tmp_path: Path) -> None:
    server.replies |= {
        "0100": "7E80641008000000100\r7E90641004000000000\r\r>",
        "0120": "7E80641200000000100\r\r>",
        "0140": "7E80641400000000100\r\r>",
        "0160": "7E80641600000005000\r\r>",
    }
    session = Session(tmp_path)
    info = session.connect("127.0.0.1", server.port)
    session.close()
    assert isinstance(info, VehicleInfo)
    supported = info.supported
    assert supported.by_unit == {
        "7E8": frozenset({0x01, 0x20, 0x40, 0x60, 0x7A, 0x7C}),
        "7E9": frozenset({0x02}),
    }
    assert [supported.has(v) for v in (0x7A, 0x7B, 0x7C)] == [True, False, True]
    assert "0180" not in server.received


@pytest.mark.parametrize("reply", ["NO DATA\r\r>", "7E80641\r\r>", "xx\r\r>"])
def test_unknown_is_not_the_same_as_unsupported(
    server: FakeAdapter, tmp_path: Path, reply: str
) -> None:
    server.replies["0120"] = reply
    session = Session(tmp_path)
    info = session.connect("127.0.0.1", server.port)
    session.close()
    assert isinstance(info, VehicleInfo)
    assert info.supported.has(0x01) is True
    assert info.supported.has(0x7A) is None


def test_vin_goes_through_the_whole_program_but_not_into_an_anonymised_report(
    server: FakeAdapter, tmp_path: Path
) -> None:
    server.replies |= WITH_VIN
    session = Session(tmp_path / "a")
    info = session.connect("127.0.0.1", server.port)
    codes = session.read_codes()
    session.close()
    assert isinstance(info, VehicleInfo)
    assert info.vin == {"7E8": Value(VIN)}

    (log,) = (tmp_path / "a").glob("*/*.jsonl")
    assert scan_text(log.read_text(encoding="utf-8"), [VIN])  # so that the test proves something
    text = make_report(log, anonymous=True)
    assert not [f for f in scan_text(text, [VIN]) if "private list" in f.reason]
    assert VIN[-6:] not in text and V[-12:] not in text

    report = tmp_path / "report.jsonl"
    report.write_text(text, encoding="utf-8")
    session = Session(tmp_path / "b")
    replayed = session.connect_replay(read_recording(report))
    assert isinstance(replayed, VehicleInfo)
    assert replayed.vin == {"7E8": Value("MADEUPCARNUMBERXX")}
    assert replayed.supported == info.supported
    assert session.read_codes() == codes
    session.close()


def test_vin_is_not_asked_for_when_the_car_does_not_have_it(
    server: FakeAdapter, tmp_path: Path
) -> None:
    session = Session(tmp_path)
    info = session.connect("127.0.0.1", server.port)
    session.close()
    assert isinstance(info, VehicleInfo) and info.vin == NotSupported()
    assert "0902" not in server.received


def older(vin: str) -> list[str]:
    padded = b"\0\0\0" + vin.encode()
    parts = [padded[n : n + 4].hex().upper() for n in range(0, 20, 4)]
    return [f"486B104902{n:02X}{part}00" for n, part in enumerate(parts, start=1)]


@pytest.mark.parametrize(
    ("lines", "protocol", "expected"),
    [
        (older(VIN), "3", {"10": Value(VIN)}),
        (older(VIN)[::-1], "3", {"10": Value(VIN)}),
        (older(VIN)[1:], "3", {"10": Garbled("Part of the VIN is missing")}),
        (["7E8037F0911"], "6", {"7E8": NotSupported()}),
        (CAN_VIN.split("\r")[:3], "6", {"7E8": Value(VIN)}),
        (
            CAN_VIN.replace(V[-2:], "4F").split("\r")[:3],  # the letter O is never used
            "6",
            {"7E8": Garbled("Not a valid VIN")},
        ),
    ],
)
def test_decode_vin(lines: list[str], protocol: str, expected: object) -> None:
    assert decode_vin(parse_reply(lines, protocol)) == expected


def test_log_from_version_0_4_can_still_be_replayed(tmp_path: Path) -> None:
    """It has no answers to what later versions ask."""
    exchanges = [
        ("ATZ", "\r\rELM327 v1.5\r\r>"),
        ("ATE0", "ATE0\rOK\r\r>"),
        *((command, "OK\r\r>") for command in ("ATL0", "ATS0", "ATM0", "ATH1", "ATSP0")),
        ("0100", "7E8064100BE3FA81300\r\r>"),
        ("ATDPN", "A6\r\r>"),
        ("03", "NO DATA\r\r>"),
        ("03", "7E80443010133\r\r>"),
    ]
    records: list[dict[str, object]] = [{"log_format": 1, "program": "0.4.0"}]
    for number, (command, reply) in enumerate(exchanges):
        records.append({"t": number, "dir": "tx", "text": command + "\r"})
        records.append({"t": number, "dir": "rx", "text": reply})
    path = tmp_path / "old.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    session = Session(tmp_path / "logs")
    info = session.connect_replay(read_recording(path))
    assert isinstance(info, VehicleInfo)
    assert info.vin == NotRecorded("0902") and not info.supported.is_complete
    codes = session.read_codes()
    session.close()
    assert codes["stored"] == {"7E8": Value(("P0133",))}
    assert codes["pending"] == NotRecorded("07")


def test_error_in_the_program_is_logged(tmp_path: Path) -> None:
    session = Session(tmp_path)
    session.connect_demo()
    try:
        raise RuntimeError("something private")
    except RuntimeError as error:
        session.note_program_error(error)
    session.close()
    (log,) = tmp_path.glob("*/*.jsonl")
    assert "something private" in log.read_text(encoding="utf-8")
    text = make_report(log, anonymous=True)
    assert "something private" not in text
    assert "test_adapter_and_car.py:" in text
