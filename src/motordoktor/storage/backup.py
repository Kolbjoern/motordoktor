"""Automatic backups: one file with the database, the settings and a list with checksums.

The communication logs are left out, since they may be large and an update never touches them.
"""

import contextlib
import hashlib
import json
import os
import re
import tempfile
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from motordoktor import __version__
from motordoktor.storage.database import FILE_NAME, Database

FORMAT_VERSION = 1
SUFFIX = ".backup"  # a zip file. Ignored by Git, so that it is not published by mistake
KEEP = 10
UNFINISHED = ".unfinished-"
# Numbered, because the clock may be wrong and the newest must never be taken for the oldest
NAME = re.compile(rf"motordoktor-(\d{{4,}})-.*{re.escape(SUFFIX)}")


def list_backups(directory: Path) -> list[Path]:
    """Oldest first."""
    found = [(int(m.group(1)), p) for p in directory.glob("*") if (m := NAME.fullmatch(p.name))]
    return [path for _, path in sorted(found)]


def make_backup(data_directory: Path, database: Database | None, reason: str) -> Path:
    """Return the new backup. Without an open database, the file is copied as it is."""
    directory = data_directory / "backups"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    for leftover in directory.glob(UNFINISHED + "*"):  # after a power cut
        with contextlib.suppress(OSError):
            leftover.unlink() if leftover.is_file() else _remove_folder(leftover)
    with tempfile.TemporaryDirectory(prefix=UNFINISHED, dir=directory) as name:
        folder = Path(name)  # only the user's own account can open it
        files = [data_directory / "settings.json"]
        if database:
            database.copy_to(folder / FILE_NAME)
            files.append(folder / FILE_NAME)
        else:  # damaged, or made by a newer version. The journal may be needed to repair it
            files += [data_directory / FILE_NAME, data_directory / f"{FILE_NAME}-journal"]
        contents = {path.name: path.read_bytes() for path in files if path.exists()}
        description = {
            "backup_format": FORMAT_VERSION,
            "program": __version__,
            "created": datetime.now(UTC).astimezone().isoformat(timespec="seconds"),
            "reason": reason,
            "database": "checked copy" if database else "unchecked copy",
            "files": {n: hashlib.sha256(c).hexdigest() for n, c in contents.items()},
        }
        unfinished = folder / "backup"
        descriptor = os.open(unfinished, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "wb") as file:
            with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("content.json", json.dumps(description, indent=2) + "\n")
                for name, content in contents.items():
                    archive.writestr(name, content)
            file.flush()
            os.fsync(file.fileno())
        _check(unfinished)
        earlier = list_backups(directory)
        number = _number(earlier[-1]) + 1 if earlier else 1
        day = f"{datetime.now():%Y%m%d}"
        target = directory / f"motordoktor-{number:04}-{day}-{reason.replace(' ', '-')}{SUFFIX}"
        os.replace(unfinished, target)
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    for old in list_backups(directory)[:-KEEP]:
        with contextlib.suppress(OSError):
            old.unlink()
    return target


def _number(path: Path) -> int:
    match = NAME.fullmatch(path.name)
    assert match
    return int(match.group(1))


def _check(path: Path) -> None:
    """Read it back from the disk before anything depends on it."""
    with zipfile.ZipFile(path) as archive:
        files = json.loads(archive.read("content.json"))["files"]
        for name, checksum in files.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != checksum:
                raise OSError(f"{name} was not written correctly")


def _remove_folder(folder: Path) -> None:
    for path in folder.iterdir():
        path.unlink()
    folder.rmdir()
