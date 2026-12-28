"""The list of logs, and saving a problem report."""

import json
import os
import subprocess
from pathlib import Path

import pytest

from motordoktor.connection.recording import read_recording
from motordoktor.services.reports import (
    ReportPlaceError,
    list_logs,
    make_report,
    save_report,
    suggested_name,
)
from motordoktor.services.session import Session
from tests.helpers import read_stored

ROOT = Path(__file__).parents[2]


@pytest.fixture
def log(tmp_path: Path) -> Path:
    session = Session(tmp_path / "logs")
    session.connect_demo()
    read_stored(session)
    session.close()
    (path,) = (tmp_path / "logs").glob("*/*.jsonl")
    return path


def test_newest_first_and_damaged_logs_are_shown(tmp_path: Path, log: Path) -> None:
    (log.parent / "20000101T000000Z-x.jsonl").write_text("damaged\n", encoding="utf-8")
    logs = list_logs(tmp_path / "logs")
    assert [entry.path for entry in logs] == [log, log.parent / "20000101T000000Z-x.jsonl"]
    assert logs[0].recording and logs[0].recording.connection == "demo"
    assert logs[0].size == log.stat().st_size
    assert logs[1].recording is None
    assert suggested_name(logs[0], "x").startswith("x-20")
    assert suggested_name(logs[1], "x") == "x.jsonl"
    assert list_logs(tmp_path / "missing") == []


def test_complete_report_contains_the_whole_log(log: Path) -> None:
    description, _, rest = make_report(log, anonymous=False).partition("\n")
    assert json.loads(description)["form"] == "complete"
    assert rest == log.read_text(encoding="utf-8")


def test_anonymised_report_is_marked(log: Path) -> None:
    lines = make_report(log, anonymous=True).splitlines()
    assert json.loads(lines[0])["form"] == "anonymised"
    assert "session" not in json.loads(lines[1])


def test_save(tmp_path: Path, log: Path) -> None:
    text = make_report(log, anonymous=False)
    path = save_report(text, tmp_path / "report", tmp_path / "logs")
    assert path == tmp_path / "report.jsonl"
    assert path.stat().st_mode & 0o077 == 0
    assert read_recording(path) == read_recording(log)
    assert not list(tmp_path.glob("*.part"))
    # The user was asked about replacing "report", not "report.jsonl"
    with pytest.raises(ReportPlaceError):
        save_report(text, tmp_path / "report", tmp_path / "logs")
    save_report("new", path, tmp_path / "logs")
    assert path.read_text(encoding="utf-8") == "new"


def test_a_report_never_replaces_a_log(tmp_path: Path, log: Path) -> None:
    before = log.read_text(encoding="utf-8")
    with pytest.raises(ReportPlaceError):
        save_report("", log, tmp_path / "logs")
    assert log.read_text(encoding="utf-8") == before


def test_failed_save_keeps_the_earlier_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "report.jsonl"
    path.write_text("earlier", encoding="utf-8")

    def pulled_out(_: int) -> None:
        raise OSError("Input/output error")

    monkeypatch.setattr(os, "fsync", pulled_out)
    with pytest.raises(OSError, match="Input"):
        save_report("new", path, tmp_path / "logs")
    assert [p.read_text(encoding="utf-8") for p in tmp_path.iterdir()] == ["earlier"]


def test_git_ignores_reports() -> None:
    for name in ("motordoktor-komplett-1.jsonl", "tests/motordoktor-anonymised.jsonl"):
        assert subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0
