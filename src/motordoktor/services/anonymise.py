"""Removes the VIN and everything else that can identify someone from a communication log.

What the car sent is changed in place, so the result can be replayed like the original. It is done
in three steps, and the last one stops everything if the first two missed something:

1. Answers that contain a VIN are overwritten line by line, following how the line is built. A
   line that is not built as expected, for example because it is damaged, is overwritten whole.
2. Every piece of what was overwritten is looked for in everything else, plain or coded. Other
   answers are overwritten there, and an event that contains a piece loses its whole text.
3. The result is searched again.

Only known kinds of records and fields are kept. A kind that is added to the log later is left out
until someone has decided here that it is safe.
"""

import re
from collections.abc import Iterable, Iterator
from pathlib import Path

from motordoktor.adapter.elm327 import PROGRESS, parse_reply
from motordoktor.connection.recording import Record, Recording

# Uses only letters that a VIN can have, and has no digits, so that a real VIN never looks like it
MADE_UP_VIN = "MADEUPCARNUMBERXX"
REMOVED = "[removed]"

HEADER_FIELDS = ("log_format", "program", "started", "system")
EVENT_FIELDS = {
    "adapter": "identity",
    "speed": "baud",
    "not accepted": "settings",
    "program error": "where",  # but not the error itself, which could quote anything
    "protocol": "number",
    "blocked": "text",
    "user action": "detail",
    "result": "detail",
    "connecting failed": "detail",
    "disconnected": "detail",
    "closed": "detail",
    "car check": "detail",
    "history": "detail",
}
# These events only ever say one of a few things. Anything else is removed
FIXED_DETAILS = {
    "car check": re.compile("same|different|unknown"),
    "history": re.compile("saved|not saved: [a-z_]+"),
}
# What the user writes about a car is never logged: name, registration number, notes and so on
USER_ACTIONS = frozenset({"read stored codes", "read codes"})

# Vehicle information (service 09) that is the same for every car of the same kind: supported
# values, message counts, calibration, use of the self-tests and names of control units.
# Everything else is removed, such as the VIN (02) and the engine's serial number (0D).
IMPERSONAL = frozenset(f"{number:02X}" for number in (0, 1, 3, 4, 5, 6, 7, 8, 9, 10, 11))

CAN_LINE = re.compile(r"(?P<header>7E[89A-F]|18DAF1..)(?P<kind>[023]|1(?=0))(?P<low>.)(?P<data>.*)")
FIRST_LINE = re.compile(r"(?P<header>7E[89A-F]|18DAF1..)10")
NEXT_LINE = r"(?:7E[89A-F]|18DAF1..)2[0-9A-F]+"
OLDER_LINE = re.compile(r"(?P<header>4[18]6B..|[8C].F1..)(?P<data>.*)")
PERSONAL_ANSWER = re.compile(
    rf"(?:(?:7E[89A-F]|18DAF1..)(?:0.|1...)|(?:4[18]6B|[8C].F1)..)49(?!{'|'.join(IMPERSONAL)})"
)
ADAPTER_MESSAGE = re.compile(
    r"(NO DATA|UNABLE TO CONNECT|STOPPED|OK|\?|BUFFER FULL|ERR\d\d|ELM327 v\d\.\d\w?"
    r"|(CAN|BUS|FB|DATA|<DATA|<RX) ERROR|BUS BUSY|FC RX TIMEOUT|OUT OF MEMORY"
    r"|UART RX OVERFLOW|LV RESET|LP ALERT|ACT ALERT|ERROR)"
)
LINE_ERROR = re.compile(r"\s*<(DATA|RX) ERROR$")

PIECE = 4  # characters. The older protocols send the VIN in pieces of four
LONG_PIECE = 8
ROUNDS = 5  # what is written may, together with what is next to it, look like another piece
VIN_CHARACTER = r"[A-HJ-NPR-Z0-9]"
# A real VIN has both digits and letters that are not hexadecimal. Coded bytes do not
PLAIN_VIN = re.compile(rf"(?=[0-9A-F]*[G-Z])(?=[A-Z]*[0-9]){VIN_CHARACTER}{{17}}")
CODED_LINE = re.compile(r"7E[89A-F]|18DAF1|4[18]6B")  # no VIN starts like this
CODED_VIN = re.compile(r"(?=((?:3[0-9]|4[1-8A-E]|5[02-9A]){17}))")

