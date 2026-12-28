"""What the program does when a version that is being tried cannot use the history."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from motordoktor import __version__
from motordoktor.storage.database import FILE_NAME, Database

CLOSE_SOON = """
import sys
from PySide6.QtCore import QTimer
from motordoktor import app
original = app.report_started
def started():
    original()
    app.QApplication.instance().closeAllWindows()
app.report_started = started
sys.exit(app.main())
"""


def start(tmp_path: Path, *arguments: str, trial: bool) -> tuple[int, bool]:
    """Return the exit code, and whether the window opened."""
    app = tmp_path / "app"
    app.mkdir(exist_ok=True)
    state = {"current": __version__, "previous": "0.5.0", "trial": trial}
    (app / "state.json").write_text(json.dumps(state))
    started = tmp_path / "started"
    environment = {
        **os.environ,
        "XDG_DATA_HOME": str(tmp_path / "share"),
        "MOTORDOKTOR_LAUNCHER": "2",
        "MOTORDOKTOR_VERSIONS": str(app),
        "MOTORDOKTOR_STARTED": str(started),
        "PYTHONPATH": ":".join(sys.path),
    }
    process = subprocess.run(
        [sys.executable, "-c", CLOSE_SOON, *arguments], env=environment, timeout=60
    )
    return process.returncode, started.exists()


@pytest.mark.parametrize(
    ("problem", "trial", "expected"),
    [
        ("", True, (0, True)),
        ("too_new", True, (1, False)),  # the launcher returns to the version before
        ("too_new", False, (0, True)),  # explained in the window
        ("damaged", True, (0, True)),  # no better in the version before
    ],
)
def test_start(tmp_path: Path, problem: str, trial: bool, expected: tuple[int, bool]) -> None:
    path = tmp_path / "share" / "motordoktor" / FILE_NAME
    if problem:
        database = Database(path)
        with database.transaction():
            database.set_meta("oldest_program", "9.0.0")
        database.close()
    if problem == "damaged":
        path.write_bytes(b"x" * 9000)
    assert start(tmp_path, trial=trial) == expected


def test_start_test_does_not_touch_the_data(tmp_path: Path) -> None:
    code, _ = start(tmp_path, "--start-test", trial=False)
    assert code == 0
    assert not (tmp_path / "share").exists()
