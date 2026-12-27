"""Settings, translations, log and file locations."""

import json
import string
from pathlib import Path

import pytest

from motordoktor.connection.log import CommunicationLog
from motordoktor.i18n.translator import load_texts
from motordoktor.platform.paths import user_data
from motordoktor.services.settings import LANGUAGES, Settings


def placeholders(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_languages_have_the_same_texts() -> None:
    first, *others = (load_texts(language) for language in LANGUAGES)
    for other in others:
        assert other.keys() == first.keys()
        for key, text in first.items():
            assert text.strip() and other[key].strip()
            assert placeholders(text) == placeholders(other[key]), key


def test_settings_are_kept(tmp_path: Path) -> None:
    path = tmp_path / "new" / "settings.json"
    settings = Settings(language="en", theme="light", emulator_port=1234)
    settings.save(path)
    assert Settings.load(path) == settings
    assert path.stat().st_mode & 0o077 == 0


def test_defaults_are_norwegian_and_dark(tmp_path: Path) -> None:
    settings = Settings.load(tmp_path / "missing.json")
    assert (settings.language, settings.theme) == ("nb", "dark")


@pytest.mark.parametrize(
    "content",
    [
        "", "{", "[]", "null", "\x00",
        '{"language": "xx", "theme": 3, "emulator_port": 0, "unknown": 1}',
        '{"emulator_port": true}', '{"emulator_port": 99999}',
    ],
)  # fmt: skip
def test_damaged_settings_give_defaults(tmp_path: Path, content: str) -> None:
    path = tmp_path / "settings.json"
    path.write_text(content, encoding="utf-8")
    assert Settings.load(path) == Settings()


def test_log_is_written_immediately_and_keeps_every_byte(tmp_path: Path) -> None:
    log = CommunicationLog(tmp_path, "test")
    every_byte = bytes(range(256))
    log.data("rx", every_byte)
    lines = log.path.read_text(encoding="utf-8").split("\n")[:-1]  # before closing
    header, record = (json.loads(line) for line in lines)
    assert {"log_format", "program", "session", "started", "system", "connection"} <= header.keys()
    assert record["text"].encode("latin-1") == every_byte
    assert log.path.stat().st_mode & 0o077 == 0
    log.close()


def test_user_data_location(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    assert user_data() == tmp_path / "motordoktor"
    monkeypatch.setenv("XDG_DATA_HOME", "relative")
    assert user_data() == Path.home() / ".local/share/motordoktor"
