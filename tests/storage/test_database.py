"""The file must survive power cuts, full disks, other versions and other windows."""

import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from motordoktor.diagnostics.codes import Codes
from motordoktor.diagnostics.details import Details
from motordoktor.diagnostics.freeze_frame import FreezeFrame
from motordoktor.diagnostics.results import CanError, NoAnswer, NotSupported, Value
from motordoktor.storage import database as module
from motordoktor.storage.database import OLDEST_PROGRAM, Database, StorageError
from motordoktor.storage.history import Car, History, Reading
from tests.cars import VIN_A

FIXTURES = Path(__file__).parents[1] / "fixtures"
CODES = tuple(f"P{number:04}" for number in range(400))


def reading(count: int = 3) -> Reading:
    kinds = ("stored", "pending", "permanent")
    codes: Codes = {kind: {"7E8": Value(CODES[:count])} for kind in kinds}
    return Reading(codes, dict.fromkeys(codes, "7E8"), (VIN_A,), "Fake", "6", "2026/x.jsonl")


DETAILS = Details(
    {"7E8": Value(bytes.fromhex("820FEB42")), "7E9": NotSupported()},
    {
        "7E8": Value(FreezeFrame("P0401", {4: Value(b"\x8c"), 5: NoAnswer(car_is_there=True)})),
        "7E9": Value(FreezeFrame("")),
    },
    CanError(),
)


def open_history(path: Path) -> History:
    return History(Database(path))


def fill(path: Path, readings: int = 1) -> str:
    history = open_history(path)
    car = history.add_car(Car(name="A", vin=VIN_A))
    for _ in range(readings):
        history.save(car.id, reading())
    history.database.close()
    return car.id


def test_only_the_user_can_read_it(tmp_path: Path) -> None:
    path = tmp_path / "data" / "x.db"
    fill(path)
    assert path.stat().st_mode & 0o077 == 0
    assert path.parent.stat().st_mode & 0o077 == 0


def test_saved_means_on_the_disk(tmp_path: Path) -> None:
    """These two settings are what SQLite promises to survive a power cut with."""
    database = Database(tmp_path / "x.db")
    assert database.rows("PRAGMA synchronous") == [(3,)]  # EXTRA
    assert database.rows("PRAGMA journal_mode") == [("delete",)]
    database.close()


def test_power_cut_at_every_point_of_saving(tmp_path: Path) -> None:
    """Copy the files again and again while saving. Each copy is what a power cut would leave.

    The memory SQLite may use is made so small that it must write to the file before it is done.
    """
    path = tmp_path / "x.db"
    car = fill(path)
    before = path.read_bytes()
    history = open_history(path)
    connection = history.database._connection
    connection.execute("PRAGMA cache_size = 1")
    copies: list[Path] = []
    half_written = 0

    def copy() -> int:
        nonlocal half_written
        journal = path.with_name("x.db-journal")
        if not journal.exists():
            return 0
        folder = tmp_path / f"cut-{len(copies)}"
        folder.mkdir()
        shutil.copy(path, folder)
        shutil.copy(journal, folder)
        copies.append(folder / "x.db")
        half_written += path.read_bytes() != before
        return 0

    connection.set_progress_handler(copy, 400)
    history.save(car, reading(400))
    connection.set_progress_handler(None, 0)
    history.database.close()

    assert half_written > 10  # so that the test proves something
    for cut in copies:
        recovered = open_history(cut)
        (only,) = recovered.readings(car)
        assert only.codes == reading().codes
        recovered.database.close()
    assert [len(r.codes) for r in open_history(path).readings(car)] == [3, 3]


SAVING = """
import sys
from pathlib import Path
from tests.storage.test_database import open_history, reading
history = open_history(Path(sys.argv[1]))
print("ready", flush=True)
while True:
    history.save(sys.argv[2], reading(50))
    print("saved", flush=True)
"""


@pytest.mark.parametrize("wait", [0.0, 0.013, 0.05, 0.11, 0.17])
def test_program_killed_while_saving(tmp_path: Path, wait: float) -> None:
    path = tmp_path / "x.db"
    car = fill(path, readings=0)
    process = subprocess.Popen(
        [sys.executable, "-c", SAVING, path, car],
        stdout=subprocess.PIPE, text=True, env={"PYTHONPATH": ":".join(sys.path)},
    )  # fmt: skip
    assert process.stdout
    assert process.stdout.readline() == "ready\n"
    time.sleep(wait)
    process.send_signal(signal.SIGKILL)
    said = process.stdout.read().count("saved\n")
    process.wait()
    process.stdout.close()
    history = open_history(path)
    found = history.readings(car)
    assert said <= len(found) <= said + 1  # everything it said was saved, is
    assert all(r.codes == reading(50).codes for r in found)
    history.save(car, reading())
    history.database.close()


