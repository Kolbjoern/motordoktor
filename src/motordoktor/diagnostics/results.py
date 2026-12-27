"""The possible results of a request. A missing answer is never shown as an empty one."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Value[T]:
    value: T


@dataclass(frozen=True, slots=True)
class NotSupported:
    """The control unit says that it does not support the request."""


@dataclass(frozen=True, slots=True)
class NoAnswer:
    """Nothing useful came back."""

    detail: str = ""


@dataclass(frozen=True, slots=True)
class Garbled:
    """Something came back, but it cannot be trusted."""

    detail: str


@dataclass(frozen=True, slots=True)
class Disconnected:
    detail: str = ""


type Failure = NotSupported | NoAnswer | Garbled | Disconnected
type Result[T] = Value[T] | Failure
