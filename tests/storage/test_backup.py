"""The backup that is made before an update."""

import json
import os
import sqlite3
import zipfile
from pathlib import Path

import pytest

from motordoktor.storage import backup as module
from motordoktor.storage.backup import KEEP, list_backups, make_backup
from motordoktor.storage.database import FILE_NAME, Database, StorageError
from tests.storage.test_database import fill, open_history


def test_everything_comes_back(tmp_path: Path) -> None:
    data = tmp_path / "data"
    car = fill(data / FILE_NAME)
    (data / "settings.json").write_text("{}")
    database = Database(data / FILE_NAME)
    path = make_backup(data, database, "before 0.6.1")
    database.close()
    assert path.name.startswith("motordoktor-0001-") and "before-0.6.1" in path.name
    for private in (path, path.parent):
        assert private.stat().st_mode & 0o077 == 0
    assert os.listdir(path.parent) == [path.name]  # nothing unfinished is left

    (tmp_path / "new").mkdir()
    with zipfile.ZipFile(path) as archive:
        content = json.loads(archive.read("content.json"))
        assert set(content["files"]) == {FILE_NAME, "settings.json"}
        archive.extract(FILE_NAME, tmp_path / "new")
    before, after = open_history(data / FILE_NAME), open_history(tmp_path / "new" / FILE_NAME)
    assert after.cars() == before.cars() and after.readings(car) == before.readings(car)
    before.database.close()
    after.database.close()


def test_what_is_not_saved_yet_is_not_in_it(tmp_path: Path) -> None:
    """Another window may be in the middle of saving."""
    fill(tmp_path / FILE_NAME)
    writing = sqlite3.connect(tmp_path / FILE_NAME, isolation_level=None)
    writing.execute("BEGIN IMMEDIATE")
    writing.execute("UPDATE car SET name = 'half'")
    database = Database(tmp_path / FILE_NAME)
    path = make_backup(tmp_path, database, "test")
    database.close()
    writing.execute("ROLLBACK")
    writing.close()
    with zipfile.ZipFile(path) as archive:
        archive.extract(FILE_NAME, tmp_path / "new")
    history = open_history(tmp_path / "new" / FILE_NAME)
    assert [car.name for car in history.cars()] == ["A"]
    history.database.close()


def test_damaged_file_is_copied_as_it_is(tmp_path: Path) -> None:
    """Otherwise a damaged file would stop the update that could repair it."""
    (tmp_path / FILE_NAME).write_bytes(b"damaged")
    with zipfile.ZipFile(make_backup(tmp_path, None, "test")) as archive:
        assert archive.read(FILE_NAME) == b"damaged"


def test_the_last_ten_are_kept_even_if_the_clock_is_wrong(tmp_path: Path) -> None:
    made = [make_backup(tmp_path, None, f"n{number}") for number in range(KEEP + 3)]
    assert list_backups(tmp_path / "backups") == made[-KEEP:]
    first = made[-KEEP]
    first.rename(first.with_name("motordoktor-9999-20990101-x.backup"))
    newest = make_backup(tmp_path, None, "last")
    assert list_backups(tmp_path / "backups")[-1] == newest
    assert len(list_backups(tmp_path / "backups")) == KEEP


def test_leftovers_and_other_files(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    (folder / ".unfinished-x").mkdir(parents=True)
    (folder / ".unfinished-x" / "backup").write_bytes(b"half")
    (folder / "mine.txt").write_text("keep")
    path = make_backup(tmp_path, None, "test")
    assert sorted(os.listdir(folder)) == ["mine.txt", path.name]


def test_failure_leaves_the_earlier_ones(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fill(tmp_path / FILE_NAME)
    first = make_backup(tmp_path, None, "first")
    database = Database(tmp_path / FILE_NAME)
    monkeypatch.setattr(module, "_check", lambda _: (_ for _ in ()).throw(OSError("bad disk")))
    with pytest.raises(OSError, match="bad disk"):
        make_backup(tmp_path, database, "second")
    database.close()
    with pytest.raises(StorageError):
        make_backup(tmp_path, database, "closed")
    assert os.listdir(tmp_path / "backups") == [first.name]
