"""The page with logs: replay, and both kinds of report."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtWidgets import QFileDialog
from pytestqt.qtbot import QtBot

from motordoktor.connection.recording import RecordingError
from motordoktor.i18n.translator import load_texts
from motordoktor.services.anonymise import NotAnonymousError
from motordoktor.services.session import Session
from motordoktor.ui import logs_page
from motordoktor.ui.main_window import MainWindow, State
from tests.helpers import read_stored


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Iterator[MainWindow]:
    session = Session(tmp_path / "logs")
    session.connect_demo()
    read_stored(session)
    session.close()
    main_window = MainWindow(tmp_path)
    qtbot.addWidget(main_window)
    main_window.show()
    main_window.navigation.setCurrentRow(2)
    qtbot.waitUntil(lambda: main_window.logs_page.table.rowCount() == 1)
    yield main_window
    main_window.close()


def choose(monkeypatch: pytest.MonkeyPatch, path: Path | None) -> None:
    for name in ("getSaveFileName", "getOpenFileName"):
        monkeypatch.setattr(QFileDialog, name, lambda *_: (str(path) if path else "", ""))


def read(qtbot: QtBot, window: MainWindow) -> str:
    window.codes_page.button.click()
    qtbot.waitUntil(lambda: "Leser" not in window.codes_page.status.text())
    return window.codes_page.status.text()


def disconnect(qtbot: QtBot, window: MainWindow) -> None:
    window.connect_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)


def save(qtbot: QtBot, window: MainWindow, anonymous: bool) -> str:
    page = window.logs_page
    (page.anonymous_button if anonymous else page.complete_button).click()
    qtbot.waitUntil(lambda: page.complete_button.isEnabled())
    return page.status.text()


def test_replay_is_always_marked(qtbot: QtBot, window: MainWindow) -> None:
    window.logs_page.replay_button.click()
    assert "REPLAY" in window.status.text()  # from the first moment
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "REPLAY" in window.status.text() and "DEMO" in window.status.text()
    assert window.pages.currentWidget() is window.codes_page
    text = read(qtbot, window)
    assert "REPLAY" in text and "Lagret: 4 feilkoder" in text
    assert "REPLAY" in (again := read(qtbot, window)) and "Ingen innspilt svar" in again
    assert "Ingen feilkoder" not in again
    assert window.state is State.CONNECTED
    disconnect(qtbot, window)
    assert "REPLAY" in window.codes_page.status.text()

    window.demo_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "REPLAY" not in window.status.text() + read(qtbot, window)


def test_list_is_updated_and_shows_replays(qtbot: QtBot, window: MainWindow) -> None:
    page = window.logs_page
    page.replay_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    window.navigation.setCurrentRow(2)
    qtbot.waitUntil(lambda: page.table.rowCount() == 2)
    texts = [item.text() for row in (0, 1) if (item := page.table.item(row, 1))]
    assert sorted(texts) == ["DEMO", "REPLAY (DEMO)"]
    assert not page.replay_button.isEnabled() and not page.file_button.isEnabled()
    assert "Koble fra" in page.note.text()
    disconnect(qtbot, window)
    assert page.replay_button.isEnabled()


@pytest.mark.parametrize("anonymous", [True, False])
def test_report_can_be_saved_and_replayed(
    qtbot: QtBot,
    window: MainWindow,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    anonymous: bool,
) -> None:
    target = tmp_path / "usb.jsonl"
    choose(monkeypatch, target)
    page = window.logs_page
    text = save(qtbot, window, anonymous)
    assert str(target) in text
    form = json.loads(target.read_text(encoding="utf-8").splitlines()[0])["form"]
    assert form == ("anonymised" if anonymous else "complete")
    # The user must be able to check what is going to be shared
    assert page.preview.isVisible() == anonymous
    if anonymous:
        assert page.preview.toPlainText() == target.read_text(encoding="utf-8")

    page.file_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    assert "Lagret: 4 feilkoder" in read(qtbot, window)


def test_nothing_happens_without_a_file(
    qtbot: QtBot, window: MainWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    choose(monkeypatch, None)
    page = window.logs_page
    for button in (page.complete_button, page.anonymous_button, page.file_button):
        button.click()
    assert window.state is State.DISCONNECTED
    assert not page.status.isVisible()


def test_unknown_file_is_explained(
    qtbot: QtBot, window: MainWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = tmp_path / "other.jsonl"
    other.write_text("hello\n", encoding="utf-8")
    choose(monkeypatch, other)
    window.logs_page.file_button.click()
    qtbot.waitUntil(lambda: window.state is State.DISCONNECTED)
    assert "kunne ikke leses" in window.problem.text()


@pytest.mark.parametrize(
    ("error", "key"),
    [
        (NotAnonymousError(), "not_anonymous"),
        (RecordingError(), "unreadable"),
        (OSError(), "disk"),
    ],
)
def test_failed_report_is_explained(
    qtbot: QtBot,
    window: MainWindow,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    key: str,
) -> None:
    def fail(*_: object) -> str:
        raise error

    monkeypatch.setattr(logs_page, "make_report", fail)
    choose(monkeypatch, tmp_path / "usb.jsonl")
    assert save(qtbot, window, anonymous=True) == load_texts("nb")[f"logs.failed.{key}"]
    assert not window.logs_page.preview.isVisible()
    assert not (tmp_path / "usb.jsonl").exists()
