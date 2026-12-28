"""The page that shows what the adapter and the car say about themselves."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFormLayout, QLabel, QVBoxLayout, QWidget

from motordoktor.diagnostics.results import Value
from motordoktor.diagnostics.vehicle import VehicleInfo
from motordoktor.i18n.translator import Translator
from motordoktor.ui.failures import explain
from motordoktor.ui.theme import named

ROWS = ("adapter", "voltage", "protocol", "vin", "filter", "supported")
# ELM327DSL, "AT Command Descriptions", SP
PROTOCOLS = {
    "1": "SAE J1850 PWM",
    "2": "SAE J1850 VPW",
    "3": "ISO 9141-2",
    "4": "ISO 14230-4 KWP (5 baud)",
    "5": "ISO 14230-4 KWP (fast)",
    "6": "ISO 15765-4 CAN (11 bit, 500 kbit/s)",
    "7": "ISO 15765-4 CAN (29 bit, 500 kbit/s)",
    "8": "ISO 15765-4 CAN (11 bit, 250 kbit/s)",
    "9": "ISO 15765-4 CAN (29 bit, 250 kbit/s)",
}
FILTER_VALUES = (0x7A, 0x7B, 0x7C)  # particulate filter: pressure and temperature


class CarPage(QWidget):
    def __init__(self, translate: Translator) -> None:
        super().__init__()
        self._translate = translate
        self._info: VehicleInfo | None = None
        self._mark: str | None = None
        self._title = named(QLabel(), "title")
        self.status = QLabel(wordWrap=True)
        self._labels = {row: named(QLabel(), "note") for row in ROWS}
        self.values = {row: QLabel(wordWrap=True) for row in ROWS}
        form = QFormLayout()
        form.setHorizontalSpacing(28)
        form.setVerticalSpacing(14)
        for row in ROWS:
            self.values[row].setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            form.addRow(self._labels[row], self.values[row])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(self._title)
        layout.addWidget(self.status)
        layout.addLayout(form)
        layout.addStretch()
        self.retranslate()

    def show_car(self, info: VehicleInfo | None, mark: str | None = None) -> None:
        """Show nothing when disconnected, so that it is never taken for the next car."""
        self._info = info
        self._mark = mark
        self.retranslate()

    def retranslate(self) -> None:
        self._title.setText(self._translate("car.title"))
        info = self._info
        for row in ROWS:
            self._labels[row].setText(self._translate(f"car.{row}"))
            self._labels[row].setVisible(info is not None)
            self.values[row].setVisible(info is not None)
        self.status.setVisible(info is None or self._mark is not None)
        if info is None:
            self.status.setText(self._translate("car.not_connected"))
            return
        self.status.setText(self._translate(self._mark) if self._mark else "")
        texts = {
            "adapter": self._describe_adapter(info),
            "voltage": info.adapter.voltage or self._translate("car.unknown"),
            "protocol": PROTOCOLS.get(info.protocol, info.protocol),
            "vin": self._describe_vin(info),
            "filter": "\n".join(self._describe_filter(info)),
            "supported": self._describe_supported(info),
        }
        for row, text in texts.items():
            self.values[row].setText(text)

    def _describe_adapter(self, info: VehicleInfo) -> str:
        adapter = info.adapter
        text = adapter.name
        if adapter.speed:
            text += f" ({adapter.speed} bit/s)"
        if adapter.missing:
            settings = ", ".join(adapter.missing)
            text += "\n" + self._translate("car.adapter_missing", settings=settings)
        return text

    def _describe_vin(self, info: VehicleInfo) -> str:
        if not isinstance(info.vin, dict):
            return explain(info.vin, self._translate)
        found = {r.value: unit for unit, r in info.vin.items() if isinstance(r, Value)}
        if len(found) == 1:
            return next(iter(found))
        if found:  # for example after replacing a control unit
            lines = [f"{vin} ({unit})" for vin, unit in found.items()]
            return "\n".join([self._translate("car.different_vins"), *lines])
        failures = [r for r in info.vin.values() if not isinstance(r, Value)]
        return explain(failures[0], self._translate) if failures else self._translate("car.unknown")

    def _describe_filter(self, info: VehicleInfo) -> list[str]:
        keys = {True: "car.yes", False: "car.no", None: "car.unknown"}
        return [
            f"01 {value:02X}: {self._translate(keys[info.supported.has(value)])}"
            for value in FILTER_VALUES
        ]

    def _describe_supported(self, info: VehicleInfo) -> str:
        lines = [
            f"{unit} ({len(shown)}): " + " ".join(f"{value:02X}" for value in shown)
            for unit, values in info.supported.by_unit.items()
            # Every 32nd only says whether there are more
            if (shown := sorted(value for value in values if value % 0x20))
        ]
        if not info.supported.is_complete:
            lines.append(self._translate("car.incomplete"))
        return "\n".join(lines) or self._translate("car.unknown")
