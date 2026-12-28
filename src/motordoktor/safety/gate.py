"""The safety gate: the only way to make something that can be sent.

A connection accepts nothing but an `ApprovedCommand`, and an `ApprovedCommand` cannot be made
from text that is not on the lists below. There is no way around it, not even in test tools.
"""

import re
from dataclasses import dataclass

# Adapter commands, from the ELM327 data sheet (ELM327DSL) and OBDLink's manual (FRPM). None of them
# changes anything permanently: `SP 0` is documented not to write to EEPROM, unlike `SP 00`, and
# `M0` stops the adapter from saving the protocol it finds.
ADAPTER_COMMANDS = frozenset(
    {
        "ATZ",  # reset
        "ATE0",  # echo off
        "ATL0",  # linefeeds off
        "ATS0",  # spaces off
        "ATH1",  # headers on, to see which control unit answers
        "ATM0",  # do not save the protocol
        "ATSP0",  # find the protocol automatically
        "ATDPN",  # show the protocol number
        "ATI",  # show the name, without a reset
        "ATRV",  # show the voltage
        "STDI",  # show the name of an OBDLink adapter. Others answer "?"
    }
)

# Read-only OBD-II services. Service 04 (clear codes) is deliberately missing.
CAR_REQUESTS = re.compile(
    r"01[0-9A-F]{2}"  # live data and status
    r"|02[0-9A-F]{4}"  # freeze frame: value and frame number
    r"|03|07|0A"  # stored, pending and permanent codes
    r"|09[0-9A-F]{2}"  # vehicle information
)


class BlockedCommandError(Exception):
    """The command is not on an approved list. Nothing was sent."""

    def __init__(self, text: str) -> None:
        super().__init__(f"Blocked by the safety gate: {text!r}")
        self.text = text


@dataclass(frozen=True, slots=True)
class ApprovedCommand:
    """A command that passed the gate.

    The text must match exactly. An adapter ignores spaces and control characters, and repeats
    the previous command when it gets an empty one, so nothing is cleaned up or guessed here.
    """

    text: str

    def __post_init__(self) -> None:
        if self.text not in ADAPTER_COMMANDS and not CAR_REQUESTS.fullmatch(self.text):
            raise BlockedCommandError(self.text)
