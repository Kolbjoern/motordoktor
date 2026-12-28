"""The warning light, the self-tests and the freeze frame, from made-up answers."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from motordoktor.diagnostics.details import Details
from motordoktor.diagnostics.freeze_frame import FreezeFrame
from motordoktor.diagnostics.results import (
    CanError,
    Disconnected,
    Garbled,
    NoAnswer,
    NotRecorded,
    NotSupported,
    Value,
)
from motordoktor.diagnostics.status import decode_status
from motordoktor.diagnostics.values import DEFINITIONS, decode_value
from motordoktor.i18n.translator import Translator, load_texts
from motordoktor.services.session import Session
from motordoktor.ui.details_view import describe_frames, describe_tests, format_value, frame_rows
from tests.helpers import HANG_UP, FakeAdapter, frame

STATUS = bytes.fromhex("820FEB42")
FRAME: dict[str, str | None] = {
    "020200": "7E8054202000401\r\r>",
    "020000": "7E8074200005800000100\r\r>",  # 02, 04, 05 and 20
    "022000": "7E8074220000000000100\r\r>",  # 40
    "024000": "7E8074240004000000000\r\r>",  # 42
    "020400": "7E8044204008C\r\r>",
    "020500": "7E8044205007E\r\r>",
    "024200": "7E8054242003714\r\r>",
}


@pytest.fixture
def adapter() -> Iterator[FakeAdapter]:
    made = FakeAdapter(FRAME | {"03": "7E80443010401\r\r>"})
    yield made
    made.close()


def read(adapter: FakeAdapter, folder: Path) -> Details:
    session = Session(folder)
    session.connect("127.0.0.1", adapter.port)
    details = session.scan().details
    session.close()
    assert details
    return details


def first_frame(details: Details) -> FreezeFrame:
    found = details.frames["7E8"]
    assert isinstance(found, Value)
    return found.value


# Decoding


def test_diesel_status() -> None:
    status = decode_status(STATUS)
    assert (status.is_light_on, status.code_count, status.is_diesel) == (True, 2, True)
    assert status.tests == {
        "misfire": True, "fuel_system": True, "components": True, "nmhc_catalyst": True,
        "nox": False, "boost": True, "exhaust_sensor": True, "particulate_filter": False,
        "egr": True,
    }  # fmt: skip


def test_petrol_status() -> None:
    status = decode_status(bytes.fromhex("0077 E1 21"))
    assert (status.is_light_on, status.code_count, status.is_diesel) == (False, 0, False)
    assert status.tests == {
        "misfire": False, "fuel_system": False, "components": False, "catalyst": False,
        "oxygen_sensor": False, "oxygen_sensor_heater": True, "egr": True,
    }  # fmt: skip


def test_no_tests() -> None:
    assert decode_status(bytes(4)).tests == {}


@pytest.mark.parametrize(
    ("number", "data", "expected"),
    [
        (0x04, "FF", 100), (0x05, "00", -40), (0x05, "7E", 86), (0x06, "80", 0), (0x07, "00", -100),
        (0x0A, "10", 48), (0x0B, "96", 150), (0x0C, "2328", 2250), (0x0D, "50", 80),
        (0x0E, "80", 0), (0x10, "157C", 55), (0x23, "1770", 60000), (0x42, "3714", 14.1),
        (0x44, "8000", 1), (0x5D, "6900", 0), (0x5E, "0014", 1), (0x61, "7D", 0),
    ],
)  # fmt: skip
def test_values(number: int, data: str, expected: float) -> None:
    assert decode_value(number, bytes.fromhex(data)) == pytest.approx(expected)


@pytest.mark.parametrize("number", DEFINITIONS)
def test_every_value_has_a_text_and_the_right_length(number: int) -> None:
    assert f"value.{number:02X}" in load_texts("nb")
    assert decode_value(number, bytes(DEFINITIONS[number].length)) is not None
    assert decode_value(number, bytes(DEFINITIONS[number].length + 1)) is None


# Reading


def test_everything_is_read(adapter: FakeAdapter, tmp_path: Path) -> None:
    adapter.replies["0101"] = f"{frame('4101820FEB42')}\r7E9037F0112\r\r>"
    details = read(adapter, tmp_path)
    assert details.status == {"7E8": Value(STATUS), "7E9": NotSupported()}
    assert details.frames_problem is None
    values = {4: b"\x8c", 5: b"\x7e", 0x42: b"\x37\x14"}
    assert first_frame(details) == FreezeFrame(
        "P0401", {n: Value(data) for n, data in values.items()}
    )
    assert [command for command in adapter.received if command[:2] == "02"] == [
        "020200", "020000", "022000", "024000", "020400", "020500", "024200",
    ]  # fmt: skip


def test_no_freeze_frame(adapter: FakeAdapter, tmp_path: Path) -> None:
    adapter.replies["020200"] = "7E8054202000000\r\r>"
    details = read(adapter, tmp_path)
    assert details.frames == {"7E8": Value(FreezeFrame(""))} and details.frames_problem is None
    assert "020000" not in adapter.received  # nothing more to ask about


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("NO DATA\r\r>", NoAnswer),
        ("CAN ERROR\r\r>", CanError),
        ("?\r\r>", Garbled),
        (HANG_UP, Disconnected),
    ],
)
def test_no_answer_is_never_no_freeze_frame(
    adapter: FakeAdapter, tmp_path: Path, reply: str | None, expected: type
) -> None:
    adapter.replies["020200"] = reply
    details = read(adapter, tmp_path)
    assert details.frames == {} and isinstance(details.frames_problem, expected)
    shown = describe_frames(details, Translator("nb"))
    assert load_texts("nb")["freeze_frame.none"] not in shown


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("7E8037F0212\r\r>", NotSupported),
        ("7E803420500\r\r>", Garbled),  # no value
        ("7E8044205017E\r\r>", Garbled),  # another frame
        ("NO DATA\r\r>", NoAnswer),
    ],
)
def test_one_value_missing(
    adapter: FakeAdapter, tmp_path: Path, reply: str, expected: type
) -> None:
    adapter.replies["020500"] = reply
    values = first_frame(read(adapter, tmp_path)).values
    assert isinstance(values[5], expected)
    assert values[4] == Value(b"\x8c") and values[0x42] == Value(b"\x37\x14")
    assert "-40" not in format_value(5, values[5], Translator("nb"))


def test_connection_lost_in_the_middle_keeps_what_was_read(
    adapter: FakeAdapter, tmp_path: Path
) -> None:
    adapter.replies["020500"] = HANG_UP
    details = read(adapter, tmp_path)
    assert first_frame(details).values == {4: Value(b"\x8c")}
    assert isinstance(details.frames_problem, Disconnected)
    shown = describe_frames(details, Translator("nb"))
    assert load_texts("nb")["freeze_frame.incomplete"] in shown


def test_the_odometer_is_not_asked_for(adapter: FakeAdapter, tmp_path: Path) -> None:
    """Together with other things, it could tell whose car it is."""
    adapter.replies |= {
        "024000": "7E8074240000000000100\r\r>",
        "026000": "7E8074260000000000100\r\r>",
        "028000": "7E8074280000000000100\r\r>",
        "02A000": "7E80742A0000400000000\r\r>",  # A6
    }
    read(adapter, tmp_path)
    assert "02A000" in adapter.received and "02A600" not in adapter.received


@pytest.mark.parametrize(
    "reply", ["7E80541018207\r\r>", f"{frame('4101820FEB42')}\r{frame('4101000FEB42')}\r\r>"]
)
def test_strange_status(adapter: FakeAdapter, tmp_path: Path, reply: str) -> None:
    adapter.replies["0101"] = reply
    status = read(adapter, tmp_path).status
    assert isinstance(status, dict) and isinstance(status["7E8"], Garbled)


# What is shown


def test_shown_in_norwegian() -> None:
    translate = Translator("nb")
    details = Details(
        {"7E8": Value(STATUS)},
        {"7E8": Value(FreezeFrame("P0401", {5: Value(b"\x7e"), 0x42: Value(b"\x37\x14"),
                                           0x7A: Value(b"\1")}))},
    )  # fmt: skip
    text = "\n".join(describe_tests(details, translate))
    assert "varsellampe er tent (7E8)" in text and "Partikkelfilter: ikke fullført" in text
    assert "7A" in "\n".join(describe_frames(details, translate))
    assert frame_rows(details, translate) == [
        ("Kjølevæske, temperatur", "86 °C", "7E8"),
        ("Spenning ved styreenheten", "14,1 V", "7E8"),
    ]


@pytest.mark.parametrize(
    "status", [NoAnswer(), NotSupported(), {"7E8": Garbled("")}, NotRecorded("")]
)
def test_an_unknown_warning_light_is_never_off(status: object) -> None:
    details = Details(status)  # type: ignore[arg-type]
    for shown in (
        describe_tests(details, Translator("nb")),
        describe_tests(None, Translator("nb")),
    ):
        assert load_texts("nb")["light.off"] not in shown
