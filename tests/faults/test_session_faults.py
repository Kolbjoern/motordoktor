"""What happens when the adapter or the car misbehaves."""

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from motordoktor.adapter import elm327
from motordoktor.diagnostics.results import CanError, Disconnected, Garbled, NoAnswer, Value
from motordoktor.diagnostics.vehicle import VehicleInfo
from motordoktor.services.session import Session
from tests.helpers import HANG_UP, SILENCE, FakeAdapter, read_log, read_stored, sent

type Start = Callable[[dict[str, str | None]], tuple[FakeAdapter, Session]]


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Start]:
    opened: list[tuple[FakeAdapter, Session]] = []

    def create(replies: dict[str, str | None]) -> tuple[FakeAdapter, Session]:
        opened.append((FakeAdapter(replies), Session(tmp_path)))
        return opened[-1]

    yield create
    for server, session in opened:
        session.close()
        server.close()


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("7E80443010133\r\r>", {"7E8": Value(("P0133",))}),
        ("\x007E80443\x00010133\r\r>", {"7E8": Value(("P0133",))}),  # stray NULL bytes
        ("03\r7E80443010133\r\r>", {"7E8": Value(("P0133",))}),  # echo
        ("BUS INIT: ...OK\r7E80443010133\r\r>", {"7E8": Value(("P0133",))}),
    ],
)
def test_readable_replies(start: Start, reply: str, expected: object) -> None:
    server, session = start({"03": reply})
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)
    assert read_stored(session) == expected


@pytest.mark.parametrize(
    ("reply", "kind"),
    [
        ("NO DATA\r\r>", NoAnswer),
        ("UNABLE TO CONNECT\r\r>", NoAnswer),
        ("\r>", NoAnswer),
        ("CAN ERROR\r\r>", CanError),
        ("BUS INIT: ...ERROR\r\r>", Garbled),
        ("BUFFER FULL\r\r>", Garbled),
        ("STOPPED\r\r>", Garbled),
        ("?\r\r>", Garbled),
        ("\xff\xfe\x80\r\r>", Garbled),
    ],
)
def test_error_messages_keep_the_connection(start: Start, reply: str, kind: type) -> None:
    server, session = start({"03": reply})
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)
    assert isinstance(read_stored(session), kind)
    assert session.is_connected


@pytest.mark.parametrize("reply", [HANG_UP, "LV RESET\r\r>", "ERR94\r\r>", SILENCE, "7E8 04 43"])
def test_lost_connection_while_reading(
    start: Start, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reply: str | None
) -> None:
    monkeypatch.setattr(elm327, "REQUEST_TIMEOUT", 0.3)
    server, session = start({"03": reply})
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)
    assert isinstance(read_stored(session), Disconnected)
    assert not session.is_connected
    assert isinstance(read_stored(session), Disconnected)
    assert server.received.count("03") == 1  # not repeated
    assert any(r.get("event") == "disconnected" for r in read_log(tmp_path))


@pytest.mark.parametrize(
    ("replies", "kind"),
    [
        ({"ATZ": HANG_UP}, Disconnected),
        ({"ATZ": "\r>"}, Disconnected),
        ({"ATH1": "?\r\r>"}, Disconnected),
        ({"0100": "SEARCHING...\rUNABLE TO CONNECT\r\r>"}, NoAnswer),
        ({"0100": "SEARCHING...\rCAN ERROR\r\r>"}, CanError),
        ({"0100": "7E8024300\r\r>"}, Garbled),
        ({"ATDPN": "AA\r\r>"}, Garbled),  # J1939, for trucks
        ({"ATDPN": "\r>"}, Garbled),
    ],
)
def test_failed_connection(start: Start, replies: dict[str, str | None], kind: type) -> None:
    server, session = start(replies)
    assert isinstance(session.connect("127.0.0.1", server.port), kind)
    assert not session.is_connected


def test_nothing_is_listening(tmp_path: Path) -> None:
    server = FakeAdapter()
    server.close()
    assert isinstance(Session(tmp_path).connect("127.0.0.1", server.port), Disconnected)


def test_can_connect_again_after_cancelling_a_request(start: Start) -> None:
    server, session = start({"03": SILENCE})
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)
    threading.Timer(0.2, session.cancel).start()
    before = time.monotonic()
    assert isinstance(read_stored(session), Disconnected)
    assert time.monotonic() - before < 1.5
    session.disconnect()
    server.replies["03"] = "7E8024300\r\r>"
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)
    assert read_stored(session) == {"7E8": Value(())}


def test_nothing_is_sent_when_logging_fails(start: Start, monkeypatch: pytest.MonkeyPatch) -> None:
    server, session = start({})
    assert isinstance(session.connect("127.0.0.1", server.port), VehicleInfo)

    def full(*_: object) -> None:
        raise OSError("No space left on device")

    monkeypatch.setattr("motordoktor.connection.log.CommunicationLog._write", full)
    assert isinstance(read_stored(session), Disconnected)
    assert "03" not in server.received


def test_everything_sent_and_received_is_logged(start: Start, tmp_path: Path) -> None:
    reply = "7E80443010133\r\r>"
    server, session = start({"03": reply})
    session.connect("127.0.0.1", server.port)
    read_stored(session)
    session.close()
    records = read_log(tmp_path)
    assert sent(records) == server.received
    received = "".join(r["text"] for r in records if r.get("dir") == "rx")
    assert reply in received
