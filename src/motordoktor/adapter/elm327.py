"""Talks to ELM327-compatible adapters.

Based on the ELM327 data sheet (ELM327DSL): "Communicating with the ELM327", "AT Command
Descriptions", "Multiline Responses" and "Error Messages and Alerts".
"""

import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from motordoktor.connection.base import Connection, ConnectionLostError
from motordoktor.diagnostics.results import Failure, Garbled, NoAnswer
from motordoktor.safety.gate import ApprovedCommand, BlockedCommandError

PROMPT = b">"
MAX_REPLY = 64 * 1024

SETUP = ("ATE0", "ATL0", "ATS0", "ATM0", "ATH1", "ATSP0")
RESET_TIMEOUT = 5.0
SETTING_TIMEOUT = 3.0
REQUEST_TIMEOUT = 10.0
SEARCH_TIMEOUT = 40.0  # trying every protocol, including the slow older ones

# Progress messages, which may be on the same line as what follows them
PROGRESS = re.compile(r"^(SEARCHING\.*|BUS INIT:\s*\.*\s*(OK)?)\s*")
CAR_SILENT = ("NO DATA", "UNABLE TO CONNECT")
# After these, the adapter has lost its settings or is about to turn off
ADAPTER_RESTARTED = ("LV RESET", "ERR94", "LP ALERT", "ACT ALERT")

CAN_11_BIT = frozenset("68")
CAN_29_BIT = frozenset("79")
OLDER_PROTOCOLS = frozenset("12345")


class AdapterError(ConnectionLostError):
    """The adapter does not behave as expected, and the connection must be opened again."""


class CancelledError(Exception):
    """The user disconnected while waiting."""


@dataclass(frozen=True, slots=True)
class Message:
    """One complete message from one control unit, without headers and checksums."""

    unit: str
    data: bytes


@dataclass(frozen=True, slots=True)
class Reply:
    """What the car answered. Units with a damaged message are listed separately."""

    messages: tuple[Message, ...]
    damaged: dict[str, str]  # unit, and what was wrong. The unit is "" if unknown
    is_can: bool


class Elm327:
    def __init__(self, connection: Connection, is_cancelled: Callable[[], bool]) -> None:
        self._connection = connection
        self._is_cancelled = is_cancelled
        self.protocol = ""

    def set_up(self) -> str:
        """Reset the adapter and prepare it. Returns the name it reports."""
        while self._connection.receive():  # leftovers from earlier use
            self._check_cancelled()
        identity = " ".join(self._exchange("ATZ", RESET_TIMEOUT))
        if not identity:
            raise AdapterError("No identification from the adapter")
        for setting in SETUP:
            lines = self._exchange(setting, SETTING_TIMEOUT)
            if lines != ["OK"]:
                raise AdapterError(f"The adapter did not accept {setting}: {lines}")
        self._connection.log.event("adapter", identity=identity)
        return identity

    def find_car(self) -> Failure | None:
        """Let the adapter find the car's protocol. Returns None when it is found."""
        # The answer itself is not used until step 0.5, but it must come from a car.
        lines = self._exchange("0100", SEARCH_TIMEOUT)
        if failure := _find_failure(lines):
            return failure
        protocol = "".join(self._exchange("ATDPN", SETTING_TIMEOUT)).removeprefix("A")
        if protocol not in CAN_11_BIT | CAN_29_BIT | OLDER_PROTOCOLS or not protocol:
            return Garbled(f"Unknown protocol: {protocol!r}")
        reply = parse_reply(lines, protocol)
        if not any(message.data[:2] == b"\x41\x00" for message in reply.messages):
            return Garbled(f"Unexpected answer to 0100: {lines}")
        self.protocol = protocol
        self._connection.log.event("protocol", number=protocol)
        return None

    def request(self, text: str) -> Reply | Failure:
        """Send an OBD-II request to the car."""
        lines = self._exchange(text, REQUEST_TIMEOUT)
        return _find_failure(lines) or parse_reply(lines, self.protocol)

    def _exchange(self, text: str, timeout: float) -> list[str]:
        """Send a command and wait for the prompt, as the data sheet requires."""
        try:
            command = ApprovedCommand(text)
        except BlockedCommandError:
            self._connection.log.event("blocked", text=text)
            raise
        self._connection.send(command)
        deadline = time.monotonic() + timeout
        received = bytearray()
        while PROMPT not in received:
            self._check_cancelled()
            received += self._connection.receive()
            if time.monotonic() > deadline or len(received) > MAX_REPLY:
                # A late reply could be mistaken for the reply to the next request.
                raise AdapterError(f"The adapter did not finish its reply to {text}")
        lines = _split_lines(bytes(received), text)
        for line in lines:
            if any(message in line for message in ADAPTER_RESTARTED):
                raise AdapterError(line)
        return lines

    def _check_cancelled(self) -> None:
        if self._is_cancelled():
            raise CancelledError


