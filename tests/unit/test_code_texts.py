"""No code may get another make's description, and what is unknown must be said to be unknown."""

import json
import re

import pytest

from motordoktor.diagnostics.code_texts import FILE, find_text, is_makers_own, source
from motordoktor.i18n.translator import Translator, load_texts
from motordoktor.ui.codes_view import describe_meaning
from motordoktor.ui.reading_view import explain_code

CONTENT = json.loads(FILE.read_text(encoding="utf-8"))
CODES: dict[str, dict[str, object]] = CONTENT["codes"]

# Written independently of the filter in tools/make_code_texts.py
MAKERS = """Abarth Acura Alfa Allison Audi Bentley BMW Bosch Buick BYD Cadillac Caterpillar
Chevrolet Chevy Chrysler Citroen Citroën Cummins Cupra Dacia Daewoo Daihatsu Daimler Delphi Denso
Detroit Deutz Dodge Duramax EcoBoost Ferrari Fiat Ford Freightliner Genesis GM GMC Hino Holden Honda
Hummer Hyundai Infiniti International Isuzu Iveco Jaguar Jeep Kenworth Kia Lada Lancia Lexus Lincoln
Mack MAN Maserati Mazda Mercedes Mini Mitsubishi Navistar Nissan Opel Paccar Perkins Peterbilt
Peugeot
Pontiac Porsche Powerstroke Ram Renault Rover Saab Saturn Scania Scion SEAT Siemens Skoda Škoda
Smart SsangYong Stellantis Subaru Suzuki Tesla Toyota Triton Vauxhall Volkswagen Volvo VW""".split()
NAMED = re.compile(rf"\b({'|'.join(MAKERS)}|TDI|TSI|HDi|CDI|D-4D|TSB|NHTSA|bulletin)\b")


def test_no_maker_is_named() -> None:
    assert len(CODES) > 8000
    found = {
        code: NAMED.findall(json.dumps(entry).replace("Ram Air", ""))
        for code, entry in CODES.items()
    }
    assert not {code: names for code, names in found.items() if names}


def test_only_general_ranges_are_described() -> None:
    assert {code[:2] for code in CODES} == {"P0", "P2", "P3", "U0"}
    assert not [code for code in CODES if is_makers_own(code)]
    assert all(re.fullmatch(r"[PU][0-3][0-9A-F]{3}", code) for code in CODES)
    assert all(entry["title"] for entry in CODES.values())


@pytest.mark.parametrize(
    "code",
    ["P1000", "P1351", "P1FFF", "P3000", "P3399", "U1000", "U2100", "B1000", "B2FFF", "C1201"],
)
def test_makers_own_codes_are_never_described(code: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(CODES, code, {"title": "Wrong"})
    monkeypatch.setattr("motordoktor.diagnostics.code_texts._read", lambda: (source(), CODES))
    assert is_makers_own(code) and find_text(code) is None


@pytest.mark.parametrize("code", ["P0FFF", "U0FFF", "U3000", "B0001", "B3000", "C0035", "C3000"])
def test_unknown_codes(code: str) -> None:
    assert not is_makers_own(code) and find_text(code) is None


@pytest.mark.parametrize("code", ["P2262", "P246C"])
def test_what_could_not_be_confirmed_is_left_out(code: str) -> None:
    assert find_text(code) is None


@pytest.mark.parametrize("language", ["nb", "en"])
def test_what_is_shown(language: str) -> None:
    texts = load_texts(language)
    translate = Translator(language)
    assert describe_meaning("P1351", "", translate) == texts["codes.makers_own"]
    assert describe_meaning("U0FFF", "", translate) == texts["codes.unknown"]
    for code in ("P1351", "U0FFF"):
        shown = "\n".join(explain_code(code, "", translate))
        assert texts["codes.causes"] not in shown and "OBDex" not in shown
    own = "\n".join(explain_code("P1351", "Glow plug relay", translate))
    assert "Glow plug relay" in own and texts["codes.makers_own"] in own  # still marked

    known = "\n".join(explain_code("P2463", "", translate))
    assert "Soot" in known and texts["codes.causes"] in known and texts["codes.symptoms"] in known


def test_source_and_licence_are_known() -> None:
    assert source().licence == "CC0-1.0" and re.fullmatch("[0-9a-f]{40}", source().commit)
