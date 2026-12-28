"""Decides which saved car is connected, or that the user must say it."""

import re
from dataclasses import dataclass

from motordoktor.storage.history import Car

# The first three characters of a VIN say who made the car. Only makers that are common here, and
# only codes with one make. From the list on Wikibooks, "Vehicle Identification Numbers (VIN
# codes)/World Manufacturer Identifier (WMI)", read 2026-12-28. Only a suggestion the user can
# change: for example, Toyota has also made a few cars for others with the same code.
MAKES = {
    "Audi": "WAU WA1 WUA WU1 TRU",
    "BMW": "WBA WBS WBX WBY WB5",
    "Citroën": "VF7",
    "Dacia": "UU1",
    "Ford": "WF0 VS6 NM0 SFA",
    "Honda": "JHM JHL SHH SHS",
    "Hyundai": "KMH KM8 TMA TMC NLH NLJ",
    "Jaguar": "SAJ SAD",
    "Kia": "KNA KNE U5Y U6Y",
    "Land Rover": "SAL",
    "Lexus": "JTH JTJ",
    "Mazda": "JMZ",
    "Mercedes-Benz": "WDB WDC WDD WDF W1K W1N W1V VSA",
    "MINI": "WMW WMZ",
    "Mitsubishi": "JMA JMB",
    "Nissan": "SJN",
    "Opel": "W0L W0V VSX",
    "Peugeot": "VF3",
    "Polestar": "YSM YSR",
    "Porsche": "WP0 WP1",
    "Renault": "VF1",
    "Saab": "YS3",
    "Škoda": "TMB",
    "Suzuki": "JSA",
    "Tesla": "5YJ 7SA LRW XP7",
    "Toyota": "JTD JTE JTF JTK JTL JTM JTN SB1 NMT",
    "Volkswagen": "WVW WVG WV1 WV2 WV3 WV4 WV5",
    "Volvo": "YV1 YV4",
}
USUAL_VIN = re.compile("[A-HJ-NPR-Z0-9]{17}")  # never I, O or Q


@dataclass(frozen=True, slots=True)
class Known:
    """It is certain which car it is."""

    car: Car


@dataclass(frozen=True, slots=True)
class New:
    """No saved car can be this one."""

    vin: str


@dataclass(frozen=True, slots=True)
class Ask:
    """Nothing may be saved until the user has answered.

    The reason is the end of a text key, "question.…".
    """

    reason: str
    candidates: tuple[Car, ...]
    vin: str | None = None  # to be stored in the car that is chosen


def identify(vins: tuple[str, ...], selected: Car | None, cars: list[Car]) -> Known | New | Ask:
    if len(vins) != 1:
        possible = tuple(car for car in cars if not vins or car.vin is None or car.vin in vins)
        return Ask("several_vins" if vins else "no_vin", possible)
    (vin,) = vins
    owner = next((car for car in cars if car.vin == vin), None)
    if owner:  # whatever is selected, since readings are saved to the connected car
        return Known(owner)
    without_vin = tuple(car for car in cars if car.vin is None)
    if selected and selected.vin:
        return Ask("other_new_car", without_vin, vin)
    return Ask("new_vin", without_vin, vin) if without_vin else New(vin)


def make_from_vin(vin: str) -> str:
    return next((make for make, codes in MAKES.items() if vin[:3] in codes.split()), "")


def suggested_name(make: str, cars: list[Car], otherwise: str) -> str:
    """A name that no other car has. Two cars of the same make must not look the same."""
    taken = {car.name.casefold() for car in cars}
    name = first = make or otherwise
    number = 2
    while name.casefold() in taken:
        name = f"{first} {number}"
        number += 1
    return name


def tidy_vin(text: str) -> str | None:
    return re.sub(r"\s", "", text).upper() or None


def is_usual_vin(vin: str) -> bool:
    """Only the length and the characters. European cars may not follow the check digit rule."""
    return USUAL_VIN.fullmatch(vin) is not None
