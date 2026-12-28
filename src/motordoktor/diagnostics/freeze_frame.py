"""Reads what the car measured when it stored a fault code (service 02).

Only frame 0, which is the one every car has. The others are up to the maker.
"""

from dataclasses import dataclass, field

from motordoktor.adapter.elm327 import Elm327, Reply
from motordoktor.diagnostics.answers import DataByUnit, decode_answers
from motordoktor.diagnostics.codes import format_code
from motordoktor.diagnostics.results import Failure, NoAnswer, Result, Value
from motordoktor.diagnostics.vehicle import BLOCK, ask

CODE = 0x02  # the code that the frame belongs to. Zero means that there is no frame
ODOMETER = 0xA6  # not asked for: together with other things, it could tell whose car it is


@dataclass(frozen=True, slots=True)
class FreezeFrame:
    code: str  # empty when the control unit says that it has no freeze frame
    values: dict[int, Result[bytes]] = field(default_factory=dict)


type FramesByUnit = dict[str, Result[FreezeFrame]]


def read_freeze_frames(adapter: Elm327, found: FramesByUnit, raw: dict[str, str]) -> Failure | None:
    """Fill in `found`, so that what was read is kept if the connection is lost.

    Returns why not everything could be read.
    """

    def read(number: int, length: int | None = None) -> DataByUnit | Failure:
        request = f"02{number:02X}00"
        reply = ask(adapter, request)
        raw[request] = "\r".join(adapter.last_lines)
        if not isinstance(reply, Reply):
            return reply
        return decode_answers(reply, bytes([0x42, number, 0]), length)

    codes = read(CODE, 2)
    if not isinstance(codes, dict):
        return codes
    frames: dict[str, FreezeFrame] = {}
    for unit, answer in codes.items():
        if not isinstance(answer, Value):
            found[unit] = answer
            continue
        frame = FreezeFrame(format_code(*answer.value) if any(answer.value) else "")
        found[unit] = Value(frame)
        if frame.code:
            frames[unit] = frame

    supported: dict[str, set[int]] = {unit: set() for unit in frames}
    for first in range(0, 0x100, BLOCK):
        waiting = [unit for unit in frames if not first or first in supported[unit]]
        if not waiting:
            break
        block = read(first, 4)
        if not isinstance(block, dict):
            return block
        for unit in waiting:
            answer = block.get(unit, NoAnswer())
            if not isinstance(answer, Value):
                return answer
            bits = int.from_bytes(answer.value)
            supported[unit] |= {first + n for n in range(1, BLOCK + 1) if bits >> (BLOCK - n) & 1}

    for number in sorted(set().union(*supported.values())):
        if number in (CODE, ODOMETER) or not number % BLOCK:
            continue
        answers = read(number)
        if isinstance(answers, NoAnswer) and not answers.car_is_there:
            return answers  # the car has stopped answering, so the rest would only take time
        for unit, frame in frames.items():
            if number in supported[unit]:
                missing = answers.get(unit, NoAnswer()) if isinstance(answers, dict) else answers
                frame.values[number] = missing
    return None
