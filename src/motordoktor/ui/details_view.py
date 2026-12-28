"""How the warning light, the self-tests and the freeze frame are written."""

from motordoktor.diagnostics.details import Details
from motordoktor.diagnostics.freeze_frame import FreezeFrame
from motordoktor.diagnostics.results import Failure, Result, Value
from motordoktor.diagnostics.status import Status, decode_status
from motordoktor.diagnostics.values import DEFINITIONS, decode_value
from motordoktor.i18n.translator import Translator
from motordoktor.ui.codes_view import Row
from motordoktor.ui.failures import explain


def _problem(unit: str, failure: Failure, translate: Translator) -> str:
    name = unit or translate("unit.unknown")
    return translate("unit.problem", unit=name, problem=explain(failure, translate))


def _statuses(details: Details) -> dict[str, Status]:
    answers = details.status if isinstance(details.status, dict) else {}
    return {
        unit: decode_status(answer.value)
        for unit, answer in answers.items()
        if isinstance(answer, Value)
    }


def describe_light(details: Details | None, translate: Translator) -> list[str]:
    """One line about the warning light, or nothing if it was not read."""
    statuses = _statuses(details) if details else {}
    if not statuses:
        return []
    on = [unit for unit, status in statuses.items() if status.is_light_on]
    return [translate("light.on", units=", ".join(on)) if on else translate("light.off")]


def describe_tests(details: Details | None, translate: Translator) -> list[str]:
    if details is None:
        return [translate("reading.not_asked")]
    if not isinstance(details.status, dict):
        return [explain(details.status, translate)]
    lines = [*describe_light(details, translate), ""]
    statuses = _statuses(details)
    for unit, answer in details.status.items():
        if not isinstance(answer, Value):
            lines += [_problem(unit, answer, translate), ""]
            continue
        status = statuses[unit]
        lines.append(translate("tests.unit", unit=unit, count=status.code_count))
        lines += [
            f"    ✓  {translate(f'test.{name}')}: {translate('tests.finished')}"
            if is_finished
            else f"    ○  {translate(f'test.{name}')}: {translate('tests.unfinished')}"
            for name, is_finished in status.tests.items()
        ]
        if not status.tests:
            lines.append("    " + translate("tests.none"))
        lines.append("")
    if statuses:
        lines.append(translate("tests.note"))
    return lines


def describe_frames(details: Details | None, translate: Translator) -> list[str]:
    if details is None:
        return [translate("reading.not_asked")]
    lines = []
    undecoded: set[int] = set()
    for unit, answer in details.frames.items():
        if not isinstance(answer, Value):
            lines.append(_problem(unit, answer, translate))
        elif answer.value.code:
            lines.append(translate("freeze_frame.from", unit=unit, code=answer.value.code))
            undecoded |= {n for n in answer.value.values if n not in DEFINITIONS}
    if details.frames_problem:
        lines.append(explain(details.frames_problem, translate))
        if lines[:-1]:
            lines.append(translate("freeze_frame.incomplete"))
    if not lines:
        lines.append(translate("freeze_frame.none"))
    if undecoded:
        numbers = " ".join(f"{number:02X}" for number in sorted(undecoded))
        lines.append(translate("freeze_frame.undecoded", numbers=numbers))
    return lines


def frame_rows(details: Details | None, translate: Translator) -> list[Row]:
    rows: list[Row] = []
    for unit, answer in details.frames.items() if details else ():
        frame = answer.value if isinstance(answer, Value) else FreezeFrame("")
        rows += [
            (translate(f"value.{number:02X}"), format_value(number, value, translate), unit)
            for number, value in frame.values.items()
            if number in DEFINITIONS
        ]
    return rows


def format_value(number: int, result: Result[bytes], translate: Translator) -> str:
    """A value that could not be read is explained, and never shown as zero."""
    if not isinstance(result, Value):
        return explain(result, translate)
    value = decode_value(number, result.value)
    if value is None:
        return translate("failure.garbled")
    definition = DEFINITIONS[number]
    text = f"{value:.{definition.decimals}f}".replace(".", translate("number.decimal"))
    unit = translate("number.rpm") if definition.unit == "rpm" else definition.unit
    return f"{text} {unit}".strip()
