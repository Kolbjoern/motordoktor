"""The list of communication logs, and problem reports made from them. Works without a window.

A report is one text file: a line that describes it, and then the log. It can be replayed as it is.
"""

import json
import os
import platform
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from motordoktor import __version__
from motordoktor.connection.recording import (
    REPORT_VERSION,
    Record,
    Recording,
    RecordingError,
    parse_recording,
)
from motordoktor.services.anonymise import anonymise

SUFFIX = ".jsonl"  # ignored by Git, so that a report is not published by mistake


class ReportPlaceError(Exception):
    """The report would replace a log, or another file the user has not been asked about."""


@dataclass(frozen=True, slots=True)
class LogFile:
    path: Path
    size: int
    recording: Recording | None  # only the header, or None if the file is damaged


def list_logs(directory: Path) -> list[LogFile]:
    """Return every log, with the newest first. The file names start with the time."""
    logs = []
    for path in sorted(directory.glob(f"*/*{SUFFIX}"), key=lambda path: path.name, reverse=True):
        try:
            size = path.stat().st_size
            with open(path, encoding="utf-8") as file:
                recording = parse_recording(file.readline())
        except FileNotFoundError:
            continue
        except (OSError, UnicodeDecodeError, RecordingError):
            recording = None
        logs.append(LogFile(path, size, recording))
    return logs


def suggested_name(log: LogFile, prefix: str) -> str:
    started = log.recording.started if log.recording else None
    return f"{prefix}{f'-{started:%Y%m%d-%H%M%S}' if started else ''}{SUFFIX}"


def make_report(log: Path, anonymous: bool) -> str:
    """Return the text of a report. Raises an error instead of returning an unsafe one."""
    text = log.read_text(encoding="utf-8")
    recording = parse_recording(text)
    description: Record = {
        "report_format": REPORT_VERSION,
        "form": "anonymised" if anonymous else "complete",
        "program": __version__,
        "system": platform.platform(),
        "created": datetime.now(UTC).astimezone().isoformat(timespec="seconds"),
    }
    if anonymous:
        return _as_lines([description, *anonymise(recording)])
    return _as_lines([description]) + text  # the log is not changed in any way


def _as_lines(records: list[Record]) -> str:
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)


def save_report(text: str, path: Path, log_directory: Path) -> Path:
    """Save so that the file is either complete or not there. Returns where it was saved."""
    if path.suffix.lower() != SUFFIX:
        path = path.with_name(path.name + SUFFIX)
        if path.exists():  # the user was asked about replacing another name
            raise ReportPlaceError(path)
    if path.resolve().is_relative_to(log_directory.resolve()):
        raise ReportPlaceError(path)
    temporary = path.with_name(path.name + ".part")
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())  # a USB drive may be pulled out right afterwards
        os.replace(temporary, path)
    except OSError:
        temporary.unlink(missing_ok=True)
        raise
    return path
