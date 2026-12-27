"""The communication log: one file per connection, one JSON record per line."""

import json
import os
import platform
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from motordoktor import __version__

FORMAT_VERSION = 1


class CommunicationLog:
    """Every record is written to the file immediately, so a crash loses nothing."""

    def __init__(self, directory: Path, connection: str) -> None:
        now = datetime.now(UTC)
        session = str(uuid.uuid4())
        folder = directory / str(now.year)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = folder / f"{now:%Y%m%dT%H%M%SZ}-{session}.jsonl"
        # The log contains the VIN, so only the user's own account may read it.
        descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self._file = os.fdopen(descriptor, "w", encoding="utf-8", newline="\n")
        self._start = time.monotonic()
        self._write(
            {
                "log_format": FORMAT_VERSION,
                "program": __version__,
                "session": session,
                "started": now.astimezone().isoformat(timespec="milliseconds"),
                "system": platform.platform(),
                "connection": connection,
            }
        )

    def data(self, direction: Literal["tx", "rx"], data: bytes) -> None:
        # Latin-1 maps every byte to one character, so the exact bytes can be recovered.
        self._write({"t": self._elapsed(), "dir": direction, "text": data.decode("latin-1")})

    def event(self, name: str, **details: str) -> None:
        self._write({"t": self._elapsed(), "event": name, **details})

    def close(self) -> None:
        self._file.close()

    def _elapsed(self) -> float:
        return round(time.monotonic() - self._start, 4)

    def _write(self, record: dict[str, object]) -> None:
        self._file.write(json.dumps(record, ensure_ascii=False) + "\n")
        self._file.flush()
