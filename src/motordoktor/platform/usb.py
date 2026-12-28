"""Explains why a USB adapter that is plugged in has no port."""

import sys
from pathlib import Path

# The chips in packaging/linux/70-motordoktor.rules
CHIPS = {
    "0403": ("6001", "6010", "6011", "6014", "6015"),
    "10c4": ("ea60", "ea70"),
    "1a86": ("5523", "7523"),
    "067b": ("2303",),
}


def missing_port(
    devices: Path = Path("/sys/bus/usb/devices"), processes: Path = Path("/proc")
) -> str | None:
    """Return "brltty" if that program has probably taken an adapter, "driver" if an adapter has
    no port for another reason, or None.

    brltty is for braille displays. On Ubuntu 22.04 and Mint 21 it takes the CH340 chip, which
    some displays use too: https://bugs.launchpad.net/bugs/1990189
    """
    if sys.platform != "linux":
        return None
    if not any(_is_adapter_without_port(device) for device in devices.glob("*")):
        return None
    names = (_read(process / "comm") for process in processes.glob("[0-9]*"))
    return "brltty" if "brltty" in names else "driver"


def _is_adapter_without_port(device: Path) -> bool:
    if _read(device / "idProduct") not in CHIPS.get(_read(device / "idVendor"), ()):
        return False
    return not any(device.glob("*:*/tty*"))


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:  # unplugged or finished in the meantime
        return ""
