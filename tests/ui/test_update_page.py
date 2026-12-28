"""The update page, with a made-up updater. The real one is tested in tests/update."""

import io
import threading
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from motordoktor.i18n.translator import load_texts
from motordoktor.services.update import Manifest, Offer, UpdateError
from motordoktor.services.versions import Installation
from motordoktor.ui import update_page
from motordoktor.ui.main_window import MainWindow, State

OFFER = Offer(Manifest("0.3.1", "linux-x86_64", 2, 1, 1, "", "- Something new."), io.BytesIO)


class FakeUpdater:
    def __init__(self) -> None:
        self.answer: Offer | UpdateError | None = OFFER
        self.install_error: UpdateError | None = None
        self.may_finish = threading.Event()
        self.may_finish.set()

    def from_github(self) -> Offer | None:
        if isinstance(self.answer, UpdateError):
            raise self.answer
        return self.answer

    def from_file(self, path: Path) -> Offer | None:
        return self.from_github()

    def install(
        self, offer: Offer, progress: Callable[[int], None], is_cancelled: Callable[[], bool]
    ) -> None:
        progress(50)
        while not self.may_finish.wait(0.01):
            if is_cancelled():
                raise UpdateError("cancelled")
        if self.install_error:
            raise self.install_error


@pytest.fixture
def updater(monkeypatch: pytest.MonkeyPatch) -> FakeUpdater:
    fake = FakeUpdater()
    monkeypatch.setattr(update_page, "Updater", lambda *_: fake)
    return fake


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path, updater: FakeUpdater) -> Iterator[MainWindow]:
    directory = tmp_path / "app"
    for version in ("0.2.9", "0.3.0"):
        folder = directory / "versions" / version
        folder.mkdir(parents=True)
        (folder / "package.json").write_text(f'{{"version": "{version}", "launcher": 2}}')
    (directory / "state.json").write_text('{"current": "0.3.0", "previous": "0.2.9"}')
    main_window = MainWindow(tmp_path / "data", Installation(directory, 2, running="0.3.0"))
    qtbot.addWidget(main_window)
    main_window.show()
    main_window.navigation.setCurrentRow(1)
    yield main_window
    main_window.close()


def look(qtbot: QtBot, window: MainWindow) -> str:
    page = window.update_page
    page.github_button.click()
    qtbot.waitUntil(lambda: page.github_button.isEnabled())
    return page.status.text()


def test_update_shows_the_changes_and_restarts(qtbot: QtBot, window: MainWindow) -> None:
    page = window.update_page
    assert not page.confirm_button.isVisible()
    assert "0.3.1" in look(qtbot, window)
    assert "0.3.0" in page.version.text()
    assert "Something new" in page.changes.toPlainText()
    assert not window.restart_requested
    page.confirm_button.click()
    qtbot.waitUntil(lambda: not window.isVisible())
    assert window.restart_requested


def test_saying_no(qtbot: QtBot, window: MainWindow) -> None:
    look(qtbot, window)
    window.update_page.cancel_button.click()
    assert not window.update_page.confirm_button.isVisible()
    assert not window.update_page.status.isVisible()


def test_cancelling_while_installing(
    qtbot: QtBot, window: MainWindow, updater: FakeUpdater
) -> None:
    page = window.update_page
    updater.may_finish.clear()
    look(qtbot, window)
    page.confirm_button.click()
    qtbot.waitUntil(lambda: page.progress.value() == 50)
    language = window.settings_page.language
    language.setCurrentIndex(language.findData("en"))  # must not enable the buttons
    assert not window.connect_button.isEnabled() and not window.demo_button.isEnabled()
    assert not page.github_button.isEnabled()
    page.cancel_button.click()
    qtbot.waitUntil(lambda: page.github_button.isEnabled())
    assert "cancelled" in page.status.text()
    assert window.connect_button.isEnabled()
    assert not window.restart_requested


def test_closing_while_installing(qtbot: QtBot, window: MainWindow, updater: FakeUpdater) -> None:
    updater.may_finish.clear()
    look(qtbot, window)
    window.update_page.confirm_button.click()
    qtbot.waitUntil(lambda: window.update_page.progress.value() == 50)
    window.close()  # would hang if the update was not stopped
    assert not window.restart_requested


def test_no_update_while_connected(qtbot: QtBot, window: MainWindow) -> None:
    page = window.update_page
    look(qtbot, window)
    window.demo_button.click()
    qtbot.waitUntil(lambda: window.state is State.CONNECTED)
    buttons = (page.github_button, page.file_button, page.back_button, page.confirm_button)
    assert not any(button.isEnabled() for button in buttons)
    assert "Koble fra" in page.note.text()
    window.connect_button.click()
    qtbot.waitUntil(lambda: page.confirm_button.isEnabled())


def test_go_back(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    page = window.update_page
    assert "0.2.9" in page.back_button.text()
    page.back_button.click()
    assert not window.restart_requested
    page.confirm_button.click()
    assert window.restart_requested
    assert '"current": "0.2.9"' in (tmp_path / "app" / "state.json").read_text()


def test_nothing_newer(qtbot: QtBot, window: MainWindow, updater: FakeUpdater) -> None:
    updater.answer = None
    assert "nyeste versjonen" in look(qtbot, window)
    assert not window.update_page.confirm_button.isVisible()


@pytest.mark.parametrize(
    "key", [k.removeprefix("update.failed.") for k in load_texts("nb") if "update.failed." in k]
)
def test_every_problem_is_explained(
    qtbot: QtBot, window: MainWindow, updater: FakeUpdater, key: str
) -> None:
    updater.answer = UpdateError(key)
    assert look(qtbot, window) == load_texts("nb")[f"update.failed.{key}"]
    assert not window.update_page.confirm_button.isVisible()


def test_every_error_has_a_text() -> None:
    folder = Path(update_page.__file__).parents[1]
    source = (folder / "services" / "update.py").read_text(encoding="utf-8")
    keys = {part.split('"')[1] for part in source.split("UpdateError(")[2:] if part[0] == '"'}
    assert len(keys) > 10
    assert {f"update.failed.{key}" for key in keys} <= load_texts("nb").keys()


def test_not_installed(qtbot: QtBot, tmp_path: Path) -> None:
    window = MainWindow(tmp_path)
    qtbot.addWidget(window)
    window.show()
    window.navigation.setCurrentRow(1)
    page = window.update_page
    assert not page.github_button.isEnabled() and not page.file_button.isEnabled()
    assert not page.back_button.isVisible()
    assert "installert" in page.note.text()
    window.close()
