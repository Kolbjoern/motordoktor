"""Finding USB adapters, and explaining why one has no port."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from motordoktor.connection.ports import find_usb_ports
from motordoktor.platform.usb import CHIPS, missing_port

RULES = Path(__file__).parents[2] / "packaging" / "linux" / "70-motordoktor.rules"


def test_only_usb_ports_and_the_last_one_first(monkeypatch: pytest.MonkeyPatch) -> None:
    def port(device: str, vid: int | None, product: str | None = None) -> SimpleNamespace:
        return SimpleNamespace(
            device=device, vid=vid, pid=0x6015, product=product, description="USB Serial"
        )

    found = [port("/dev/ttyS0", None), port("/dev/ttyUSB1", 0x0403, "OBDLink EX")]
    found.append(port("/dev/ttyUSB0", 0x1A86))
    monkeypatch.setattr("serial.tools.list_ports.comports", lambda: found)
    assert [p.name for p in find_usb_ports()] == ["USB Serial", "OBDLink EX"]
    assert [p.name for p in find_usb_ports("0403:6015")] == ["OBDLink EX", "USB Serial"]


def device(root: Path, vendor: str = "1a86", product: str = "7523", port: bool = False) -> None:
    folder = root / "1-1"
    (folder / "1-1:1.0" / ("ttyUSB0" if port else "x")).mkdir(parents=True)
    (folder / "idVendor").write_text(vendor + "\n")
    (folder / "idProduct").write_text(product + "\n")


@pytest.fixture
def processes(tmp_path: Path) -> Path:
    folder = tmp_path / "proc"
    (folder / "12").mkdir(parents=True)
    (folder / "12" / "comm").write_text("brltty\n")
    return folder


def test_adapter_without_a_port(tmp_path: Path, processes: Path) -> None:
    device(tmp_path / "usb")
    assert missing_port(tmp_path / "usb", processes) == "brltty"
    assert missing_port(tmp_path / "usb", tmp_path / "nothing") == "driver"


def test_nothing_to_explain(tmp_path: Path, processes: Path) -> None:
    assert missing_port(tmp_path / "nothing", processes) is None
    device(tmp_path / "other", vendor="046d")
    assert missing_port(tmp_path / "other", processes) is None
    device(tmp_path / "works", port=True)
    assert missing_port(tmp_path / "works", processes) is None


def test_the_same_chips_as_in_the_usb_rule() -> None:
    text = RULES.read_text(encoding="utf-8")
    for vendor, products in CHIPS.items():
        assert f'ATTRS{{idVendor}}=="{vendor}", ATTRS{{idProduct}}=="{"|".join(products)}"' in text
    assert text.count("idVendor") == len(CHIPS)
