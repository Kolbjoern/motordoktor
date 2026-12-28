"""Asks which car is connected, when the program cannot be certain. Nothing is read until then."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from motordoktor.i18n.translator import Translator
from motordoktor.services.identify import Ask
from motordoktor.storage.history import Car
from motordoktor.ui.theme import named

NEW = "new"


class CarQuestion(QFrame):
    answered = Signal(object)  # the Car, or None for a new one
    refused = Signal()  # read without saving

    def __init__(self, translate: Translator) -> None:
        super().__init__()
        self._translate = translate
        self._question: Ask | None = None
        self._selected = ""
        self.text = QLabel(wordWrap=True)
        self.choice = QComboBox()
        self.choice.setMinimumWidth(280)
        self.choice.currentIndexChanged.connect(self._show)
        self.use_button = named(QPushButton(), "primary")
        self.use_button.clicked.connect(self._answer)
        self.refuse_button = QPushButton()
        self.refuse_button.clicked.connect(self.refused)
        row = QHBoxLayout()
        row.setSpacing(12)
        for widget in (self.choice, self.use_button, self.refuse_button):
            row.addWidget(widget)
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 16, 28, 0)
        layout.setSpacing(12)
        layout.addWidget(self.text)
        layout.addLayout(row)
        self.hide()

    def ask(self, question: Ask | None, selected: Car | None = None) -> None:
        """Nothing is chosen beforehand, so that a quick click cannot choose the wrong car."""
        self._question = question
        self._selected = selected.name if selected else ""
        self.choice.clear()
        if question:
            for car in question.candidates:
                self.choice.addItem(car.name, car)
            self.choice.addItem("", NEW)
            self.choice.setCurrentIndex(-1)
        self.retranslate()
        self.setVisible(question is not None)

    def retranslate(self) -> None:
        self.choice.setPlaceholderText(self._translate("question.choose"))
        self.refuse_button.setText(self._translate("question.without_saving"))
        new = self.choice.findData(NEW)
        if new >= 0:
            self.choice.setItemText(new, self._translate("question.new"))
        self._show()

    def _show(self) -> None:
        if not self._question:
            return
        text = self._translate(f"question.{self._question.reason}", selected=self._selected)
        self.text.setText(f"⚠  {text}")
        self.use_button.setText(self._translate("question.use"))
        self.use_button.setEnabled(self.choice.currentIndex() >= 0)

    def _answer(self) -> None:
        chosen = self.choice.currentData()
        self.answered.emit(None if chosen == NEW else chosen)
