"""Reads fault codes (OBD-II services 03, 07 and 0A)."""

from motordoktor.adapter.elm327 import Elm327, Reply
from motordoktor.diagnostics.results import (
    Failure,
    Garbled,
    NoAnswer,
    NotSupported,
    Result,
    Value,
)

# Permanent codes can only be removed by the car itself, after it has tested the repair
SERVICES = {"stored": "03", "pending": "07", "permanent": "0A"}
SYSTEMS = "PCBU"  # powertrain, chassis, body, network

NEGATIVE_ANSWER = 0x7F
NOT_SUPPORTED_REASONS = (0x10, 0x11, 0x12)
RESPONSE_PENDING = 0x78

type CodesByUnit = dict[str, Result[tuple[str, ...]]]
type Codes = dict[str, CodesByUnit | Failure]  # for each of the kinds above


def format_code(first: int, second: int) -> str:
    """The two highest bits are the system, and the rest are the four digits."""
    return f"{SYSTEMS[first >> 6]}{first >> 4 & 0b11}{first & 0x0F:X}{second:02X}"


def read_codes(adapter: Elm327, kind: str) -> CodesByUnit | Failure:
    """Return the codes for each control unit that answered.

    The result for a unit is only an empty list when the unit itself says that it has no codes.
    """
    service = SERVICES[kind]
    reply = adapter.request(service)
    return decode_codes(reply, int(service, 16)) if isinstance(reply, Reply) else reply


def decode_codes(reply: Reply, service: int) -> CodesByUnit:
    by_unit: dict[str, list[bytes]] = {}
    for message in reply.messages:
        by_unit.setdefault(message.unit, []).append(message.data)
    results: CodesByUnit = {
        unit: _decode_unit(messages, service, reply.is_can) for unit, messages in by_unit.items()
    }
    # Last, so that a damaged message is never hidden by a good one from the same unit
    return results | {unit: Garbled(reason) for unit, reason in reply.damaged.items()}


def _decode_unit(messages: list[bytes], service: int, is_can: bool) -> Result[tuple[str, ...]]:
    codes: list[str] = []
    answered = False
    failure: Failure | None = None
    for data in messages:
        if data[0] == NEGATIVE_ANSWER and len(data) >= 3 and data[1] == service:
            if data[2] in NOT_SUPPORTED_REASONS:
                failure = NotSupported()
            elif data[2] != RESPONSE_PENDING:
                failure = NoAnswer(f"Refused with reason {data[2]:02X}")
            continue
        if data[0] != service + 0x40:
            return Garbled(f"Unexpected answer: {data.hex(' ')}")
        pairs = data[1:]
        if is_can:  # CAN has the number of codes in front of them
            if len(data) < 2 or len(data) != 2 + 2 * data[1]:
                return Garbled(f"Wrong number of codes: {data.hex(' ')}")
            pairs = data[2:]
        elif len(pairs) != 6:  # the older protocols always send three, filled up with zeros
            return Garbled(f"Wrong message length: {data.hex(' ')}")
        for first, second in zip(pairs[::2], pairs[1::2], strict=True):
            if first or second:
                codes.append(format_code(first, second))
            elif is_can:
                return Garbled(f"Empty code: {data.hex(' ')}")
        answered = True
    if failure:
        return failure
    return Value(tuple(codes)) if answered else NoAnswer("The control unit was not ready")
