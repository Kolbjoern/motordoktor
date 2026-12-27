"""Texts in the selected language."""

import json
from importlib.resources import files


def load_texts(language: str) -> dict[str, str]:
    content = files("motordoktor.i18n").joinpath(f"{language}.json").read_text(encoding="utf-8")
    texts: dict[str, str] = json.loads(content)
    return texts


class Translator:
    def __init__(self, language: str) -> None:
        self.set_language(language)

    def set_language(self, language: str) -> None:
        self._texts = load_texts(language)

    def __call__(self, key: str, **values: object) -> str:
        return self._texts[key].format(**values)
