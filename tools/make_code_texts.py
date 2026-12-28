"""Make the program's descriptions of fault codes from a fixed copy of OBDex.

    git clone https://github.com/foerbsnavi/OBDex FOLDER
    git -C FOLDER checkout COMMIT        (the one below)
    python -m tools.make_code_texts FOLDER

OBDex describes the general codes, but most of its texts also say how one maker uses a code: its
limits, its bulletins, and sometimes another meaning. On another make that would be wrong. So a
sentence, cause or symptom is only kept if every word in it is known to be general:

- A word with a capital letter must be on the list below, or be an ordinary word that starts the
  sentence. Names of makers, models and engines are not on it, so also those nobody thought of are
  left out.
- Numbers are only kept in codes and in the names of parts, such as "bank 1". Limits are a maker's.

Of a description, only the start is kept, up to the first sentence that is left out, since a later
one may refer to it. A sentence that says what the code means is kept anyway. Repair costs,
difficulty and how likely a cause is, are left out.
"""

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

COMMIT = "9ba1ffa"
SOURCE = "https://github.com/foerbsnavi/OBDex"
TARGET = Path(__file__).parents[1] / "src" / "motordoktor" / "data" / "codes.json"

# Chassis and body codes are left out. OBDex says that 276 of them are in no public list, and that
# makers use the numbers for different things. U3 is left out because the
# contents list of the standard, SAE J2012, says that the range is partly the makers' own.
USED = re.compile(r"P0|P2|P3[4-9]|U0")
# Found in none of the sources that OBDex gives for them, when a sample was checked by hand. See
# docs/obdex-check.md
UNCONFIRMED = {"P2262", "P246C"}
NO_MEANING = re.compile(r"not documented|no defined meaning|reserved", re.IGNORECASE)

# Abbreviations and units that say nothing about who made the car
GENERAL = frozenset(
    """A B C D E F G H I J K L M N O P X Y AC DC EGR DPF SCR NOx HC CO CO2 PM DEF MIL ECM PCM TCM
    ECU CAN LIN ABS ESC ESP TCS EPS BCM MAF MAP IAT ECT EGT CKP CMP TP APP VSS EVAP PCV PWM NTC PTC
    HV EV PTO CVT DCT O2 A/C AC/DC DC/DC DTC DTCs OBD ID RAM ROM EEPROM CPU LED GPF AdBlue Diesel
    Hall H-bridge ABS/ESC ECM/PCM hybrid/EV kPa""".split()
)
# Written like ordinary words, but also names of makers, models, engines, programs or places
NAMES = frozenset(
    """ram smart mini seat rover mack volt bolt focus transit escape compass explorer charger golf
    fusion edge ranger bronco maverick expedition navigator aviator journey pilot passport spark
    trax genesis accent sonic cruise titan leaf juke rogue sentra frontier pathfinder outback
    forester legacy ascent crosstrek mirage lancer outlander wrangler renegade gladiator patriot
    liberty avenger durango challenger viper caravan pacifica voyager corvette impala malibu
    traverse terrain sierra canyon acadia envoy yukon tahoe suburban colorado silverado equinox
    blazer escalade fiesta mustang taurus sprinter beetle passat jetta polo touareg tiguan caddy
    amarok gas stroke power flying continental spur super grand""".split()
)
ABOUT_MAKERS = re.compile(
    r"\b(makers?|carmakers?|automakers?|manufacturers?|brands?|bulletins?|public(ly)?|published|"
    r"documents?|documented|documentation|tables?|lists?|listed|patents?|regulations?|trucks?|"
    r"model years?|this one|dealers?|recall|suppliers?|sources?|reviewed)\b",
    re.IGNORECASE,
)
PART_NUMBER = re.compile(
    r"\b(bank|cylinder|cylinders|sensor|sensors|stage|row|injector|group|camshaft|gear|motor|"
    r"position|no\.) \d{1,2}\b",
    re.IGNORECASE,
)
CODE = re.compile(r"\b[PCBU][0-3][0-9A-F]{3}\b")
PLAIN = str.maketrans({0x2013: "-", 0x2014: "-", 0x2019: "'", 0x201C: '"', 0x201D: '"'})
WORD = re.compile(r"[^\W\d_][\w/\-]*")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"(])")


