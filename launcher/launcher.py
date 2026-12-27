"""Starts the right version of Motordoktor.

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
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

LAUNCHER_VERSION = 1  # a package says which is the oldest launcher it works with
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
        "details": "Detaljer: {detail}",
    },
    "en": {
        "title": "Motordoktor",
        "nothing": "Found no version that can be started. Install Motordoktor again.",
        "unpack": "Could not prepare Motordoktor. Check that there is free space on the disk.",
        "launcher_too_old": "This version needs a newer installation package for Motordoktor.",
        "start": "Motordoktor could not be started.",
        "stopped": "Motordoktor stopped because of an error.",
        "details": "Details: {detail}",
    },
}


class LauncherError(Exception):
    """Something the user must be told about."""

    def __init__(self, key: str, detail: str) -> None:
        super().__init__(f"{key}: {detail}")
        self.key = key
        self.detail = detail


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

    @property
    def current(self) -> str | None:
        version = read_json(self._state).get("current")
        return version if isinstance(version, str) and version in self.installed() else None

    def set_current(self, version: str) -> None:
        temporary = self._state.with_suffix(".tmp")
        temporary.write_text(json.dumps({"current": version}) + "\n", encoding="utf-8")
        os.replace(temporary, self._state)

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
        if current is None or as_numbers(version) > as_numbers(current):
            try:
                versions.unpack(path, version)
                current = version
            except LauncherError as error:
                if current is None:
                    raise
                # A working version is better than none.
                print(f"Kept {current}. {error}", file=sys.stderr)
    if current is None:
        raise LauncherError("nothing", str(versions.directory))
    if current != versions.current:
        versions.set_current(current)
    return current


def run(program: Path, arguments: list[str], output: Path) -> None:
    """Start the program and wait for it. What it prints is kept until the next start."""
    try:
        with open(output, "wb") as file:
            code = subprocess.call([program, *arguments], stdout=file, stderr=file)
    except OSError as error:
        raise LauncherError("start", str(error)) from error
    if code and code not in STOPPED_FROM_OUTSIDE:
        raise LauncherError("stopped", str(output))


def language() -> str:
    """Return the language chosen in the program, or Norwegian."""
    chosen = read_json(data_home() / "motordoktor" / "settings.json").get("language")
    return chosen if isinstance(chosen, str) and chosen in TEXTS else "nb"


def show(title: str, text: str) -> None:
    """Show a message with whatever the desktop has. There is no Qt here."""
    print(text, file=sys.stderr)
    for command in (
        ["zenity", "--error", "--no-markup", f"--title={title}", f"--text={text}"],
        ["kdialog", "--title", title, "--error", text],
        ["xmessage", "-center", text],
    ):
        if shutil.which(command[0]):
            subprocess.call(command, stderr=subprocess.DEVNULL)
            return


def main(arguments: list[str]) -> int:
    try:
        try:
            versions = Versions(data_home() / "motordoktor-app")
            with versions.locked():
                version = prepare(versions, find_package(Path(__file__).resolve().parent))
        except OSError as error:
            raise LauncherError("unpack", str(error)) from error
        run(versions.program(version), arguments, versions.directory / "last-start.log")
    except LauncherError as error:
        texts = TEXTS[language()]
        details = texts["details"].format(detail=error.detail)
        show(texts["title"], f"{texts[error.key]}\n\n{details}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
