"""Connection over TCP, used with the emulator."""

from typing import override

import serial

from motordoktor.connection.base import Connection, ConnectionLostError
from motordoktor.connection.log import CommunicationLog

READ_WAIT = 0.05  # seconds. Decides how quickly a request can be cancelled


class TcpConnection(Connection):
    def __init__(self, host: str, port: int, log: CommunicationLog) -> None:
        super().__init__(log)
        try:
            self._port = serial.serial_for_url(f"socket://{host}:{port}", timeout=READ_WAIT)
        except (serial.SerialException, OSError, ValueError) as error:
            raise ConnectionLostError(str(error)) from error

    @override
    def close(self) -> None:
        self._port.close()

    @override
    def _write(self, data: bytes) -> None:
        try:
            self._port.write(data)
        except (serial.SerialException, OSError) as error:
            raise ConnectionLostError(str(error)) from error

    @override
    def _read(self) -> bytes:
        data = b""
        try:
            # Only the first byte is waited for. Asking for more would delay every reply.
            data = self._port.read(1)
            while data and self._port.in_waiting and len(data) < 4096:
                data += self._port.read(1)
        except (serial.SerialException, OSError) as error:
            # Keep and log what arrived before the connection was lost. The next read fails.
            if not data:
                raise ConnectionLostError(str(error)) from error
        return bytes(data)
