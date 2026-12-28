"""How the values that a car can report are read (services 01 and 02 use the same ones).

The formulas are the same in Wikipedia's "OBD-II PIDs", read 2026-12-28, and in OBDex.
"""

from collections.abc import Callable
from dataclasses import dataclass

type Formula = Callable[[int], float]


@dataclass(frozen=True, slots=True)
class Definition:
    length: int  # in bytes. All of them together are one number
    unit: str
    decimals: int
    formula: Formula


def _same(x: int) -> float:
    return x


def _percent(x: int) -> float:
    return x * 100 / 255


def _around_zero(x: int) -> float:
    return x * 100 / 128 - 100


def _temperature(x: int) -> float:
    return x - 40


def _torque(x: int) -> float:
    return x - 125


DEFINITIONS = {
    0x04: Definition(1, "%", 0, _percent),
    0x05: Definition(1, "°C", 0, _temperature),
    0x06: Definition(1, "%", 1, _around_zero),
    0x07: Definition(1, "%", 1, _around_zero),
    0x08: Definition(1, "%", 1, _around_zero),
    0x09: Definition(1, "%", 1, _around_zero),
    0x0A: Definition(1, "kPa", 0, lambda x: x * 3),
    0x0B: Definition(1, "kPa", 0, _same),
    0x0C: Definition(2, "rpm", 0, lambda x: x / 4),
    0x0D: Definition(1, "km/h", 0, _same),
    0x0E: Definition(1, "°", 1, lambda x: x / 2 - 64),
    0x0F: Definition(1, "°C", 0, _temperature),
    0x10: Definition(2, "g/s", 1, lambda x: x / 100),
    0x11: Definition(1, "%", 0, _percent),
    0x1F: Definition(2, "s", 0, _same),
    0x21: Definition(2, "km", 0, _same),
    0x22: Definition(2, "kPa", 0, lambda x: x * 0.079),
    0x23: Definition(2, "kPa", 0, lambda x: x * 10),
    0x2C: Definition(1, "%", 0, _percent),
    0x2D: Definition(1, "%", 1, _around_zero),
    0x2E: Definition(1, "%", 0, _percent),
    0x2F: Definition(1, "%", 0, _percent),
    0x30: Definition(1, "", 0, _same),
    0x31: Definition(2, "km", 0, _same),
    0x33: Definition(1, "kPa", 0, _same),
    0x3C: Definition(2, "°C", 0, lambda x: x / 10 - 40),
    0x3D: Definition(2, "°C", 0, lambda x: x / 10 - 40),
    0x3E: Definition(2, "°C", 0, lambda x: x / 10 - 40),
    0x3F: Definition(2, "°C", 0, lambda x: x / 10 - 40),
    0x42: Definition(2, "V", 1, lambda x: x / 1000),
    0x43: Definition(2, "%", 0, _percent),
    0x44: Definition(2, "λ", 2, lambda x: x * 2 / 65536),
    0x45: Definition(1, "%", 0, _percent),
    0x46: Definition(1, "°C", 0, _temperature),
    0x47: Definition(1, "%", 0, _percent),
    0x49: Definition(1, "%", 0, _percent),
    0x4A: Definition(1, "%", 0, _percent),
    0x4C: Definition(1, "%", 0, _percent),
    0x4D: Definition(2, "min", 0, _same),
    0x4E: Definition(2, "min", 0, _same),
    0x59: Definition(2, "kPa", 0, lambda x: x * 10),
    0x5A: Definition(1, "%", 0, _percent),
    0x5C: Definition(1, "°C", 0, _temperature),
    0x5D: Definition(2, "°", 1, lambda x: x / 128 - 210),
    0x5E: Definition(2, "l/h", 1, lambda x: x / 20),
    0x61: Definition(1, "%", 0, _torque),
    0x62: Definition(1, "%", 0, _torque),
    0x63: Definition(2, "Nm", 0, _same),
}


def decode_value(number: int, data: bytes) -> float | None:
    """Return None if the value is not known here, or has the wrong length."""
    definition = DEFINITIONS.get(number)
    if definition is None or len(data) != definition.length:
        return None
    return definition.formula(int.from_bytes(data))
