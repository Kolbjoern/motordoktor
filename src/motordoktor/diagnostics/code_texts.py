"""What a fault code means, as far as it can be said without knowing who made the car.

The texts are from OBDex, but only what is general. See tools/make_code_texts.py. A code that the
makers define themselves is never looked up: the same number means different things on different
cars.
"""

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

FILE = Path(__file__).parents[1] / "data" / "codes.json"

# The ranges that SAE J2012 leaves to the makers
MAKERS_OWN = re.compile(r"P1|P3[0-3]|[BCU][12]")


@dataclass(frozen=True, slots=True)
class CodeText:
    title: str
    text: str = ""
    causes: tuple[str, ...] = ()  # possible causes. Never the answer
    symptoms: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Source:
    source: str
    commit: str
    date: str
    licence: str


@cache
def _read() -> tuple[Source, dict[str, dict[str, object]]]:
    content = json.loads(FILE.read_text(encoding="utf-8"))
    return Source(**content["about"]), content["codes"]


def source() -> Source:
    return _read()[0]


def is_makers_own(code: str) -> bool:
    return MAKERS_OWN.match(code) is not None


def find_text(code: str) -> CodeText | None:
    """Return None if the code is not known, or is defined by the maker of the car."""
    if is_makers_own(code):
        return None
    found = _read()[1].get(code)
    if found is None:
        return None
    return CodeText(
        str(found["title"]),
        str(found.get("text", "")),
        tuple(found.get("causes", ())),  # type: ignore[arg-type]
        tuple(found.get("symptoms", ())),  # type: ignore[arg-type]
    )
