"""How fault codes are shown, both when they are read and in the history."""

from collections.abc import Callable

from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableWidget, QTableWidgetItem

from motordoktor.diagnostics.codes import Codes, CodesByUnit
from motordoktor.diagnostics.results import Failure, Value
from motordoktor.i18n.translator import Translator
from motordoktor.storage.history import SavedReading
from motordoktor.ui.failures import explain

type Row = tuple[str, ...]


def make_table(columns: int, stretched: int | None = None) -> QTableWidget:
    """A table for reading only. Without a stretched column, all are equally wide."""
    table = QTableWidget(0, columns)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.verticalHeader().hide()
    table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    header = table.horizontalHeader()
    if stretched is None:
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    else:
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(stretched, QHeaderView.ResizeMode.Stretch)
    return table


def fill_table(table: QTableWidget, rows: list[Row]) -> None:
    table.setRowCount(len(rows))
    for row, values in enumerate(rows):
        for column, value in enumerate(values):
            table.setItem(row, column, QTableWidgetItem(value))


def code_headers(translate: Translator) -> list[str]:
    return [translate(f"codes.column.{name}") for name in ("code", "kind", "unit")]


def describe_codes(codes: Codes, translate: Translator) -> tuple[list[str], list[Row]]:
    """Return one line about each kind of codes, and a row for each code."""
    rows: list[Row] = []
    lines: list[str] = []
    failures = [result for result in codes.values() if not isinstance(result, dict)]
    if codes and len(failures) == len(codes) and len(set(map(type, failures))) == 1:
        return [explain(failures[0], translate)], []
    for kind, result in codes.items():
        name = translate(f"codes.kind.{kind}")
        found, summary = _describe_kind(result, translate)
        rows += [(code, name, unit) for code, unit in found]
        lines.append(f"{name}: {summary}")
    return lines, rows


def _describe_kind(
    result: CodesByUnit | Failure, translate: Translator
) -> tuple[list[tuple[str, str]], str]:
    """Return the codes with their control units, and one line about them."""
    if not isinstance(result, dict):
        return [], explain(result, translate)
    rows: list[tuple[str, str]] = []
    problems: list[str] = []
    for unit, unit_result in result.items():
        name = unit or translate("unit.unknown")
        if isinstance(unit_result, Value):
            rows += [(code, name) for code in unit_result.value]
        else:
            problem = explain(unit_result, translate)
            problems.append(translate("unit.problem", unit=name, problem=problem))
    parts: list[str] = []
    if rows:
        parts.append(count(len(rows), "codes.found", translate))
    elif not problems:
        parts.append(translate("codes.none"))
    if problems:
        parts += [translate("codes.incomplete"), *problems]
    return rows, " ".join(parts)


def count(number: int, key: str, translate: Callable[..., str]) -> str:
    return translate(f"{key}.one" if number == 1 else f"{key}.many", count=number)


def describe_doubts(reading: SavedReading, translate: Translator) -> list[str]:
    """What the user should know before trusting a saved reading."""
    doubts = {
        "history.not_confirmed": not reading.is_confirmed,
        "history.incomplete": not reading.is_complete,
        "history.clock_wrong": reading.is_clock_wrong,
    }
    return [translate(key) for key, applies in doubts.items() if applies]
