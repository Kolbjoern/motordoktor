"""How fault codes are shown, both when they are read and in the history."""

from collections.abc import Callable
from typing import override

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
)

from motordoktor.diagnostics.code_texts import find_text, is_makers_own
from motordoktor.diagnostics.codes import Codes, CodesByUnit
from motordoktor.diagnostics.results import Failure, Value
from motordoktor.i18n.translator import Translator
from motordoktor.storage.history import SavedReading
from motordoktor.ui.failures import explain

type Row = tuple[str, ...]

PADDING = 8  # the same as in theme.py


class WholeText(QStyledItemDelegate):
    """Makes the rows high enough. Qt forgets the padding when it breaks a text into lines."""

    @override
    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        size = super().sizeHint(option, index)
        table = self.parent()
        if isinstance(table, QTableWidget):
            width = table.columnWidth(index.column()) - 2 * PADDING - 8
            space = QRect(0, 0, max(width, 1), 10_000)
            metrics = QFontMetrics(option.font)
            text = metrics.boundingRect(space, Qt.TextFlag.TextWordWrap, str(index.data()))
            size.setHeight(max(size.height(), text.height() + 2 * PADDING + 4))
        return size


def make_table(columns: int, stretched: int | None = None) -> QTableWidget:
    """A table for reading only. Without a stretched column, all are equally wide."""
    table = QTableWidget(0, columns)
    table.setItemDelegate(WholeText(table))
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
    return [translate(f"codes.column.{name}") for name in ("code", "meaning", "kind", "unit")]


def describe_codes(codes: Codes, translate: Translator) -> list[str]:
    """Return one line about each kind of codes."""
    failures = [result for result in codes.values() if not isinstance(result, dict)]
    if codes and len(failures) == len(codes) and len(set(map(type, failures))) == 1:
        return [explain(failures[0], translate)]
    lines = [
        f"{translate(f'codes.kind.{kind}')}: {_describe_kind(result, translate)}"
        for kind, result in codes.items()
    ]
    # One line is enough when there is nothing to explain, so that there is more room for the codes
    is_simple = all(
        isinstance(result, dict) and all(isinstance(answer, Value) for answer in result.values())
        for result in codes.values()
    )
    return ["   ".join(lines)] if is_simple and lines else lines


def code_rows(codes: Codes, own: dict[str, str], translate: Translator) -> list[Row]:
    """Return a row for each code. `own` are the user's descriptions for this car."""
    return [
        (
            code,
            describe_meaning(code, own.get(code, ""), translate),
            translate(f"codes.kind.{kind}"),
            unit or translate("unit.unknown"),
        )
        for kind, by_unit in codes.items()
        if isinstance(by_unit, dict)
        for unit, answer in by_unit.items()
        if isinstance(answer, Value)
        for code in answer.value
    ]


def describe_meaning(code: str, own: str, translate: Translator) -> str:
    text = find_text(code)
    if text:
        meaning = text.title
    else:
        meaning = translate("codes.makers_own" if is_makers_own(code) else "codes.unknown")
    return f"{meaning}\n{translate('own.shown', text=own)}" if own else meaning


def _describe_kind(result: CodesByUnit | Failure, translate: Translator) -> str:
    if not isinstance(result, dict):
        return explain(result, translate)
    found = 0
    problems: list[str] = []
    for unit, unit_result in result.items():
        if isinstance(unit_result, Value):
            found += len(unit_result.value)
        else:
            name = unit or translate("unit.unknown")
            problem = explain(unit_result, translate)
            problems.append(translate("unit.problem", unit=name, problem=problem))
    parts: list[str] = []
    if found:
        parts.append(count(found, "codes.found", translate))
    elif not problems:
        parts.append(translate("codes.none"))
    if problems:
        parts += [translate("codes.incomplete"), *problems]
    return " ".join(parts)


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
