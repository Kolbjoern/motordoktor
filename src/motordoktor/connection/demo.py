"""A made-up car, built into the program. Everything above the connection runs unchanged."""

import time
from typing import override

from motordoktor.connection.base import Connection, ConnectionLostError
from motordoktor.connection.log import CommunicationLog

READ_WAIT = 0.05  # seconds, the same as for a real connection

# Written by hand, not recorded from a car. The first control unit needs two frames for its three
# codes (P0401, P2463 and P0671), and the second has one (U0100).
REPLIES = {
    "ATZ": "ELM327 v1.5",
    "ATDPN": "A6",
    "0100": "7E8064100BE3FA81300",
    "03": "7E81008430304012463\r7E9044301C100000000\r7E82106710000000000",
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