SEPARATOR = re.compile(r"\\x00|\\x|0x|\\[rnt0]|[^0-9A-Za-z]", re.IGNORECASE)
BYTE_ESCAPE = re.compile(r"\\x[0-9a-fA-F]{2}|\\[rnt]")
FAULT_CODE = re.compile(r"\b[PCBU][0-3][0-9A-F]{3}\b")
FOLDER = re.compile(r"(?:/home|/Users|/media|/run/media|/mnt)/[^'\"\n]*")
ADDRESS = re.compile(r"socket://\S+|\b\d{1,3}(?:\.\d{1,3}){3}\b(?::\d+)?")


class NotAnonymousError(Exception):
    """Something was left that could be a VIN. The result must not be used."""


def anonymise(recording: Recording) -> list[Record]:
    """Return the log's records, starting with the header."""
    header = {name: recording.header[name] for name in HEADER_FIELDS if name in recording.header}
    # An address may show whose network it was. Only the kind of connection is kept
    header["connection"] = " ".join(
        word
        for word in recording.connection.split()
        if word in ("demo", "tcp", "serial", "replay", "of")
    )
    kept = [_known_fields(record) for record in recording.records]
    pieces = _Pieces()

    answers = _Answers(kept)
    answers.overwrite_personal(pieces)
    texts = [record for record in [header, *kept] if record.get("dir") != "rx"]
    for _, text in _strings(texts):
        pieces.learn_vins_in(text)
    answers.overwrite(pieces)
    for record in texts:
        for name, text in _strings([record]):
            is_safe = not pieces.are_in_text(text) and not _has_vin(text)
            record[name] = _without_places(text) if is_safe else REMOVED
    answers.store()

    if pieces.are_in_answers(answers.text) or any(
        pieces.are_in_text(text) or _has_vin(text) for _, text in _strings(texts)
    ):
        raise NotAnonymousError
    return [header, *kept]


def _known_fields(record: Record) -> Record:
    if "dir" in record:
        return {"t": record["t"], "dir": record["dir"], "text": record["text"]}
    field = EVENT_FIELDS.get(str(record["event"]))
    if field is None:
        return {"t": record["t"], "event": REMOVED}
    value = str(record.get(field, ""))
    if record["event"] == "user action" and value not in USER_ACTIONS:
        value = REMOVED
    fixed = FIXED_DETAILS.get(record["event"])
    if fixed and not fixed.fullmatch(value):
        value = REMOVED
    return {"t": record["t"], "event": record["event"], field: value}


def _strings(records: Iterable[Record]) -> Iterator[tuple[str, str]]:
    for record in records:
        for name, value in list(record.items()):
            if isinstance(value, str) and name not in ("dir", "event", "started"):
                yield name, value


def _without_places(text: str) -> str:
    text = text.replace(str(Path.home()), "~")
    return ADDRESS.sub(REMOVED, FOLDER.sub(REMOVED, text))


class _View:
    """Text without separators, and where each remaining character was."""

    def __init__(self, text: str, separator: re.Pattern[str] = SEPARATOR) -> None:
        self.positions: list[int] = []
        start = 0
        for match in separator.finditer(text):
            self.positions += range(start, match.start())
            start = match.end()
        self.positions += range(start, len(text))
        self.text = "".join(text[position] for position in self.positions).upper()

    def find(self, pieces: dict[str, str]) -> Iterator[tuple[int, str]]:
        """Yield the position in the original text, and the new character."""
        for piece, replacement in pieces.items():
            start = self.text.find(piece)
            while start != -1:
                for offset, character in enumerate(replacement):
                    yield self.positions[start + offset], character
                start = self.text.find(piece, start + 1)


NOTHING = re.compile(r"(?!)")


