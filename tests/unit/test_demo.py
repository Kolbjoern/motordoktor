"""The built-in demo is an ordinary connection to a made-up car."""

from pathlib import Path

from motordoktor.diagnostics.results import Value
from motordoktor.services.session import Session
from tests.helpers import read_log, sent

EXPECTED = {"7E8": Value(("P0401", "P2463", "P0671")), "7E9": Value(("U0100",))}


def test_demo_codes_go_the_normal_way(tmp_path: Path) -> None:
    session = Session(tmp_path)
    assert session.connect_demo() is None
    assert session.read_stored_codes() == EXPECTED
    assert session.read_stored_codes() == EXPECTED
    session.close()
    records = read_log(tmp_path)
    assert records[0]["connection"] == "demo"
    assert sent(records)[-2:] == ["03", "03"]


def test_can_connect_again(tmp_path: Path) -> None:
    session = Session(tmp_path)
    assert session.connect_demo() is None
    session.cancel()
    session.disconnect()
    assert session.connect_demo() is None
    assert session.read_stored_codes() == EXPECTED
    session.close()