class Filter:
    def __init__(self, texts: list[str]) -> None:
        words = Counter(word for text in texts for word in re.findall(r"\b[a-z]+\b", text))
        self._ordinary = {word for word, times in words.items() if times >= 5} - NAMES

    def is_general(self, text: str) -> bool:
        text = PART_NUMBER.sub("bank", CODE.sub("code", text))
        text = re.sub(r"\bCO2\b|\bO2\b", "CO", text)
        if re.search(r"\d", text) or not text.isascii() or ABOUT_MAKERS.search(text):
            return False
        for number, match in enumerate(WORD.finditer(text)):
            word = match.group()
            if word in GENERAL or not any(c.isupper() for c in word):
                continue
            is_start = number == 0 and word[1:] == word[1:].lower()
            if not is_start or not self._is_ordinary(word):
                return False
        return True

    def _is_ordinary(self, word: str) -> bool:
        return all(part.lower() in self._ordinary for part in re.split(r"[-/]", word) if part)

    def description(self, code: str, text: str) -> str:
        kept = []
        is_start = True
        for sentence in SENTENCE_END.split(" ".join(plain(text).split())):
            is_start = is_start and self.is_general(sentence)
            meaning = re.match(rf"{code} (means|is set|is stored|reports|indicates) ", sentence)
            if is_start or (meaning and self.is_general(sentence)):
                kept.append(sentence)
        return " ".join(kept)


def plain(text: str) -> str:
    return text.translate(PLAIN)


def convert(entries: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    everything = []
    for entry in entries:
        everything.append(entry["description"]["en"])
        everything += [cause["label"]["en"] for cause in entry.get("common_causes", [])]
    keep = Filter(everything)
    result: dict[str, dict[str, Any]] = {}
    for entry in sorted(entries, key=lambda entry: str(entry["code"])):
        code = entry["code"]
        if not USED.match(code) or code in UNCONFIRMED or NO_MEANING.search(entry["title"]["en"]):
            continue
        causes = [plain(cause["label"]["en"]) for cause in entry.get("common_causes", [])]
        symptoms = [plain(symptom["en"]) for symptom in entry.get("symptoms", [])]
        text = {
            "title": plain(entry["title"]["en"]),
            "text": keep.description(code, entry["description"]["en"]),
            "causes": [cause for cause in causes if keep.is_general(cause)],
            "symptoms": [symptom for symptom in symptoms if keep.is_general(symptom)],
        }
        result[code] = {name: value for name, value in text.items() if value}
    return result


def main() -> None:
    folder = Path(sys.argv[1])
    git = ["git", "-C", str(folder)]
    commit = subprocess.check_output([*git, "rev-parse", "HEAD"], text=True).strip()
    changed = subprocess.check_output([*git, "status", "--porcelain"], text=True)
    if not commit.startswith(COMMIT) or changed:
        raise SystemExit(f"This is not an unchanged copy of {COMMIT}")
    date = subprocess.check_output([*git, "log", "-1", "--format=%cs"], text=True).strip()
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    entries: list[dict[str, Any]] = []
    for path in sorted((folder / "data" / "generic").glob("*.yaml")):
        entries += yaml.load(path.read_text(encoding="utf-8"), Loader=loader)
    codes = convert(entries)
    about = {"source": SOURCE, "commit": commit, "date": date, "licence": "CC0-1.0"}
    # One line for each code, so that a new version can be compared with this one
    lines = [f"{json.dumps(code)}: {json.dumps(text)}" for code, text in codes.items()]
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(
        f'{{"about": {json.dumps(about)},\n"codes": {{\n' + ",\n".join(lines) + "\n}}\n",
        encoding="utf-8",
    )
    print(f"{len(codes)} codes, {TARGET.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
