import pytest

from motordoktor.adapter.elm327 import parse_reply
from motordoktor.diagnostics.codes import CodesByUnit, decode_codes, format_code
from motordoktor.diagnostics.results import Garbled, NoAnswer, NotSupported, Value


def decode(text: str, protocol: str = "6") -> CodesByUnit:
    return decode_codes(parse_reply(text.split("\n"), protocol), 3)


@pytest.mark.parametrize(
    ("number", "code"),
    [  # P0133, U1016 and P1131 are the examples in the ELM327 data sheet
        (0x0133, "P0133"), (0xD016, "U1016"), (0x1131, "P1131"), (0x2002, "P2002"),
        (0x3FFF, "P3FFF"), (0x4123, "C0123"), (0x8001, "B0001"), (0xC100, "U0100"),
    ],
)  # fmt: skip
def test_code_format(number: int, code: str) -> None:
    assert format_code(number >> 8, number & 0xFF) == code


@pytest.mark.parametrize(
    ("text", "protocol", "expected"),
    [
        ("7E8024300", "6", {"7E8": ()}),
        ("7E8 02 43 00 AA AA AA AA AA", "6", {"7E8": ()}),
        ("7E80443010133", "6", {"7E8": ("P0133",)}),
        ("7E8 10 08 43 03 01 43 01 96\n7E8 21 02 34 00 00 00 00 00", "6",
         {"7E8": ("P0143", "P0196", "P0234")}),
        ("7E8024300\n7E90443010700", "6", {"7E8": (), "7E9": ("P0700",)}),
        # Two control units at the same time
        ("7E8 10 08 43 03 01 43 01 96\n7E9 10 08 43 03 07 00 07 01\n"
         "7E9 21 07 02 00 00 00 00 00\n7E8 21 02 34 00 00 00 00 00", "6",
         {"7E8": ("P0143", "P0196", "P0234"), "7E9": ("P0700", "P0701", "P0702")}),
        ("18DAF1100443010133", "7", {"10": ("P0133",)}),
        ("486B10430133000000000A", "3", {"10": ("P0133",)}),
        ("486B10430000000000000A", "3", {"10": ()}),
        ("486B1043013301340135AA\n486B1043C10000000000BB", "3",
         {"10": ("P0133", "P0134", "P0135", "U0100")}),
        # "Please wait", followed by the answer
        ("7E8037F0378\n7E80443010133", "6", {"7E8": ("P0133",)}),
    ],
)  # fmt: skip
def test_codes(text: str, protocol: str, expected: dict[str, tuple[str, ...]]) -> None:
    assert decode(text, protocol) == {unit: Value(codes) for unit, codes in expected.items()}


def test_more_than_sixteen_frames() -> None:
    codes = [0x0100 + n for n in range(60)]
    data = bytes([0x43, 60]) + b"".join(code.to_bytes(2) for code in codes)
    lines = [f"7E8 10 {len(data):02X} {data[:6].hex(' ')}"]
    for number, start in enumerate(range(6, len(data), 7), 1):
        lines.append(f"7E8 2{number % 16:X} {data[start : start + 7].ljust(7, bytes(1)).hex(' ')}")
    assert len(lines) > 17
    assert decode("\n".join(lines)) == {"7E8": Value(tuple(f"P{code:04X}" for code in codes))}


@pytest.mark.parametrize(
    "text",
    [
        "7E8 10 08 43 03 01 43 01 96",  # the rest is missing
        "7E8 21 02 34 00 00 00 00 00",  # the start is missing
        "7E8 10 08 43 03 01 43 01 96\n7E8 22 02 34 00 00 00 00 00",  # wrong order
        "7E8 10 08 43 03 01 43 01 96\n7E8024300",
        "7E80443020133",  # says two codes, has one
        "7E80643010133",  # says six bytes, has four
        "7E8014300",  # no number of codes
        "7E80443010000",  # an empty code
        "7E80441000133",  # the answer to something else
        "7E8004300",
        "7E8 30 00 00",
        "7E8",
        "7E80443010133 <RX ERROR",
        "7E804430101",
        "7E8 04 43 01 01 3",
        "CAN ERROR",
    ],
)
def test_damaged_reply_is_never_no_codes(text: str) -> None:
    result = decode(text)
    assert result
    assert all(isinstance(value, Garbled) for value in result.values())


def test_damaged_line_does_not_hide_other_units() -> None:
    result = decode("7E80443010133\n7E9 10 08 43 03 01 43 01 96\nxyz")
    assert result["7E8"] == Value(("P0133",))
    assert isinstance(result["7E9"], Garbled)
    assert isinstance(result[""], Garbled)


@pytest.mark.parametrize("text", ["48 6B 10 43 01 33 0A", "48 6B 10", "48"])
def test_damaged_reply_in_older_protocol(text: str) -> None:
    assert all(isinstance(value, Garbled) for value in decode(text, "3").values())


def test_refusals() -> None:
    assert decode("7E8037F0311") == {"7E8": NotSupported()}
    assert isinstance(decode("7E8037F0322")["7E8"], NoAnswer)
    assert isinstance(decode("7E8037F0378")["7E8"], NoAnswer)
