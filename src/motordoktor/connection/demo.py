"""A made-up car, built into the program. Everything above the connection runs unchanged."""

import time
from typing import override

from motordoktor.connection.base import Connection, ConnectionLostError
from motordoktor.connection.log import CommunicationLog

READ_WAIT = 0.05  # seconds, the same as for a real connection

# Made up, and with only letters, so that it is never taken for a real one
DEMO_VIN = "NXTAREALCARDEMXXX"


def _answer(unit: str, data: bytes) -> str:
    """Write a message the way the adapter shows it, split into frames if needed (ISO 15765-2)."""
    if len(data) < 8:
        return f"{unit}{len(data):02X}{data.hex().upper()}{'00' * (7 - len(data))}"
    lines = [f"{unit}1{len(data):03X}{data[:6].hex().upper()}"]
    for number, start in enumerate(range(6, len(data), 7), start=1):
        part = data[start : start + 7].ljust(7, b"\0")
        lines.append(f"{unit}2{number % 16:X}{part.hex().upper()}")
    return "\r".join(lines)


def _supported(service: int, first: int, *values: int) -> bytes:
    bits = sum(1 << (first + 32 - value) for value in values)
    return bytes([service + 0x40, first]) + bits.to_bytes(4)


def _frozen(first: int, *values: int) -> str:
    """The values in the freeze frame."""
    supported = _supported(2, first, *values)
    return _answer("7E8", supported[:2] + b"\0" + supported[2:])


# Written by hand, not recorded from a car. P0401, P2463, P0671 and P1351 are stored in the first
# control unit, and U0100 and U0FFF in the second. P1351 is one that each maker defines, and U0FFF
# has no meaning that the program knows. The first also has a pending code (P0299), a permanent one,
# and a freeze frame for P2463. The last value in it, 7A, is one that cannot be decoded.
REPLIES = {
    "ATZ": "ELM327 v1.5",
    "ATRV": "12.4V",
    "STDI": "?",
    "ATDPN": "A6",
    "0100": _answer("7E8", _supported(1, 0x00, 1, 4, 5, 0x0C, 0x0D, 0x0F, 0x10, 0x1C, 0x1F, 0x20))
    + "\r"
    + _answer("7E9", _supported(1, 0x00, 1, 0x0C, 0x0D)),
    "0120": _answer("7E8", _supported(1, 0x20, 0x21, 0x23, 0x2C, 0x2F, 0x30, 0x33, 0x40)),
    "0140": _answer("7E8", _supported(1, 0x40, 0x42, 0x46, 0x49, 0x60)),
    "0160": _answer("7E8", _supported(1, 0x60, 0x7A, 0x7C)),
    "0900": _answer("7E8", _supported(9, 0x00, 2, 4)),
    "0902": _answer("7E8", b"\x49\x02\x01" + DEMO_VIN.encode()),
    "0101": _answer("7E8", bytes.fromhex("4101 840FEB42"))
    + "\r"
    + _answer("7E9", bytes.fromhex("4101 02000000")),
    "020200": _answer("7E8", bytes.fromhex("420200 2463"))
    + "\r"
    + _answer("7E9", bytes.fromhex("420200 0000")),
    "020000": _frozen(0x00, 2, 4, 5, 0x0B, 0x0C, 0x0D, 0x0F, 0x10, 0x1F, 0x20),
    "022000": _frozen(0x20, 0x21, 0x23, 0x2C, 0x33, 0x40),
    "024000": _frozen(0x40, 0x42, 0x46, 0x60),
    "026000": _frozen(0x60, 0x7A),
    **{
        f"02{number}00": _answer("7E8", bytes.fromhex(f"42{number}00 {data}"))
        for number, data in {
            "04": "8C",
            "05": "7E",
            "0B": "96",
            "0C": "2328",
            "0D": "50",
            "0F": "3A",
            "10": "157C",
            "1F": "0708",
            "21": "0023",
            "23": "1770",
            "2C": "26",
            "33": "63",
            "42": "3714",
            "46": "2D",
            "7A": "01001E00000000",
        }.items()
    },
    "03": _answer("7E8", bytes.fromhex("4304 0401 2463 0671 1351"))
    + "\r"
    + _answer("7E9", bytes.fromhex("4302 C100 CFFF")),
    "07": _answer("7E8", bytes.fromhex("4701 0299")) + "\r" + _answer("7E9", b"\x47\0"),
    "0A": _answer("7E8", bytes.fromhex("4A01 0401")) + "\r" + _answer("7E9", b"\x4a\0"),
}


class DemoConnection(Connection):
    def __init__(self, log: CommunicationLog) -> None:
        super().__init__(log)
        self._waiting = b""
        self._is_open = True

    @override
    def close(self) -> None:
        self._is_open = False

    @override
    def _write(self, data: bytes) -> None:
        self._check_open()
        command = data.decode("ascii").removesuffix("\r")
        unknown = "OK" if command.startswith("AT") else "NO DATA"
        self._waiting += f"{REPLIES.get(command, unknown)}\r\r>".encode("ascii")

    @override
    def _read(self) -> bytes:
        self._check_open()
        if not self._waiting:
            time.sleep(READ_WAIT)
        data, self._waiting = self._waiting, b""
        return data

    def _check_open(self) -> None:
        if not self._is_open:
            raise ConnectionLostError("The demo connection is closed")
