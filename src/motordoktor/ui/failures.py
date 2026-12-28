"""The text for each kind of failure."""

from motordoktor.diagnostics.results import (
    CanError,
    Disconnected,
    Failure,
    Garbled,
    NoAnswer,
    NotRecorded,
    NotSupported,
)
from motordoktor.i18n.translator import Translator

TEXTS: dict[type, str] = {
    NotSupported: "failure.not_supported",
    NoAnswer: "failure.no_answer",
    Garbled: "failure.garbled",
    CanError: "failure.can_error",
    Disconnected: "failure.disconnected",
    NotRecorded: "failure.not_recorded",
}


def failure_key(failure: Failure) -> str:
    if isinstance(failure, NoAnswer) and failure.car_is_there:
        return "failure.not_answered"
    if isinstance(failure, Disconnected) and failure.reason:
        return f"failure.port.{failure.reason}"
    return TEXTS[type(failure)]


def explain(failure: Failure, translate: Translator) -> str:
    return translate(failure_key(failure))
