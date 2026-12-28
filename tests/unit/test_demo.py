"""The built-in demo is an ordinary connection to a made-up car."""

from pathlib import Path

from motordoktor.diagnostics.results import Value
from motordoktor.diagnostics.vehicle import VehicleInfo
from motordoktor.services.session import Session
from tests.helpers import read_log, read_stored, sent

EXPECTED = {"7E8": Value(("P0401", "P2463", "P0671", "P1351")), "7E9": Value(("U0100", "U0FFF"))}


def test_demo_codes_go_the_normal_way(tmp_path: Path) -> None:
    session = Session(tmp_path)
    assert isinstance(session.connect_demo(), VehicleInfo)
    assert read_stored(session) == EXPECTED
    assert read_stored(session) == EXPECTED
    session.close()
    records = read_log(tmp_path)
    assert records[0]["connection"] == "demo"
    assert sent(records)[-6:] == ["03", "07", "0A"] * 2


def test_can_connect_again(tmp_path: Path) -> None:
    session = Session(tmp_path)
    assert isinstance(session.connect_demo(), VehicleInfo)
    session.cancel()
    session.disconnect()
    assert isinstance(session.connect_demo(), VehicleInfo)
    assert read_stored(session) == EXPECTED
    session.close()
