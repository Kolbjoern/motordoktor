"""Reads communication logs, also when they are inside a problem report."""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from motordoktor.connection.log import FORMAT_VERSION

REPORT_VERSION = 1
REPLAY = "replay of "  # how the log of a replay describes its connection

type Record = dict[str, Any]


class RecordingError(Exception):
    """The file is not a log or a report that this version can read."""


@dataclass(frozen=True, slots=True)
class Recording:
    header: Record
    records: tuple[Record, ...]

    @property
    def connection(self) -> str:
        """What was connected: "demo", or "tcp" and the address. Marked if it was a replay."""
        return str(self.header.get("connection", ""))

    @property
    def program(self) -> str:
        return str(self.header.get("program", ""))

    @property
    def started(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.header["started"])
        except (KeyError, TypeError, ValueError):
            return None


def read_recording(path: Path) -> Recording:
    try:
        return parse_recording(path.read_text(encoding="utf-8"))
    except UnicodeDecodeError as error:
        raise RecordingError("not text") from error


def parse_recording(text: str) -> Recording:
    lines = text.split("\n")
    records: list[Record] = []
    for number, line in enumerate(lines, start=1):
        try:
            record = json.loads(line)
        except ValueError as error:
            if number == len(lines):  # empty, or cut off when the program or computer stopped
                break
            raise RecordingError(f"line {number} is not JSON") from error
        if not isinstance(record, dict):
            raise RecordingError(f"line {number} is not a record")
        records.append(record)
    if records and records[0].get("report_format") == REPORT_VERSION:
        del records[0]
    if not records or records[0].get("log_format") != FORMAT_VERSION:
        raise RecordingError("unknown format")
    header, *rest = records
    for record in rest:
        _check(record)
    return Recording(header, tuple(rest))


def _check(record: Record) -> None:
    if not isinstance(record.get("t"), int | float):
        raise RecordingError("a record has no time")
    if "event" in record:
        return
    text = record.get("text")
    if record.get("dir") not in ("tx", "rx") or not isinstance(text, str):
        raise RecordingError("unknown kind of record")
    if not all(ord(character) < 256 for character in text):
        raise RecordingError("a record is not made of bytes")
