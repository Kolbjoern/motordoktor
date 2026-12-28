"""A replay gives the same result as the original session, and asks its questions the same way."""

import json
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from motordoktor.adapter import elm327
from motordoktor.adapter.elm327 import Elm327
from motordoktor.connection.log import CommunicationLog
from motordoktor.connection.recording import Recording, RecordingError, parse_recording
from motordoktor.connection.recording import read_recording as read
from motordoktor.connection.replay import ReplayConnection
from motordoktor.diagnostics.results import Disconnected, NotRecorded, Value
from motordoktor.diagnostics.vehicle import VehicleInfo
from motordoktor.safety.gate import ApprovedCommand, BlockedCommandError
from motordoktor.services.reports import make_report
from motordoktor.services.session import Session
from tests.helpers import HANG_UP, SILENCE, FakeAdapter, read_log, read_stored, sent

THREE_CODES = "7E81008430301430196\r7E82102340000000000\r\r>"


def only_log(directory: Path) -> Path:
    (path,) = directory.glob("*/*.jsonl")
    return path


def use(session: Session, connect: Callable[[], object], readings: int) -> list[object]:
    results = [connect()]
    results += [read_stored(session) for _ in range(readings)]
    session.close()
    return results


@pytest.mark.parametrize(
    "replies",
    [
        {"03": THREE_CODES},
        {"03": "7E8024300\r\r>"},
        {"03": "7E80443010133\r7E9037F0311\r\r>"},
        {"03": "7E8024300\rxx\r\r>"},
        {"03": "NO DATA\r\r>"},
        {"03": "CAN ERROR\r\r>"},
        {"03": "\xff\xfe\x80\0\r\r>"},
        {"03": "LV RESET\r\r>"},
        {"03": "7E80443"},  # stops in the middle of the answer
        {"03": SILENCE},
        {"03": HANG_UP},
        {"0100": "SEARCHING...\rUNABLE TO CONNECT\r\r>"},
        {"0100": HANG_UP},
        {"ATZ": HANG_UP},
        {"ATH1": "?\r\r>"},
        {"ATDPN": "AA\r\r>"},
    ],
    ids=lambda replies: repr(replies)[:40],
)
def test_same_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replies: dict[str, str | None]
) -> None:
    monkeypatch.setattr(elm327, "REQUEST_TIMEOUT", 0.3)
    server = FakeAdapter(replies)
    session = Session(tmp_path / "a")
    original = use(session, lambda: session.connect("127.0.0.1", server.port), 2)
    server.close()

    records = read_log(tmp_path / "a")
    for form in "log", "complete", "anonymised":
        report = only_log(tmp_path / "a")
        if form != "log":
            text = make_report(report, anonymous=form == "anonymised")
            report = tmp_path / f"{form}.jsonl"
            report.write_text(text, encoding="utf-8")
        recording = read(report)
        session = Session(tmp_path / form)
        assert use(session, partial(session.connect_replay, recording), 2) == original, form
        # The same questions, and the same answers split at the same places
        assert without_time(read_log(tmp_path / form)) == without_time(records), form


def without_time(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in record.items() if k != "t"} for record in records[1:]]


def test_failed_connection(tmp_path: Path) -> None:
    server = FakeAdapter()
    server.close()
    session = Session(tmp_path / "a")
    original = session.connect("127.0.0.1", server.port)
    assert isinstance(original, Disconnected)
    recording = read(only_log(tmp_path / "a"))
    assert Session(tmp_path / "b").connect_replay(recording) == original


def demo_recording(directory: Path, readings: int = 1) -> Recording:
    session = Session(directory)
    use(session, session.connect_demo, readings)
    return read(only_log(directory))


def test_no_recorded_answer(tmp_path: Path) -> None:
    session = Session(tmp_path / "b")
    assert isinstance(session.connect_replay(demo_recording(tmp_path / "a")), VehicleInfo)
    assert isinstance(read_stored(session), dict)
    assert read_stored(session) == NotRecorded("03")
    assert session.is_connected
    session.close()


