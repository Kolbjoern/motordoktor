"""No VIN may be left in an anonymised report, in any form.

The VINs are made up and put together here, because the private-data check would otherwise stop
this file. The results are searched by that check too. It was written separately, so a mistake in
the program is not repeated in its own test.
"""

import json
import random
import re
from pathlib import Path
from typing import Any

import pytest

from motordoktor.adapter.elm327 import Reply, parse_reply
from motordoktor.connection.recording import Recording, parse_recording
from motordoktor.services import anonymise as module
from motordoktor.services.anonymise import (
    MADE_UP_VIN,
    REMOVED,
    NotAnonymousError,
    anonymise,
)
from tools.check_private_data import scan_text

VIN = "ZZZ" + "ABCDE" + "9" + "X" + "0" * 4 + "123"
OTHER_VIN = "YYV" + "ZZZ2K" + "ZEX" + "047" + "815"
CODES = "7E81008430304012463\r7E9044301C100000000\r7E82106710000000000\r\r>"


def coded(text: str) -> str:
    return text.encode().hex().upper()


def can(vin: str, header: str = "7E8", fill: str = "") -> list[str]:
    return [
        f"{header}1014490201{coded(vin[:3])}",
        f"{header}21{coded(vin[3:10])}",
        f"{header}22{coded(vin[10:])}{fill}",
    ]


def older(vin: str, header: str = "486B10") -> list[str]:
    padded = "000000" + coded(vin)
    lines = [f"{header}4902{n + 1:02X}{padded[n * 8 : n * 8 + 8]}" for n in range(5)]
    return [f"{line}{sum(bytes.fromhex(line)) % 256:02X}" for line in lines]


def spaced(lines: list[str], header: int) -> list[str]:
    return [line[:header] + " " + " ".join(re.findall("..", line[header:])) for line in lines]


REPLIES: dict[str, list[str]] = {
    "11 bits": can(VIN),
    "29 bits": can(VIN, "18DAF110"),
    "two control units": [
        line for pair in zip(can(VIN), can(VIN, "7E9"), strict=True) for line in pair
    ],
    "two different cars": [
        line for pair in zip(can(VIN), can(OTHER_VIN, "7E9"), strict=True) for line in pair
    ],
    "with spaces": spaced(can(VIN), 3),
    "29 bits with spaces": spaced(can(VIN, "18DAF110"), 8),
    "older": older(VIN),
    "older, other header": older(VIN, "87F110"),
    "searching first": ["SEARCHING..." + can(VIN)[0], *can(VIN)[1:]],
    "bus init first": ["BUS INIT: ...OK", *older(VIN)],
    "echo": ["0902", *can(VIN)],
    "first line missing": can(VIN)[1:],
    "middle line missing": [can(VIN)[0], can(VIN)[2]],
    "wrong order": can(VIN)[::-1],
    "line marked as damaged": [can(VIN)[0], can(VIN)[1] + "<DATA ERROR", can(VIN)[2]],
    "cut off": [can(VIN)[0], can(VIN)[1][:-3]],
    "start of a line lost": [can(VIN)[0], can(VIN)[1][3:], can(VIN)[2][4:]],
    "noise in a line": [can(VIN)[0], can(VIN)[1][:9] + "\x80" + can(VIN)[1][10:], can(VIN)[2]],
    "without headers": [
        "014",
        f"0:490201{coded(VIN[:3])}",
        f"1:{coded(VIN[3:10])}",
        f"2:{coded(VIN[10:])}",
    ],
    "one line": [f"490201{coded(VIN)}"],
    "lower case": [line.lower() for line in can(VIN)],
    "plain": [VIN],
}


def split(text: str, sizes: random.Random, longest: int) -> list[str]:
    parts = []
    while text:
        length = sizes.randint(1, longest)
        parts.append(text[:length])
        text = text[length:]
    return parts


