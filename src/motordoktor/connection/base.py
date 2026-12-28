"""What every connection has in common. Logging happens here, so nothing can avoid it."""

from abc import ABC, abstractmethod
from typing import final

from motordoktor.connection.log import CommunicationLog
from motordoktor.safety.gate import ApprovedCommand


class ConnectionLostError(Exception):
    """The connection could not be opened, or stopped working.

    The reason is "access" or "busy" when the user can do something about it.
    """

    def __init__(self, detail: str = "", reason: str = "") -> None:
        super().__init__(detail)
        self.reason = reason


class NoRecordedAnswerError(Exception):
    """Only in a replay: the question is not in the recording, or was asked fewer times."""


class Connection(ABC):
    speeds: tuple[int, ...] = ()  # to be tried in this order. Empty if there is nothing to choose
    is_silent = False  # only in a replay: nothing more will come, so waiting is useless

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

    @final
    def use_speed(self, speed: int) -> None:
        self.log.event("speed", baud=str(speed))
        self._use_speed(speed)

    def _use_speed(self, speed: int) -> None:  # noqa: B027  only needed by some
        pass

    @abstractmethod
    def close(self) -> None: ...

    @abstractmethod
    def _write(self, data: bytes) -> None: ...

    @abstractmethod
    def _read(self) -> bytes: ...
