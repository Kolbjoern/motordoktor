"""Finds USB adapters. Opens nothing."""

from dataclasses import dataclass

from serial.tools import list_ports


@dataclass(frozen=True, slots=True)
class UsbPort:
    device: str
    name: str  # what the adapter calls itself, or the chip's name
    kind: str  # the USB numbers of maker and product, which stay the same in another socket


def find_usb_ports(last_kind: str = "") -> list[UsbPort]:
    """Return the USB ports, with the kind of adapter that worked last first."""
    ports = [
        UsbPort(port.device, port.product or port.description, f"{port.vid:04x}:{port.pid:04x}")
        for port in list_ports.comports()
        if port.vid is not None and port.pid is not None
    ]
    return sorted(ports, key=lambda port: (port.kind != last_kind, port.device))