def _split_lines(received: bytes, command: str) -> list[str]:
    # The data sheet says to ignore NULL bytes, which some chips add by mistake.
    text = received.replace(b"\0", b"").partition(PROMPT)[0].decode("ascii", errors="replace")
    lines = (PROGRESS.sub("", line.strip()) for line in re.split(r"[\r\n]", text))
    return [line for line in lines if line and line != command]


def _find_failure(lines: list[str]) -> Failure | None:
    """Return why there is nothing to decode. Damaged lines are found when decoding."""
    if not lines:
        return NoAnswer("Empty reply")
    for line in lines:
        if any(message in line for message in CAR_SILENT):
            return NoAnswer(line)
    if not any(_is_hex(line) for line in lines):
        return Garbled(" / ".join(lines))
    return None


def _is_hex(line: str) -> bool:
    return re.fullmatch(r"[0-9A-Fa-f ]+", line) is not None


def parse_reply(lines: list[str], protocol: str) -> Reply:
    """Sort the lines by control unit, and put split messages together."""
    is_can = protocol not in OLDER_PROTOCOLS
    frames: dict[str, list[bytes]] = {}
    damaged: dict[str, str] = {}
    for line in lines:
        digits = line.replace(" ", "")
        # An 11-bit header has three digits. With a zero in front it can be read as two bytes.
        if protocol in CAN_11_BIT:
            digits = "0" + digits
        if not _is_hex(line) or len(digits) % 2:
            damaged[""] = line
            continue
        frame = bytes.fromhex(digits)
        if protocol in CAN_11_BIT:
            unit, content = frame[:2].hex().upper()[1:], frame[2:]
        elif protocol in CAN_29_BIT:
            unit, content = frame[3:4].hex().upper(), frame[4:]
        else:  # three header bytes, the last being the sender, and a checksum at the end
            unit, content = frame[2:3].hex().upper(), frame[3:-1]
        if not content:
            damaged[""] = line
            continue
        frames.setdefault(unit, []).append(content)

    messages: list[Message] = []
    for unit, contents in frames.items():
        if not is_can:
            messages += [Message(unit, content) for content in contents]
            continue
        try:
            messages += [Message(unit, data) for data in _join_can_frames(contents)]
        except ValueError as error:
            damaged[unit] = str(error)
    return Reply(tuple(messages), damaged, is_can)


def _join_can_frames(frames: list[bytes]) -> list[bytes]:
    """Put together the messages from one control unit (ISO 15765-2)."""
    messages: list[bytes] = []
    unfinished = b""
    length = 0
    expected = 0
    for frame in frames:
        kind, low = frame[0] >> 4, frame[0] & 0x0F
        if length and kind != 2:
            raise ValueError("Part of a message is missing")
        if kind == 0:  # the whole message
            if not 0 < low <= len(frame) - 1:
                raise ValueError("Wrong message length")
            messages.append(frame[1 : 1 + low])
        elif kind == 1:  # the first part, with the total length
            if len(frame) != 8:
                raise ValueError("Wrong frame length")
            length = low << 8 | frame[1]
            if length < 8:
                raise ValueError("Wrong message length")
            unfinished = frame[2:]
            expected = 1
        elif kind == 2:  # the next part
            if not length or low != expected % 16:
                raise ValueError("Part of a message is missing")
            unfinished += frame[1:]
            expected += 1
            if len(unfinished) >= length:
                messages.append(unfinished[:length])
                length = 0
            elif len(frame) != 8:
                raise ValueError("Wrong frame length")
        else:
            raise ValueError("Unknown frame type")
    if length:
        raise ValueError("Part of a message is missing")
    return messages
