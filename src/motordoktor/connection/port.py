"""Connections that use pyserial: a USB adapter, or the emulator over TCP."""

import errno
from typing import override

import serial

from motordoktor.connection.base import Connection, ConnectionLostError
from motordoktor.connection.log import CommunicationLog

READ_WAIT = 0.05  # seconds. Decides how quickly a request can be cancelled
WRITE_WAIT = 2.0

# OBDLink's USB adapters start at 115200 (OBDLink FRPM, "Communicating with the OBDLink"), and the
# ELM327 at 38400 or 9600 (ELM327DSL, "Communicating with the ELM327"). Others vary.
SPEEDS = (115200, 38400, 9600, 230400, 57600)


class PortConnection(Connection):
    _port: serial.Serial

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


class TcpConnection(PortConnection):
    def __init__(self, host: str, port: int, log: CommunicationLog) -> None:
        super().__init__(log)
        try:
            self._port = serial.serial_for_url(f"socket://{host}:{port}", timeout=READ_WAIT)
        except (serial.SerialException, OSError, ValueError) as error:
            raise ConnectionLostError(str(error)) from error


class UsbConnection(PortConnection):
    def __init__(self, device: str, last_speed: int, log: CommunicationLog) -> None:
        """The speed that worked last time is tried first."""
        super().__init__(log)
        first = (last_speed,) if last_speed in SPEEDS else ()
        self.speeds = first + tuple(speed for speed in SPEEDS if speed != last_speed)
        try:
            self._port = serial.Serial(
                device,
                self.speeds[0],
                timeout=READ_WAIT,
                write_timeout=WRITE_WAIT,
                exclusive=True,  # two programs on one adapter would mix up the replies
            )
        except (serial.SerialException, OSError, ValueError) as error:
            number = getattr(error, "errno", None)
            is_locked = "exclusively lock" in str(error)  # pyserial gives no number for this
            reason = ""
            if number in (errno.EACCES, errno.EPERM):
                reason = "access"
            elif number == errno.EBUSY or is_locked:
                reason = "busy"
            raise ConnectionLostError(str(error), reason) from error

    @override
    def _use_speed(self, speed: int) -> None:
        try:
            self._port.baudrate = speed
        except Exception as error:  # an unplugged adapter gives different errors on each system
            raise ConnectionLostError(str(error)) from error
