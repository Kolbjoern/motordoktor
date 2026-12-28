"""The warning light and the car's own tests (service 01, value 01).

The bits are from "Service 01 PID 01" in Wikipedia's "OBD-II PIDs", read 2026-12-28.
"""

from dataclasses import dataclass

from motordoktor.adapter.elm327 import Elm327, Reply
from motordoktor.diagnostics.answers import DataByUnit, decode_answers
from motordoktor.diagnostics.results import Failure
from motordoktor.diagnostics.vehicle import ask

REQUEST = "0101"
LENGTH = 4

# The names are the ends of text keys, "test.…". Reserved bits are left out
COMMON = {0: "misfire", 1: "fuel_system", 2: "components"}
PETROL = {
    0: "catalyst",
    1: "heated_catalyst",
    2: "evaporation",
    3: "secondary_air",
    4: "petrol_filter",
    5: "oxygen_sensor",
    6: "oxygen_sensor_heater",
    7: "egr",
}
DIESEL = {
    0: "nmhc_catalyst",
    1: "nox",
    3: "boost",
    5: "exhaust_sensor",
    6: "particulate_filter",
    7: "egr",
}


@dataclass(frozen=True, slots=True)
class Status:
    is_light_on: bool
    code_count: int
    is_diesel: bool
    tests: dict[str, bool]  # those the car has, and whether each is finished


def read_status(adapter: Elm327) -> DataByUnit | Failure:
    reply = ask(adapter, REQUEST)
    return decode_answers(reply, b"\x41\x01", LENGTH) if isinstance(reply, Reply) else reply


def decode_status(data: bytes) -> Status:
    light, common, supported, unfinished = data
    is_diesel = bool(common & 0x08)
    # A set bit in the last byte, or in the upper half of the common one, means not finished
    tests = {name: not common >> (bit + 4) & 1 for bit, name in COMMON.items() if common >> bit & 1}
    for bit, name in (DIESEL if is_diesel else PETROL).items():
        if supported >> bit & 1:
            tests[name] = not unfinished >> bit & 1
    return Status(bool(light & 0x80), light & 0x7F, is_diesel, tests)
