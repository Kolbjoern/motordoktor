"""What is read together with the fault codes."""

from dataclasses import dataclass, field

from motordoktor.diagnostics.answers import DataByUnit
from motordoktor.diagnostics.freeze_frame import FramesByUnit
from motordoktor.diagnostics.results import Failure


@dataclass(frozen=True, slots=True)
class Details:
    status: DataByUnit | Failure
    frames: FramesByUnit = field(default_factory=dict)
    frames_problem: Failure | None = None  # why some or all of the freeze frame is missing
