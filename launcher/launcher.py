"""Starts the right version of Motordoktor, and returns to the previous one if a new one fails.

Installed by the .deb together with the first version, and updated only by installing a new .deb.
Runs with the system's own Python, so it must work with Python 3.10 and the standard library.
"""

from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

LAUNCHER_VERSION = 2  # a package says which is the oldest launcher it works with
RESTART = 10  # the exit code of a program that has changed the version and wants to start again
START_TIME = 60.0  # seconds a version on trial has to open its window
PROGRAM = "motordoktor"
PACKAGE_NAME = re.compile(r"motordoktor-(\d+\.\d+\.\d+)-linux-x86_64\.tar\.gz")
VERSION = re.compile(r"\d+\.\d+\.\d+")
UNFINISHED = ".unpacking-"
# The desktop stops programs this way when the user logs out, so it is not an error.
STOPPED_FROM_OUTSIDE = (-signal.SIGTERM, -signal.SIGHUP, -signal.SIGINT)

TEXTS = {
    "nb": {
        "title": "Motordoktor",
        "nothing": "Fant ingen versjon som kan startes. Installer Motordoktor på nytt.",
        "unpack": "Kunne ikke klargjøre Motordoktor. Kontroller at det er ledig plass på disken.",
        "launcher_too_old": "Denne versjonen krever en nyere installasjonspakke for Motordoktor.",
        "start": "Motordoktor kunne ikke startes.",
        "stopped": "Motordoktor stoppet på grunn av en feil.",
        "returned": "Versjon {failed} startet ikke. Versjon {version} brukes i stedet.",
        "details": "Detaljer: {detail}",
    },
    "en": {
        "title": "Motordoktor",
        "nothing": "Found no version that can be started. Install Motordoktor again.",
        "unpack": "Could not prepare Motordoktor. Check that there is free space on the disk.",
        "launcher_too_old": "This version needs a newer installation package for Motordoktor.",
        "start": "Motordoktor could not be started.",
        "stopped": "Motordoktor stopped because of an error.",
        "returned": "Version {failed} did not start. Version {version} is used instead.",
        "details": "Details: {detail}",
    },
}


class LauncherError(Exception):
    """Something the user must be told about."""

    def __init__(self, key: str, detail: str) -> None:
        super().__init__(f"{key}: {detail}")
        self.key = key
        self.detail = detail


class NotStartedError(LauncherError):
    """The program ended, or was given up, before its window had opened."""


def data_home() -> Path:
    # The specification says that a relative path must be ignored.
    configured = Path(os.environ.get("XDG_DATA_HOME", ""))
    return configured if configured.is_absolute() else Path.home() / ".local" / "share"


def as_numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def read_json(path: Path) -> dict[str, object]:
    """Return an empty result for a missing or damaged file."""
    try:
        content = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


