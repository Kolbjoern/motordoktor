"""Reads what the car says about itself: the VIN, and which values it supports."""

import re
from dataclasses import dataclass, field

from motordoktor.adapter.elm327 import AdapterInfo, Elm327, Reply
from motordoktor.connection.base import NoRecordedAnswerError
from motordoktor.diagnostics.results import (
    Failure,
    Garbled,
    NotRecorded,
    NotSupported,
    Result,
    Value,
)

VIN = re.compile(rb"[A-HJ-NPR-Z0-9]{17}")  # never I, O or Q
VIN_REQUEST = 0x02
BLOCK = 0x20  # each answer covers this many values. The last one says if there is another block

type VinByUnit = dict[str, Result[str]]


@dataclass(frozen=True, slots=True)
class SupportedValues:
    """The live values (service 01) that each control unit says it supports."""

    by_unit: dict[str, frozenset[int]] = field(default_factory=dict)
    is_complete: bool = True  # otherwise, a value that is missing here may still be supported

    def has(self, value: int) -> bool | None:
        """Return None if it is not known."""
        if any(value in values for values in self.by_unit.values()):
            return True
        return False if self.is_complete and self.by_unit else None


@dataclass(frozen=True, slots=True)
class VehicleInfo:
    adapter: AdapterInfo
    protocol: str
    supported: SupportedValues
    vin: VinByUnit | Failure


def read_vehicle(adapter: Elm327) -> VehicleInfo:
    supported = read_supported(adapter)
    return VehicleInfo(adapter.info, adapter.protocol, supported, read_vin(adapter))


def ask(adapter: Elm327, request: str) -> Reply | Failure:
    try:
        return adapter.request(request)
    except NoRecordedAnswerError as error:  # a replay of a log from an older version
        return NotRecorded(str(error))


def read_supported(adapter: Elm327) -> SupportedValues:
    found: dict[str, frozenset[int]] = {}
    is_complete = True
    for first in range(0, 0x100, BLOCK):
        waiting = {unit for unit, values in found.items() if first in values}
        if first and not waiting:
            break
        # The adapter had to ask the first question to find the car
        reply = ask(adapter, f"01{first:02X}") if first else adapter.first_reply
        if not isinstance(reply, Reply):
            is_complete = False
            break
        answers = decode_supported(reply, 0x01, first)
        is_complete = is_complete and not reply.damaged and waiting <= answers.keys()
        for unit, values in answers.items():
            found[unit] = found.get(unit, frozenset()) | values
    return SupportedValues(found, is_complete)


def decode_supported(reply: Reply, service: int, first: int) -> dict[str, frozenset[int]]:
    """Four bytes, where the highest bit is the value after `first`."""
    return {
        message.unit: frozenset(
            first + number
            for number in range(1, BLOCK + 1)
            if int.from_bytes(message.data[2:6]) >> (BLOCK - number) & 1
        )
        for message in reply.messages
        if len(message.data) == 6 and message.data[:2] == bytes([service + 0x40, first])
    }


def read_vin(adapter: Elm327) -> VinByUnit | Failure:
    # Some cars only give the VIN, and not the list. Then it is asked for anyway
    listed = ask(adapter, "0900")
    if isinstance(listed, Reply) and not listed.damaged:
        units = decode_supported(listed, 0x09, 0)
        if units and not any(VIN_REQUEST in values for values in units.values()):
            return NotSupported()
    return ask_vin(adapter)


def ask_vin(adapter: Elm327) -> VinByUnit | Failure:
    reply = ask(adapter, f"09{VIN_REQUEST:02X}")
    return decode_vin(reply) if isinstance(reply, Reply) else reply


def different_vins(vin: VinByUnit | Failure) -> tuple[str, ...]:
    """Every VIN that a control unit gave. Normally one, or none."""
    results = vin.values() if isinstance(vin, dict) else ()
    return tuple(sorted({result.value for result in results if isinstance(result, Value)}))


def decode_vin(reply: Reply) -> VinByUnit:
    by_unit: dict[str, list[bytes]] = {}
    for message in reply.messages:
        by_unit.setdefault(message.unit, []).append(message.data)
    results: VinByUnit = {
        unit: _decode_unit(messages, reply.is_can) for unit, messages in by_unit.items()
    }
    return results | {unit: Garbled(reason) for unit, reason in reply.damaged.items()}


def _decode_unit(messages: list[bytes], is_can: bool) -> Result[str]:
    parts: dict[int, bytes] = {}
    for data in messages:
        if data[:2] == b"\x7f\x09":
            return NotSupported()
        if data[:2] != b"\x49\x02" or len(data) < 4:
            return Garbled("Unexpected answer to the request for the VIN")
        parts[data[2]] = data[3:]
    if not is_can and sorted(parts) != [1, 2, 3, 4, 5]:  # four characters in each
        return Garbled("Part of the VIN is missing")
    text = b"".join(parts[number] for number in sorted(parts)).strip(b"\0")
    if not VIN.fullmatch(text):
        return Garbled("Not a valid VIN")
    return Value(text.decode("ascii"))