class _Pieces:
    """Every piece of the text that must not be left, and what to write instead."""

    def __init__(self) -> None:
        self._plain: dict[str, str] = {}
        self._long: dict[str, str] = {}
        self._coded: dict[str, str] = {}

    def learn(self, secret: bytes, *, is_exact: bool = True) -> None:
        """An uncertain secret is only looked for in coded form, where a mistake does no harm."""
        # Other bytes are fill, frame numbers and so on
        for match in re.finditer(rb"[A-Z0-9]{4,}", secret):
            text = match.group().decode("ascii")
            instead = (MADE_UP_VIN * (len(text) // len(MADE_UP_VIN) + 1))[: len(text)]
            for start in range(len(text) - PIECE + 1):
                end = start + PIECE
                piece, new = text[start:end], instead[start:end]
                # The same character four times is fill, and says nothing about the car
                if len(set(piece)) == 1 or piece in MADE_UP_VIN * 2:
                    continue
                self._coded.setdefault(piece.encode().hex().upper(), new.encode().hex().upper())
                if not is_exact:
                    continue
                self._plain.setdefault(piece, new)
                if start + LONG_PIECE <= len(text):
                    end = start + LONG_PIECE
                    self._long.setdefault(text[start:end], instead[start:end])

    def learn_vins_in(self, text: str) -> None:
        for vin in _find_vins(text):
            self.learn(vin)

    def _in_text(self, text: str) -> Iterator[tuple[int, str]]:
        yield from _View(text).find(self._coded)
        yield from _View(text).find(self._long)
        # A fault code such as P0133 may have the same digits as the VIN
        hidden = FAULT_CODE.sub(lambda match: "\0" * len(match.group()), text)
        yield from _View(hidden, NOTHING).find(self._plain)

    def in_answers(self, text: str) -> Iterator[tuple[int, str]]:
        """Short plain pieces are not looked for, since four digits may be anything here."""
        view = _View(text)
        yield from view.find(self._coded)
        yield from view.find(self._long)

    def are_in_text(self, text: str) -> bool:
        return any(True for _ in self._in_text(text))

    def are_in_answers(self, text: str) -> bool:
        return any(True for _ in self.in_answers(text)) or _has_vin(text)


def _find_vins(text: str) -> Iterator[bytes]:
    # Escaped bytes, as in "\x01", must not hide the start of what follows
    plain = BYTE_ESCAPE.sub(lambda match: " " * len(match.group()), text).upper()
    for run in re.findall(r"[A-Z0-9]{17,}", plain):
        if CODED_LINE.match(run):  # with noise in it, so it is no longer only hexadecimal
            continue
        for start in range(len(run) - 16):
            if PLAIN_VIN.fullmatch(candidate := run[start : start + 17]):
                yield candidate.encode("ascii")
    for match in CODED_VIN.finditer(_View(text).text):
        vin = bytes.fromhex(match.group(1))
        if _is_mixed(vin):
            yield vin


def _has_vin(text: str) -> bool:
    return any(True for _ in _find_vins(text))


def _is_mixed(characters: bytes) -> bool:
    text = characters.decode("latin-1")
    return re.search("[0-9]", text) is not None and re.search("[A-Z]", text) is not None


class _Answers:
    """Everything the adapter sent, as one text. It arrives in parts split at any position."""

    def __init__(self, records: list[Record]) -> None:
        self._records = [record for record in records if record.get("dir") == "rx"]
        self._characters = [c for record in self._records for c in record["text"]]
        # Some chips add NULL bytes by mistake. They are kept, but not looked at
        self._used = [i for i, c in enumerate(self._characters) if c != "\0"]
        self._exchanges: list[tuple[str, int]] = [("", 0)]  # the command, and where answers start
        used = 0
        for record in records:
            if record.get("dir") == "tx":
                self._exchanges.append((record["text"].strip().upper(), used))
            elif record.get("dir") == "rx":
                used += len(record["text"].replace("\0", ""))

    @property
    def text(self) -> str:
        return "".join(self._characters[position] for position in self._used)

    def _replace(self, start: int, new: str) -> None:
        for position, character in zip(self._used[start : start + len(new)], new, strict=True):
            self._characters[position] = character

    def store(self) -> None:
        start = 0
        for record in self._records:
            end = start + len(record["text"])
            record["text"] = "".join(self._characters[start:end])
            start = end

    def overwrite(self, pieces: _Pieces) -> None:
        for _ in range(ROUNDS):
            found = list(pieces.in_answers(self.text))
            for position, character in found:
                self._replace(position, character)
            if not found:
                break

    def overwrite_personal(self, pieces: _Pieces) -> None:
        text = self.text
        ends = [start for _, start in self._exchanges[1:]] + [len(text)]
        for (command, start), end in zip(self._exchanges, ends, strict=True):
            lines = [
                (start + match.start(), match.group())
                for match in re.finditer(r"[^\r\n>]+", text[start:end])
            ]
            self._overwrite_exchange(command, lines, pieces)

    def _overwrite_exchange(
        self, command: str, lines: list[tuple[int, str]], pieces: _Pieces
    ) -> None:
        is_personal = bool(re.fullmatch("09..", command)) and command[2:] not in IMPERSONAL
        digits = [re.sub(r"\s", "", PROGRESS.sub("", line)).upper() for _, line in lines]
        is_personal |= any(PERSONAL_ANSWER.match(text) for text in digits)
        # Before the first command, and while the adapter is set up, only leftovers from an
        # earlier use can look like an answer from a car.
        leftovers = re.compile("[0-9A-F]{6,}")
        if not is_personal and command and not command.startswith("AT"):
            # The next lines of a message whose first line is missing may also be leftovers.
            # They cannot be read in any case.
            started = {match["header"] for text in digits if (match := FIRST_LINE.match(text))}
            leftovers = re.compile(rf"(?!{'|'.join(started) or '$'}){NEXT_LINE}")
            for protocol in "6", "7":  # with 11 and 29 bits. Older messages are too short
                for message in parse_reply(digits, protocol).messages:
                    if len(message.data) >= len(MADE_UP_VIN):
                        pieces.learn_vins_in(message.data.hex())

        by_unit: dict[str, bytes] = {}
        plain: list[bytes] = []
        everything = ""
        for (position, line), short in zip(lines, digits, strict=True):
            if short == command or (not is_personal and not leftovers.fullmatch(short)):
                continue  # the echo, or something that says nothing about the car
            if progress := PROGRESS.match(line):
                position += progress.end()
                line = line[progress.end() :]
            if error := LINE_ERROR.search(line):
                line = line[: error.start()]
            if not line or ADAPTER_MESSAGE.fullmatch(line.strip()):
                continue
            short = re.sub(r"\s", "", line).upper()
            unit, vin, new = _overwritten(short)
            everything += re.sub("[^0-9A-Z]", "", short)
            by_unit[unit] = by_unit.get(unit, b"") + _bytes(vin)
            # Text that is not coded. One letter alone is only noise in a coded line
            runs = re.findall("[0-9A-Z]+", short)
            plain += [run.encode() for run in runs if len(re.findall("[G-Z]", run)) > 1]
            characters = iter(new)
            self._replace(position, "".join(c if c.isspace() else next(characters) for c in line))
        for secret in [*by_unit.values(), *plain]:  # the whole VIN first
            pieces.learn(secret)
        # A lost or added digit moves the rest of the line by half a byte, and a lost or added
        # line break joins or splits a line. An event may quote it.
        for run in re.findall("[0-9A-F]+", everything):
            pieces.learn(_bytes(run), is_exact=False)
            pieces.learn(_bytes(run[1:]), is_exact=False)


def _overwritten(line: str) -> tuple[str, str, str]:
    """Return the control unit, the part of the VIN, and a new line of the same length."""
    is_hex = re.fullmatch("[0-9A-F]+", line) is not None
    if is_hex and (match := CAN_LINE.fullmatch(line)):
        kind, low, data = match["kind"], int(match["low"], 16), match["data"]
        if kind == "1":
            kept, data = line[: match.start("data") + 2], data[2:]
            new = _new_start(data)
        else:
            kept = line[: match.start("data")]
            new = _new_start(data) if kind == "0" else ""
            if kind == "2" and low:
                first = 3 + 7 * (low - 1)  # the first line has three characters of the VIN
                new = MADE_UP_VIN[first : first + 7].encode().hex().upper()
        return match["header"], data, (kept + new.ljust(len(line), "0"))[: len(line)]
    if is_hex and (match := OLDER_LINE.fullmatch(line)):
        kept, data = match["header"], match["data"]
        new = _new_start(data)
        number = data[4:6]
        if data.startswith("49") and "01" <= number <= "05":
            # Five lines of four, with three zeros in front. The checksum at the end says
            # something about the VIN too, so it becomes zero.
            part = (b"\0\0\0" + MADE_UP_VIN.encode())[4 * (int(number) - 1) :][:4]
            new = data[:6] + part.hex().upper()
        return match["header"], data[6:14], (kept + new.ljust(len(line), "0"))[: len(line)]
    # Digits stay digits and noise stays noise, so that the line is still read the same way
    new = "".join("0" if c in "0123456789ABCDEF" else "?" for c in line)
    return "", "", new


def _new_start(data: str) -> str:
    """The start of a message: a refusal, or what is in front of the VIN."""
    if data.startswith("7F09"):
        return data[:6]
    if data.startswith("49"):
        return data[:4] + "01" + MADE_UP_VIN.encode().hex().upper()
    return ""


def _bytes(digits: str) -> bytes:
    """Nothing if there is anything else than digits."""
    if not re.fullmatch("[0-9A-F]*", digits):
        return b""
    return bytes.fromhex(digits[: len(digits) // 2 * 2])
