"""What every connection has in common. Logging happens here, so nothing can avoid it."""

from abc import ABC, abstractmethod
from typing import final

from motordoktor.connection.log import CommunicationLog
from motordoktor.safety.gate import ApprovedCommand


class ConnectionLostError(Exception):
    """The connection could not be opened, or stopped working."""


class Connection(ABC):
    def __init__(self, log: CommunicationLog) -> None:
        self.log = log

    @final
    def send(self, command: ApprovedCommand) -> None:
        if not isinstance(command, ApprovedCommand):
            raise TypeError("Only an ApprovedCommand can be sent")
        data = command.text.encode("ascii") + b"\r"
        self.log.data("tx", data)  # first, so that nothing is sent if logging fails
        self._write(data)

    @final
    def receive(self) -> bytes:
        """Return what has arrived, or nothing after a short wait."""
        data = self._read()
        if data:
            self.log.data("rx", data)
        return data

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def _write(self, data: bytes) -> None: ...

    @abstractmethod
    def _read(self) -> bytes: ...