def recording(*steps: tuple[str, str], longest: int = 1000, seed: int = 1) -> Recording:
    """Make a log from pairs of command and reply. A command such as "event:x" is an event."""
    records: list[dict[str, Any]] = []
    for command, reply in steps:
        time = len(records) / 10
        if command.startswith("event:"):
            records.append({"t": time, "event": command[6:], "detail": reply})
            continue
        if command:
            records.append({"t": time, "dir": "tx", "text": command + "\r"})
        for part in split(reply, random.Random(seed), longest):
            records.append({"t": time, "dir": "rx", "text": part})
    header = {
        "log_format": 1,
        "program": "0.4.0",
        "session": "x",
        "started": "2026-12-28T18:00:00+01:00",
        "system": "Linux",
        "connection": "tcp 192.168.1.20:35000",
    }
    return Recording(header, tuple(records))


def received(records: list[dict[str, Any]]) -> str:
    return "".join(r["text"] for r in records if r.get("dir") == "rx")


def assert_no_trace(records: list[dict[str, Any]], *vins: str) -> None:
    """Look for any four characters of the VIN after each other, in every form."""
    texts = [received(records)] + [r["detail"] for r in records if "detail" in r]
    # The general check also stops some harmless frames, so only the VINs themselves count here
    for text in "\n".join(json.dumps(r) for r in records), "\n".join(texts).replace("\r", "\n"):
        assert not [f for f in scan_text(text, list(vins)) if "private list" in f.reason]
    for vin in vins:
        for start in range(len(vin) - 3):
            piece = vin[start : start + 4]
            if len(set(piece)) == 1 or piece in MADE_UP_VIN:
                continue
            for text in texts:
                bare = re.sub(
                    r"\\x00|\\x|0x|\\r|[^0-9A-Za-z]", "", text, flags=re.IGNORECASE
                ).upper()
                assert coded(piece) not in bare, (piece, text)
                # Four digits may be a part of anything, but not six
                plain = piece if re.search("[G-Z]", piece) else vin[start : start + 6]
                if (
                    text is not texts[0]
                    and len(set(plain)) > 1
                    and (len(plain) == 6 or plain == piece)
                ):
                    assert plain not in text.upper(), (plain, text)


SETUP = (("ATZ", "\r\rELM327 v1.5\r\r>"), ("ATDPN", "A6\r\r>"))


@pytest.mark.parametrize("longest", [1000, 20, 1])
@pytest.mark.parametrize("lines", REPLIES.values(), ids=REPLIES.keys())
def test_vin_is_removed_from_answers(lines: list[str], longest: int) -> None:
    reply = "\r".join(lines) + "\r\r>"
    original = recording(*SETUP, ("0902", reply), ("03", CODES), longest=longest)
    result = anonymise(original)
    assert_no_trace(result, VIN, OTHER_VIN)
    # Everything else is the same, at the same time and split at the same places
    assert received(result).endswith("\r\r>" + CODES)
    assert received(result).startswith("\r\rELM327 v1.5\r\r>A6\r\r>")
    assert [(r["t"], r["dir"], len(r["text"])) for r in result[1:]] == [
        (r["t"], r["dir"], len(r["text"])) for r in original.records
    ]


@pytest.mark.parametrize(
    ("lines", "protocol"),
    [
        (can(VIN), "6"),
        (can(VIN, fill="AAAAAA"), "6"),
        (can(VIN, "18DAF110"), "7"),
        (older(VIN), "3"),
    ],
)
def test_made_up_vin_can_be_read(lines: list[str], protocol: str) -> None:
    result = anonymise(recording(("0902", "\r".join(lines) + "\r\r>")))
    reply = parse_reply(received(result).rstrip("\r>").split("\r"), protocol)
    assert not reply.damaged
    start = 3  # 49 02 and a number
    data = b"".join(message.data[start:] for message in reply.messages)
    assert data.strip(b"\0") == MADE_UP_VIN.encode()


def test_checksum_says_nothing_about_the_vin() -> None:
    result = received(anonymise(recording(("0902", "\r".join(older(VIN)) + "\r\r>"))))
    assert all(line.endswith("00") for line in result.rstrip("\r>").split("\r"))