def test_full_disk_saves_nothing(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    car = fill(path)
    history = open_history(path)
    ((pages,),) = history.database.rows("PRAGMA page_count")
    history.database.rows(f"PRAGMA max_page_count = {pages + 1}")
    with pytest.raises(StorageError, match="failed"):
        history.save(car, reading(400))
    assert len(history.readings(car)) == 1
    history.database.rows(f"PRAGMA max_page_count = {pages + 1000}")
    history.save(car, reading(400))
    assert len(history.readings(car)) == 2
    history.database.close()


@pytest.mark.parametrize("damage", ["text", "cut", "overwritten", "other"])
def test_damaged_file_is_not_touched(tmp_path: Path, damage: str) -> None:
    path = tmp_path / "x.db"
    fill(path)
    content = path.read_bytes()
    if damage == "text":
        content = b"hello" * 1000
    elif damage == "cut":
        content = content[: len(content) // 2]
    elif damage == "overwritten":
        content = content[:5000] + b"\xff" * 20_000 + content[25_000:]
    path.write_bytes(content)
    if damage == "other":  # a database, but not ours
        path.unlink()
        other = sqlite3.connect(path)
        other.execute("CREATE TABLE something (x)")
        other.commit()
        other.close()
        content = path.read_bytes()
    with pytest.raises(StorageError, match="damaged"):
        Database(path)
    assert path.read_bytes() == content


# Other versions of the program


def test_file_from_a_later_version_can_still_be_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """After a roll back. The later version only added things."""
    path = tmp_path / "x.db"
    car = fill(path)
    later = (
        "ALTER TABLE car ADD COLUMN colour TEXT NOT NULL DEFAULT ''",
        "CREATE TABLE entry (id TEXT PRIMARY KEY)",
    )
    with monkeypatch.context() as patch:
        patch.setattr(module, "MIGRATIONS", (*module.MIGRATIONS, later))
        Database(path, program="0.9.0").close()
    history = open_history(path)
    assert history.database.meta("version") == "3"
    history.save(car, reading())
    history.add_car(Car(name="B"))
    assert len(history.readings(car)) == 2
    history.database.close()


def test_file_that_only_later_versions_can_use(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.db"
    car = fill(path)
    running = open_history(path)  # another window, that is still open during the update
    with monkeypatch.context() as patch:
        patch.setattr(module, "MIGRATIONS", (*module.MIGRATIONS, ("DROP TABLE code",)))
        patch.setattr(module, "OLDEST_PROGRAM", "9.0.0")
        Database(path, program="9.0.0").close()
    before = path.read_bytes()
    with pytest.raises(StorageError) as error:
        Database(path)
    assert (error.value.key, error.value.detail) == ("too_new", "9.0.0")
    with pytest.raises(StorageError, match="too_new"):
        running.save(car, reading())
    running.database.close()
    assert path.read_bytes() == before


def test_a_failed_change_of_the_layout_changes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.db"
    fill(path)
    before = path.read_bytes()
    backups: list[str | None] = []
    broken = ("CREATE TABLE entry (id TEXT)", "UPDATE car SET name = 'x'", "nonsense")
    monkeypatch.setattr(module, "MIGRATIONS", (*module.MIGRATIONS, broken))
    with pytest.raises(StorageError):
        Database(path, before_migration=lambda d: backups.append(d.meta("version")))
    assert path.read_bytes() == before
    assert backups == ["2"]  # made before anything was changed


def test_first_file_that_was_never_finished(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "x.db"
    with monkeypatch.context() as patch:
        patch.setattr(module, "MIGRATIONS", ((*module.MIGRATIONS[0][:3], "nonsense"),))
        with pytest.raises(StorageError):
            Database(path)
    fill(path)


@pytest.mark.parametrize("release", ["0.6.0", "0.7.0"])
def test_files_from_every_release_can_be_opened(tmp_path: Path, release: str) -> None:
    """Add the new layout here, with `iterdump`, when a release changes it."""
    path = tmp_path / "x.db"
    old = sqlite3.connect(path)
    old.executescript((FIXTURES / f"database-{release}.sql").read_text(encoding="utf-8"))
    old.close()
    history = open_history(path)
    (car,) = history.cars()
    assert (car.name, car.vin, car.year) == ("Test", VIN_A, 2014)
    (saved,) = history.readings(car.id)
    assert saved.codes["stored"] == {"7E8": Value(("P0401", "P2463"))}
    assert saved.mileage == 123456 and saved.is_confirmed
    if release == "0.6.0":
        assert saved.details is None  # it was not asked for, and that is not the same as nothing
        assert history.own_descriptions(car.id) == {}
    else:
        assert saved.details == DETAILS
        assert history.own_descriptions(car.id) == {"P1351": "Glow plug relay"}
    history.save(car.id, reading())
    history.database.close()


def test_a_released_layout_is_never_changed(tmp_path: Path) -> None:
    Database(tmp_path / "new.db").close()
    query = "SELECT name, sql FROM sqlite_master WHERE sql IS NOT NULL"
    layouts = []
    for release in ("0.6.0", "0.7.0", ""):
        connection = sqlite3.connect(tmp_path / (f"{release}.db" if release else "new.db"))
        if release:
            script = (FIXTURES / f"database-{release}.sql").read_text(encoding="utf-8")
            connection.executescript(script)
        layouts.append(dict(connection.execute(query).fetchall()))
        connection.close()
    first, second, new = layouts
    assert first.items() <= second.items()  # only new tables, so that 0.6.0 can still use it
    if len(module.MIGRATIONS) == 2:
        assert second == new


def test_roll_back_does_not_need_the_backup_yet() -> None:
    """If this fails, roll back must first be able to restore the backup. See PLAN.md, 7.7."""
    assert OLDEST_PROGRAM == "0.6.0"


def test_two_windows(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    first, second = open_history(path), open_history(path)
    car = first.add_car(Car(name="A", vin=VIN_A))
    second.save(car.id, reading())
    assert len(first.readings(car.id)) == 1
    with pytest.raises(StorageError, match="name_taken"):
        second.add_car(Car(name="a"))
    first.database.close()
    second.database.close()
