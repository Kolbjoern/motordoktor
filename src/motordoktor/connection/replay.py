"""Answers with what a car answered earlier. Everything above the connection runs unchanged.

Nothing in the recording is ever sent. The program asks its own questions, through the safety
gate, and gets the recorded answer to the same question.
"""

import time
from collections import deque
from dataclasses import dataclass, field
from typing import override

from motordoktor.connection.base import Connection, ConnectionLostError, NoRecordedAnswerError
from motordoktor.connection.log import CommunicationLog
from motordoktor.connection.recording import Recording

READ_WAIT = 0.05  # seconds, the same as for a real connection


@dataclass
class _Answer:
    """What happened after one command. Times are seconds since the command was sent."""

    sent_at: float
    parts: deque[tuple[float, bytes]] = field(default_factory=deque)
    lost: tuple[float, str] | None = None  # the connection was lost, and why
    next_at: float | None = None  # when the program gave up waiting, and went on


class ReplayConnection(Connection):
    def __init__(self, recording: Recording, original_speed: bool, log: CommunicationLog) -> None:
        super().__init__(log)
        self._original_speed = original_speed
        self._is_open = True
        self._has_asked = False
        self._since = time.monotonic()
        self._answers: dict[str, deque[_Answer]] = {}
        # What arrived before the first command
        self._current = latest = _Answer(0.0)
        self.speeds = tuple(
            int(record["baud"])
            for record in recording.records
            if record.get("event") == "speed" and str(record.get("baud")).isdecimal()
        )
        for record in recording.records:
            passed = record["t"] - latest.sent_at
            if record.get("dir") == "tx":
                latest.next_at = passed
                latest = _Answer(record["t"])
                self._answers.setdefault(record["text"], deque()).append(latest)
            elif record.get("dir") == "rx":
                latest.parts.append((passed, record["text"].encode("latin-1")))
            elif record["event"] == "disconnected":
                latest.lost = (passed, str(record.get("detail", "")))

    @override
    def close(self) -> None:
        self._is_open = False

    @override
    def _write(self, data: bytes) -> None:
        self._check_open()
        answers = self._answers.get(data.decode("ascii"))
        if not answers:
            raise NoRecordedAnswerError(data.decode("ascii").removesuffix("\r"))
        self._current = answers.popleft()
        self._has_asked = True
        self.is_silent = False
        self._since = time.monotonic()

    @override
    def _read(self) -> bytes:
        self._check_open()
        if self._current.parts:
            after, data = self._current.parts[0]
            if not self._wait_until(after):
                return b""
            self._current.parts.popleft()
            return data
        if self._current.lost:
            after, reason = self._current.lost
            if self._wait_until(after):
                raise ConnectionLostError(reason)
            return b""
        if self._current.next_at is not None:
            self.is_silent = self._wait_until(self._current.next_at)
            return b""
        if self._has_asked:  # only asked for more when the answer is not complete
            raise ConnectionLostError("The recording ends here")
        return b""

    def _wait_until(self, after: float) -> bool:
        """Wait a little. Returns whether it is time, which it always is at full speed."""
        if not self._original_speed:
            return True
        remaining = self._since + after - time.monotonic()
        if remaining > 0:
            time.sleep(min(remaining, READ_WAIT))
        return remaining <= READ_WAIT

    def _check_open(self) -> None:
        if not self._is_open:
            raise ConnectionLostError("The replay is closed")