@pytest.mark.parametrize("command", ["", "ATZ", "0100", "0904"])
@pytest.mark.parametrize("name", ["11 bits", "29 bits", "older", "two control units"])
def test_vin_in_the_answer_to_something_else(command: str, name: str) -> None:
    """For example left in the adapter when the program was stopped while reading it."""
    reply = "\r".join(REPLIES[name]) + "\r\r>"
    assert_no_trace(anonymise(recording((command, reply), ("03", CODES))), VIN)


@pytest.mark.parametrize("command", ["", "ATZ", "010C"])
def test_leftover_end_of_a_vin(command: str) -> None:
    reply = "\r".join(can(VIN)[1:]) + "\r\r>"
    assert_no_trace(anonymise(recording((command, reply))), VIN)


def test_null_bytes_inside_the_vin() -> None:
    reply = "\0".join("\r".join(can(VIN)) + "\r\r>")
    result = anonymise(recording(("0902", reply), longest=7))
    assert received(result).count("\0") == reply.count("\0")
    records = [r | {"text": r["text"].replace("\0", "")} if "text" in r else r for r in result]
    assert_no_trace(records, VIN)


@pytest.mark.parametrize("knows_the_vin", [True, False])
@pytest.mark.parametrize(
    "detail",
    [
        VIN,
        VIN.lower(),
        f"Value(value='{VIN}')",
        repr(b"\x49\x02\x01" + VIN.encode()),
        repr(b"\x00\x01" + VIN.encode() + b"\xaa"),
        f"Unexpected answer: {VIN.encode().hex(' ')}",
        f"Unexpected answer: {VIN.encode().hex()}",
        "".join(f"\\x{b:02x}" for b in VIN.encode()),
        ", ".join(f"0x{b:02X}" for b in VIN.encode()),
    ],
)
def test_vin_in_events(detail: str, knows_the_vin: bool) -> None:
    """The VIN is found by itself, also when the answer it came from is not in the log."""
    first = [("0902", "\r".join(can(VIN)) + "\r\r>")] if knows_the_vin else []
    result = anonymise(recording(*first, ("event:result", detail)))
    assert_no_trace(result, VIN)
    assert result[-1]["detail"] == REMOVED


@pytest.mark.parametrize(
    "detail",
    [
        f"Unexpected answer to 0902: {can(VIN)}",
        f"Garbled(detail='Unexpected answer: {VIN[8:].encode().hex(' ')}')",
        f"The last part is {VIN[9:]}",
        f"{VIN[:3]} {VIN[3:9]} {VIN[9:]}",
        " ".join(VIN),
        repr([b"\x49\x02\x03" + VIN[5:9].encode()]),
    ],
)
def test_pieces_of_a_known_vin_in_events(detail: str) -> None:
    reply = "\r".join(can(VIN)) + "\r\r>"
    assert_no_trace(anonymise(recording(("0902", reply), ("event:result", detail))), VIN)


@pytest.mark.parametrize("seed", range(150))
def test_random_damage(seed: int) -> None:
    """Characters are lost, changed and added at random places, and the VIN is random too."""
    chance = random.Random(seed)
    letters, digits = "ABCDEFGHJKLMNPRSTUVWXYZ", "0123456789"
    vin = "".join(chance.choice(letters + digits) for _ in range(11))
    vin = "W" + vin[1:] + "".join(chance.choice(digits) for _ in range(6))
    lines = chance.choice([can(vin), can(vin, "18DAF110"), older(vin), can(vin, "7E9")])
    reply = "\r".join(lines) + "\r\r>"
    for _ in range(chance.randint(0, 4)):
        place = chance.randrange(len(reply) - 3)
        action = chance.randrange(3)
        new = "" if action == 0 else chance.choice("0123456789ABCDEF\x00\xffG\r")
        reply = reply[:place] + new + reply[place + (action < 2) :]
    result = anonymise(
        recording(
            ("0902", reply),
            ("event:result", f"Garbled(detail={reply!r})"),
            longest=chance.choice([1, 5, 1000]),
            seed=seed,
        )
    )
    # Four characters of the original are found only if the damage left them
    assert_no_trace(result, vin)


