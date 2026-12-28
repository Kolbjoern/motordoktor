"""How an installed program finds its versions, and what differs between operating systems."""

import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

if sys.platform != "win32":
    import fcntl

SYSTEM = "linux-x86_64"  # the only system there are packages for


class BusyError(Exception):
    """Another window holds the lock."""


@contextmanager
def locked(path: Path, *, wait: bool = True) -> Iterator[None]:
    """Hold a lock that ends with the program, even if it is killed."""
    if sys.platform == "win32":
        raise NotImplementedError("updating on Windows")
    with open(path, "w", encoding="utf-8") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        except BlockingIOError as error:
            raise BusyError from error
        yield


def clean_environment() -> dict[str, str]:
    """The environment for starting another version, without what belongs to this one.

    PyInstaller and Qt point to this version's libraries, and the other one must use its own.
    """
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("_PYI", "MOTORDOKTOR_"))
        and name not in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QML2_IMPORT_PATH")
    }
    if original := os.environ.get("LD_LIBRARY_PATH_ORIG"):
        environment["LD_LIBRARY_PATH"] = original
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return environment


def report_started() -> None:
    """Tell the launcher that this version works. Without it, the previous version is used."""
    if path := os.environ.get("MOTORDOKTOR_STARTED"):
        Path(path).touch(mode=0o600)
