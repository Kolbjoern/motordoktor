"""The user's settings, stored as JSON."""

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

LANGUAGES = ("nb", "en")
THEMES = ("dark", "light")


@dataclass
class Settings:
    language: str = "nb"
    theme: str = "dark"
    emulator_host: str = "127.0.0.1"
    emulator_port: int = 35000
    last_adapter: str = ""  # the kind and speed that worked last, see UsbPort
    last_speed: int = 0

    @classmethod
    def load(cls, path: Path) -> "Settings":
        """Unknown or damaged settings are replaced with the defaults."""
        settings = cls()
        try:
            stored = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return settings
        if not isinstance(stored, dict):
            return settings
        for field in fields(cls):
            value = stored.get(field.name)
            if type(value) is type(getattr(settings, field.name)):
                setattr(settings, field.name, value)
        if settings.language not in LANGUAGES:
            settings.language = cls.language
        if settings.theme not in THEMES:
            settings.theme = cls.theme
        if not 0 < settings.emulator_port < 65536:
            settings.emulator_port = cls.emulator_port
        return settings

    def save(self, path: Path) -> None:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")
        temporary.chmod(0o600)
        os.replace(temporary, path)  # never leaves a half-written file
