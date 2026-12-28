"""Which saved car is connected, and when the user must say it."""

import pytest

from motordoktor.services.identify import (
    MAKES,
    Ask,
    Known,
    New,
    identify,
    is_usual_vin,
    make_from_vin,
    suggested_name,
    tidy_vin,
)
from motordoktor.storage.history import Car
from tests.cars import VIN_A, VIN_B, VIN_C

A, B = Car("a", "A", VIN_A), Car("b", "B", VIN_B)
TYPED = Car("t", "Typed in without a VIN")


@pytest.mark.parametrize(
    ("vins", "selected", "cars", "expected"),
    [
        ((VIN_A,), None, [A, B, TYPED], Known(A)),
        ((VIN_A,), A, [A, B, TYPED], Known(A)),
        ((VIN_A,), B, [A, B], Known(A)),
        ((VIN_A,), TYPED, [A, TYPED], Known(A)),
        ((VIN_C,), None, [], New(VIN_C)),
        ((VIN_C,), None, [A, B], New(VIN_C)),
        ((VIN_C,), None, [A, TYPED], Ask("new_vin", (TYPED,), VIN_C)),
        ((VIN_C,), TYPED, [A, TYPED], Ask("new_vin", (TYPED,), VIN_C)),
        ((VIN_C,), A, [A, TYPED], Ask("other_new_car", (TYPED,), VIN_C)),
        ((VIN_C,), A, [A, B], Ask("other_new_car", (), VIN_C)),
        ((), None, [], Ask("no_vin", ())),
        ((), A, [A, B, TYPED], Ask("no_vin", (A, B, TYPED))),
        ((VIN_A, VIN_C), None, [A, B, TYPED], Ask("several_vins", (A, TYPED))),
    ],
)
def test_identify(
    vins: tuple[str, ...], selected: Car | None, cars: list[Car], expected: object
) -> None:
    assert identify(vins, selected, cars) == expected


def test_make() -> None:
    assert make_from_vin(VIN_A) == "Toyota"
    assert make_from_vin(VIN_B) == "Volkswagen"
    assert make_from_vin("ZZZ" + VIN_A[3:]) == ""
    codes = [code for group in MAKES.values() for code in group.split()]
    assert len(codes) == len(set(codes)) and all(len(code) == 3 for code in codes)


def test_two_cars_never_get_the_same_name() -> None:
    cars = [Car("1", "volkswagen"), Car("2", "Volkswagen 2")]
    assert suggested_name("Volkswagen", cars, "New car") == "Volkswagen 3"
    assert suggested_name("", cars, "New car") == "New car"


def test_typed_vin() -> None:
    assert tidy_vin(f" {VIN_A[:8].lower()} {VIN_A[8:]} ") == VIN_A
    assert tidy_vin("  ") is None
    assert is_usual_vin(VIN_A)
    assert not is_usual_vin(VIN_A[:-1]) and not is_usual_vin("O" + VIN_A[1:])
