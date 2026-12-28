"""Sorts the answers to one question about a value by control unit."""

from motordoktor.adapter.elm327 import Reply
from motordoktor.diagnostics.codes import (
    NEGATIVE_ANSWER,
    NOT_SUPPORTED_REASONS,
    RESPONSE_PENDING,
)
from motordoktor.diagnostics.results import Garbled, NoAnswer, NotSupported, Result, Value

type DataByUnit = dict[str, Result[bytes]]


def decode_answers(reply: Reply, start: bytes, length: int | None = None) -> DataByUnit:
    """Return what comes after `start`, which is the service + 0x40 and what was asked for."""
    results: DataByUnit = {}
    for message in reply.messages:
        result = _decode(message.data, start, length)
        earlier = results.get(message.unit)
        is_only_waiting = isinstance(earlier, NoAnswer)
        if earlier is None or is_only_waiting:
            results[message.unit] = result
        elif result != earlier and not isinstance(result, NoAnswer):
            results[message.unit] = Garbled("Different answers from the same control unit")
    # Last, so that a damaged message is never hidden by a good one from the same unit
    return results | {unit: Garbled(reason) for unit, reason in reply.damaged.items()}


def _decode(data: bytes, start: bytes, length: int | None) -> Result[bytes]:
    if len(data) >= 3 and data[0] == NEGATIVE_ANSWER and data[1] == start[0] - 0x40:
        if data[2] in NOT_SUPPORTED_REASONS:
            return NotSupported()
        if data[2] == RESPONSE_PENDING:
            return NoAnswer("The control unit was not ready")
        return NoAnswer(f"Refused with reason {data[2]:02X}")
    if data[: len(start)] != start:
        return Garbled(f"Unexpected answer: {data.hex(' ')}")
    content = data[len(start) :]
    if not content or (length is not None and len(content) != length):
        return Garbled(f"Wrong message length: {data.hex(' ')}")
    return Value(content)