def test_engine_serial_number_is_removed_but_not_the_calibration() -> None:
    number = "4" + "R" * 3 + "7654321" + "K" * 6
    calibration = can("CAL-8899.1" + "ABCDEFG")  # same shape, other request
    calibration[0] = calibration[0].replace("490201", "490401")
    serial = [line.replace("490201", "490D01") for line in can(number)]
    original = "\r".join(calibration) + "\r\r>"
    result = received(
        anonymise(recording(("0904", original), ("090D", "\r".join(serial) + "\r\r>")))
    )
    assert result.startswith(original)
    assert coded("7654321") not in result.removeprefix(original)


@pytest.mark.parametrize("reply", ["7E8037F0912", "NO DATA", "CAN ERROR", "STOPPED", "?"])
def test_refusals_are_kept(reply: str) -> None:
    assert received(anonymise(recording(("0902", f"{reply}\r\r>")))) == f"{reply}\r\r>"


def test_fault_codes_with_the_same_digits_as_the_vin_are_kept() -> None:
    vin = VIN[:11] + "P0" + "0133"
    codes = "{'7E8': Value(value=('P0133', 'U0100'))}"
    frame = "7E8064302" + "0133C100" + "\r\r>"  # in parts, since it has the length of a VIN
    result = anonymise(
        recording(
            ("0902", "\r".join(can(vin)) + "\r\r>"),
            ("03", frame),
            ("event:result", codes),
        )
    )
    assert result[-1]["detail"] == codes
    assert received(result).endswith(frame)


def test_other_personal_details_are_left_out() -> None:
    home = str(Path.home())
    plate = "ZZ" + "00123"
    records = recording(
        ("event:disconnected", f"[Errno 28] No space left: '{home}/.local/share/x'"),
        ("event:disconnected", "Could not open port socket://10.0.0.7:35000: refused"),
        ("event:disconnected", "No such file: '/run/media/someone/USB/x'"),
        ("event:user action", f"changed the registration number to {plate}"),
        ("event:notes", f"a new kind of event about {plate}"),
        ("event:user action", "read stored codes"),
    )
    records.records[0]["owner"] = "Someone"
    records.header["registration"] = plate
    result = anonymise(records)
    text = json.dumps(result)
    for private in (home, "10.0.0.7", "192.168", "someone", "Someone", plate, "session"):
        assert private not in text
    assert result[0]["connection"] == "tcp"
    assert result[-1]["detail"] == "read stored codes"
    assert result[-2] == {"t": 0.4, "event": REMOVED}


def test_can_be_done_again() -> None:
    first = anonymise(recording(("0902", "\r".join(can(VIN)) + "\r\r>"), ("event:result", VIN)))
    text = "\n".join(json.dumps(record) for record in first)
    assert anonymise(parse_recording(text)) == first


def test_nothing_is_returned_if_something_is_left(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "REMOVED", VIN)
    with pytest.raises(NotAnonymousError):
        anonymise(recording(("event:result", VIN)))
    monkeypatch.undo()
    monkeypatch.setattr(module._Answers, "_replace", lambda *_: None)
    with pytest.raises(NotAnonymousError):
        anonymise(recording(("0902", "\r".join(can(VIN)) + "\r\r>")))


def test_made_up_vin_is_not_taken_for_a_real_one() -> None:
    assert len(MADE_UP_VIN) == 17
    assert scan_text(MADE_UP_VIN + "\n" + coded(MADE_UP_VIN), []) == []
    assert isinstance(parse_reply(can(MADE_UP_VIN), "6"), Reply)


@pytest.mark.parametrize("event", ["car check", "history"])
def test_events_about_the_history_only_say_fixed_words(event: str) -> None:
    for detail in ("same", "saved", "not saved: wrong_car"):
        kept = anonymise(recording((f"event:{event}", detail)))[-1]["detail"]
        assert kept in (detail, REMOVED)
    for detail in ("saved to Grandma", "not saved: wrong_car ZZ", "same ", "Grandma"):
        assert anonymise(recording((f"event:{event}", detail)))[-1]["detail"] == REMOVED