def test_no_recorded_answer_while_connecting(tmp_path: Path) -> None:
    recording = demo_recording(tmp_path / "a")
    fewer = tuple(r for r in recording.records if r.get("text") != "ATM0\r")
    session = Session(tmp_path / "b")
    assert session.connect_replay(Recording(recording.header, fewer)) == NotRecorded("ATM0")
    assert not session.is_connected


def test_the_log_of_a_replay_is_marked(tmp_path: Path) -> None:
    recording = demo_recording(tmp_path / "a")
    for name in "bc":  # a replay of a replay too
        session = Session(tmp_path / name)
        assert isinstance(session.connect_replay(recording), VehicleInfo)
        session.close()
        recording = read(only_log(tmp_path / name))
        assert recording.connection == "replay of demo"


def test_everything_goes_through_the_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What is in the file is never sent, and a request that is not approved gets no answer."""
    recording = demo_recording(tmp_path / "a")
    extra: tuple[dict[str, object], ...] = (
        {"t": 9.0, "dir": "tx", "text": "04\r"},
        {"t": 9.1, "dir": "rx", "text": "7E80144\r\r>"},
    )
    recording = Recording(recording.header, recording.records + extra)
    passed: list[str] = []
    original = ApprovedCommand.__post_init__

    def note(command: ApprovedCommand) -> None:
        original(command)
        passed.append(command.text)

    monkeypatch.setattr(ApprovedCommand, "__post_init__", note)
    log = CommunicationLog(tmp_path / "b", "test")
    connection = ReplayConnection(recording, False, log)
    adapter = Elm327(connection, lambda: False)
    adapter.set_up()
    assert adapter.find_car() is None
    with pytest.raises(BlockedCommandError):
        adapter.request("04")
    with pytest.raises(TypeError):
        connection.send("04")  # type: ignore[arg-type]
    adapter.request("03")
    log.close()
    records = read_log(tmp_path / "b")
    assert sent(records) == passed
    assert "04" not in passed
    assert [r["text"] for r in records if r.get("event") == "blocked"] == ["04"]


@pytest.mark.parametrize("original_speed", [True, False])
def test_speed(tmp_path: Path, original_speed: bool) -> None:
    recording = demo_recording(tmp_path / "a")
    asked = False
    slower = []
    for record in recording.records:
        asked = asked or record.get("text") == "03\r"
        is_answer = asked and record.get("dir") == "rx"
        slower.append(record | {"t": record["t"] + (0.6 if is_answer else 0)})
    session = Session(tmp_path / "b")
    session.connect_replay(Recording(recording.header, tuple(slower)), original_speed)
    before = time.monotonic()
    result = read_stored(session)
    passed = time.monotonic() - before
    session.close()
    assert isinstance(result, dict) and result["7E9"] == Value(("U0100", "U0FFF"))
    assert 0.5 < passed < 2 if original_speed else passed < 0.3


def test_log_that_was_cut_off(tmp_path: Path) -> None:
    demo_recording(tmp_path / "a")
    text = only_log(tmp_path / "a").read_text(encoding="utf-8")
    recording = parse_recording(text[: text.index('"03') + 8])  # in the middle of a record
    session = Session(tmp_path / "b")
    assert isinstance(session.connect_replay(recording), VehicleInfo)
    assert isinstance(read_stored(session), NotRecorded | Disconnected)
    session.close()


HEADER = json.dumps({"log_format": 1})


@pytest.mark.parametrize(
    "text",
    [
        "",
        "hello",
        "[]\n",
        "{}\n",
        '{"log_format": 2}\n',
        '{"report_format": 2}\n' + HEADER,
        HEADER + "\nnot json\n" + HEADER,
        HEADER + "\n[1]\n",
        HEADER + '\n{"dir": "rx", "text": "x"}\n',
        HEADER + '\n{"t": 1, "dir": "rx"}\n',
        HEADER + '\n{"t": 1, "dir": "up", "text": "x"}\n',
        HEADER + '\n{"t": 1, "dir": "tx", "text": "\u20ac"}\n',
    ],
)
def test_other_files_are_refused(text: str) -> None:
    with pytest.raises(RecordingError):
        parse_recording(text)
