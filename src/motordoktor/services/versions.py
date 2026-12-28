"""The versions on this computer. The launcher reads and writes the same files."""

import json
import os
import shutil
from pathlib import Path
from typing import Self

from motordoktor import __version__
from motordoktor.platform.installation import locked

RESTART = 10  # the exit code that makes the launcher start again. The same as in launcher.py
OLDEST_LAUNCHER_WITH_UPDATES = 2


def as_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def is_newer(version: str, than: str) -> bool:
    return as_numbers(version) > as_numbers(than)


class Installation:
    def __init__(self, directory: Path, launcher: int, running: str = __version__) -> None:
        self.directory = directory
        self.launcher = launcher
        self.running = running
        self.versions = directory / "versions"
        self._state = directory / "state.json"

    @classmethod
    def find(cls) -> Self | None:
        """Return None when the program was not started by a launcher that can update it."""
        directory = os.environ.get("MOTORDOKTOR_VERSIONS")
        launcher = os.environ.get("MOTORDOKTOR_LAUNCHER", "")
        if not directory or not launcher.isdecimal():
            return None
        return cls(Path(directory), int(launcher))

    def _read_state(self) -> dict[str, object]:
        try:
            state = json.loads(self._state.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return state if isinstance(state, dict) else {}

    def _write_state(self, version: str) -> None:
        """Choose a version. It is on trial until it has opened its window."""
        state = self._read_state()
        state |= {"current": version, "previous": self.running, "trial": True}
        temporary = self._state.with_suffix(".tmp")
        with open(temporary, "w", encoding="utf-8") as file:
            file.write(json.dumps(state) + "\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, self._state)

    @property
    def is_current(self) -> bool:
        """False when another window has changed the version since this one started."""
        return self._read_state().get("current") == self.running

    @property
    def is_on_trial(self) -> bool:
        """The launcher returns to another version if this one stops before its window opens."""
        state = self._read_state()
        return self.is_current and state.get("trial") is True and bool(state.get("previous"))

    @property
    def can_go_back_to(self) -> str | None:
        """The previous version, if it is older, and can be updated again afterwards."""
        version = self._read_state().get("previous")
        if not self.is_current or not isinstance(version, str):
            return None
        try:
            content = json.loads((self.versions / version / "package.json").read_text("utf-8"))
            usable = content["launcher"] >= OLDEST_LAUNCHER_WITH_UPDATES
            return version if usable and is_newer(self.running, version) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def go_back(self) -> bool:
        with locked(self.directory / "lock"):
            version = self.can_go_back_to
            if version:
                self._write_state(version)
            return version is not None

    def add(self, program: Path, version: str) -> bool:
        """Move an unpacked and tested version into place, and choose it."""
        os.sync()  # before the rename, so that a power cut cannot leave empty files
        with locked(self.directory / "lock"):
            if not self.is_current or version == self.running:
                return False
            target = self.versions / version
            if target.exists():  # went back from it earlier, or it is damaged
                shutil.rmtree(target)
            program.rename(target)
            self._write_state(version)
            return True
