"""The settings page. Changes apply immediately."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from motordoktor import __version__
from motordoktor.i18n.translator import Translator
from motordoktor.services.settings import THEMES, Settings
from motordoktor.ui.theme import named

LANGUAGE_NAMES = {"nb": "Norsk", "en": "English"}  # always in the language itself


class SettingsPage(QWidget):
    changed = Signal()

    def __init__(self, translate: Translator, settings: Settings, has_emulator: bool) -> None:
        super().__init__()
        self._translate = translate
        self._settings = settings

        self._title = named(QLabel(), "title")
        self.language = QComboBox()
        for code, name in LANGUAGE_NAMES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(self.language.findData(settings.language))
        self.theme = QComboBox()
        for theme in THEMES:
            self.theme.addItem("", theme)
        self.theme.setCurrentIndex(self.theme.findData(settings.theme))
        self.host = QLineEdit(settings.emulator_host)
        self.port = QSpinBox(minimum=1, maximum=65535)
        self.port.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.port.setValue(settings.emulator_port)
        self._note = named(QLabel(wordWrap=True), "note")
        self.version = named(QLabel(), "note")
        self.problem = QLabel(wordWrap=True)
        self.problem.hide()

        self._labels = {
            key: QLabel()
            for key in (
                "settings.language",
                "settings.theme",
                "settings.emulator_host",
                "settings.emulator_port",
            )
        }
        form = QFormLayout()
        form.setSpacing(16)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        fields = (self.language, self.theme, self.host, self.port)
        for label, field in zip(self._labels.values(), fields, strict=True):
            label.setBuddy(field)
            field.setFixedWidth(300)
            form.addRow(label, field)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        # The emulator is a tool for developers, and is not installed on other computers
        for widget in (self.host, self.port):
            form.setRowVisible(widget, has_emulator)
        self._note.setVisible(has_emulator)
        layout.addWidget(self._title)
        layout.addLayout(form)
        layout.addWidget(self._note)
        layout.addWidget(self.problem)
        layout.addStretch()
        layout.addWidget(self.version)
        self.retranslate()

        self.language.currentIndexChanged.connect(self._store)
        self.theme.currentIndexChanged.connect(self._store)
        self.host.editingFinished.connect(self._store)
        self.port.valueChanged.connect(self._store)

    def retranslate(self) -> None:
        self._title.setText(self._translate("settings.title"))
        for key, label in self._labels.items():
            label.setText(self._translate(key))
        for index, theme in enumerate(THEMES):
            self.theme.setItemText(index, self._translate(f"settings.theme.{theme}"))
        self._note.setText(self._translate("settings.connection_note"))
        self.version.setText(self._translate("settings.version", version=__version__))
        self.problem.setText(self._translate("settings.not_saved"))

    def _store(self) -> None:
        self._settings.language = self.language.currentData()
        self._settings.theme = self.theme.currentData()
        self._settings.emulator_host = self.host.text().strip() or Settings.emulator_host
        self._settings.emulator_port = self.port.value()
        self.host.setText(self._settings.emulator_host)
        self.changed.emit()