class Versions:
    """The unpacked versions in the user's folder, and which of them is current."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._state = directory / "state.json"
        self._folder = directory / "versions"
        self._folder.mkdir(mode=0o700, parents=True, exist_ok=True)

    @contextmanager
    def locked(self) -> Iterator[None]:
        """Make a second launcher wait, in case the user clicks twice."""
        with open(self.directory / "lock", "w", encoding="utf-8") as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            yield

    def program(self, version: str) -> Path:
        return self._folder / version / PROGRAM

    def installed(self) -> list[str]:
        """Oldest first."""
        names = [p.name for p in self._folder.iterdir() if VERSION.fullmatch(p.name)]
        return sorted((n for n in names if self._is_complete(n)), key=as_numbers)

    def _is_complete(self, version: str) -> bool:
        content = read_json(self._folder / version / "package.json")
        return content.get("version") == version and self.program(version).is_file()

    def _installed_in_state(self, key: str) -> str | None:
        version = read_json(self._state).get(key)
        return version if isinstance(version, str) and version in self.installed() else None

    @property
    def current(self) -> str | None:
        return self._installed_in_state("current")

    @property
    def previous(self) -> str | None:
        return self._installed_in_state("previous")

    @property
    def is_on_trial(self) -> bool:
        """The current version has not opened its window yet, and there is one to return to."""
        return read_json(self._state).get("trial") is True and self.previous is not None

    @property
    def failed(self) -> object:
        """The last version that was given up. It must not be unpacked again."""
        return read_json(self._state).get("failed")

    def switch(
        self, version: str, previous: str | None, *, trial: bool, failed: object = None
    ) -> None:
        """The program writes the same file when it is updated. See services/versions.py."""
        state = {"current": version, "previous": previous, "trial": trial, "failed": failed}
        temporary = self._state.with_suffix(".tmp")
        with open(temporary, "w", encoding="utf-8") as file:
            file.write(json.dumps(state) + "\n")
            file.flush()
            os.fsync(file.fileno())  # so that a power cut leaves the old or the new content
        os.replace(temporary, self._state)

    def confirm(self, version: str) -> None:
        """The version works. Keep it and the previous one, and remove older ones."""
        if self.current != version or not self.is_on_trial:
            return
        self.switch(version, self.previous, trial=False, failed=self.failed)
        for other in self.installed():
            if other not in (version, self.previous):
                shutil.rmtree(self._folder / other, ignore_errors=True)

    def give_up(self, version: str) -> str | None:
        """Return to the version before this one, and return its number."""
        if self.current != version:
            return self.current  # another launcher has already done it
        replacement = self.previous
        if replacement is None:
            return None
        older = [n for n in self.installed() if as_numbers(n) < as_numbers(replacement)]
        older = [n for n in older if n != version]
        self.switch(replacement, older[-1] if older else None, trial=False, failed=version)
        shutil.rmtree(self._folder / version, ignore_errors=True)
        return replacement

    def unpack(self, package: Path, version: str) -> None:
        """Unpack next to the other versions. The final name appears only when all is in place."""
        for leftover in self._folder.glob(UNFINISHED + "*"):
            shutil.rmtree(leftover, ignore_errors=True)
        temporary = Path(tempfile.mkdtemp(prefix=UNFINISHED, dir=self._folder))
        try:
            with tarfile.open(package, "r:gz") as archive:
                if hasattr(tarfile, "data_filter"):
                    archive.extractall(temporary, filter="data")
                else:  # Python without security updates. The package was installed by root.
                    archive.extractall(temporary)
            content = read_json(temporary / "package.json")
            needed = content.get("launcher")
            if content.get("version") != version or not isinstance(needed, int):
                raise LauncherError("unpack", f"{package.name} has wrong content")
            if needed > LAUNCHER_VERSION:
                raise LauncherError("launcher_too_old", package.name)
            os.sync()  # before the rename, so that a power cut cannot leave empty files
            target = self._folder / version
            if target.exists():  # damaged, or it would have been used
                shutil.rmtree(target)
            temporary.rename(target)
        except (OSError, EOFError, tarfile.TarError, ValueError) as error:
            raise LauncherError("unpack", f"{package.name}: {error}") from error
        finally:
            shutil.rmtree(temporary, ignore_errors=True)


def find_package(directory: Path) -> tuple[str, Path] | None:
    """Return the version that was installed together with the launcher."""
    found = [(m.group(1), p) for p in directory.iterdir() if (m := PACKAGE_NAME.fullmatch(p.name))]
    return max(found, key=lambda item: as_numbers(item[0]), default=None)


def prepare(versions: Versions, package: tuple[str, Path] | None) -> str:
    """Return the version to start. Unpacks the installed package if it is new."""
    installed = versions.installed()
    current = versions.current or (installed[-1] if installed else None)
    if package and package[0] not in installed:
        version, path = package
        if current is None or (
            version != versions.failed and as_numbers(version) > as_numbers(current)
        ):
            try:
                versions.unpack(path, version)
                versions.switch(version, current, trial=current is not None)
                return version
            except LauncherError as error:
                if current is None:
                    raise
                # A working version is better than none.
                print(f"Kept {current}. {error}", file=sys.stderr)
    if current is None:
        raise LauncherError("nothing", str(versions.directory))
    if current != versions.current:
        versions.switch(current, None, trial=False, failed=versions.failed)
    return current


def run(versions: Versions, version: str, arguments: list[str]) -> int:
    """Start the program and wait for it. What it prints is kept until the next start.

    The program creates the file in MOTORDOKTOR_STARTED when its window has opened.
    """
    on_trial = versions.is_on_trial
    output = versions.directory / "last-start.log"
    folder = Path(tempfile.mkdtemp(prefix="motordoktor-"))
    started = folder / "started"
    environment = {
        **os.environ,
        "MOTORDOKTOR_LAUNCHER": str(LAUNCHER_VERSION),
        "MOTORDOKTOR_VERSIONS": str(versions.directory),
        "MOTORDOKTOR_STARTED": str(started),
    }
    try:
        try:
            with open(output, "wb") as file:
                process = subprocess.Popen(
                    [versions.program(version), *arguments],
                    stdout=file,
                    stderr=file,
                    env=environment,
                )
        except OSError as error:
            raise NotStartedError("start", str(error)) from error
        if on_trial and wait_for_start(process, started):
            try:
                with versions.locked():
                    versions.confirm(version)
            except OSError as error:  # a full disk. It stays on trial until the next start
                print(f"Could not confirm {version}: {error}", file=sys.stderr)
        code = process.wait()
        has_started = started.exists()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if code in STOPPED_FROM_OUTSIDE:
        return 0
    if on_trial and not has_started:
        raise NotStartedError("start", str(output))
    if code in (0, RESTART):
        return code
    raise LauncherError("stopped", str(output))


def wait_for_start(process: subprocess.Popen[bytes], started: Path) -> bool:
    """Return whether the window opened. Stops a program that takes too long."""
    deadline = time.monotonic() + START_TIME
    while process.poll() is None and not started.exists():
        if time.monotonic() > deadline:
            process.kill()
            process.wait()
            raise NotStartedError("start", f"no window after {START_TIME:.0f} seconds")
        time.sleep(0.1)
    return started.exists()


def language() -> str:
    """Return the language chosen in the program, or Norwegian."""
    chosen = read_json(data_home() / "motordoktor" / "settings.json").get("language")
    return chosen if isinstance(chosen, str) and chosen in TEXTS else "nb"


def show(message: str, detail: str) -> None:
    """Show a message with whatever the desktop has. There is no Qt here."""
    texts = TEXTS[language()]
    title = texts["title"]
    text = f"{message}\n\n{texts['details'].format(detail=detail)}"
    print(text, file=sys.stderr)
    for command in (
        ["zenity", "--error", "--no-markup", f"--title={title}", f"--text={text}"],
        ["kdialog", "--title", title, "--error", text],
        ["xmessage", "-center", text],
    ):
        if shutil.which(command[0]):
            subprocess.call(command, stderr=subprocess.DEVNULL)
            return


def start(versions: Versions, arguments: list[str]) -> None:
    """Run the current version, and start again after an update or a failed start."""
    code = RESTART
    while code == RESTART:
        with versions.locked():
            version = prepare(versions, find_package(Path(__file__).resolve().parent))
            on_trial = versions.is_on_trial
        try:
            code = run(versions, version, arguments)
        except NotStartedError as error:
            if not on_trial:
                raise
            with versions.locked():
                replacement = versions.give_up(version)
            if replacement is None:
                raise
            log = versions.directory / "last-start.log"
            if log.exists():
                os.replace(log, versions.directory / "failed-start.log")
            text = TEXTS[language()]["returned"].format(failed=version, version=replacement)
            show(text, str(error.detail).replace("last-start", "failed-start"))


def main(arguments: list[str]) -> int:
    try:
        try:
            start(Versions(data_home() / "motordoktor-app"), arguments)
        except OSError as error:
            raise LauncherError("unpack", str(error)) from error
    except LauncherError as error:
        show(TEXTS[language()][error.key], error.detail)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
