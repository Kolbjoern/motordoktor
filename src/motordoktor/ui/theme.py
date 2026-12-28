"""Dark and light mode."""

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtWidgets import QApplication, QWidget

CONNECTED = "●"  # in front of the connected car, everywhere. Never only a colour
ICONS = Path(__file__).parent / "icons"


@dataclass(frozen=True)
class Colours:
    background: str
    surface: str
    border: str
    text: str
    muted: str
    accent: str
    on_accent: str


THEMES = {
    "dark": Colours("#16191d", "#20252b", "#59636f", "#f1f3f5", "#b3bcc6", "#7cc4ff", "#0b1a26"),
    "light": Colours("#f4f5f7", "#ffffff", "#7d8793", "#17191c", "#4c5560", "#0b5cad", "#ffffff"),
}


def named[W: QWidget](widget: W, name: str) -> W:
    """Give a widget the name that the style sheet below refers to."""
    widget.setObjectName(name)
    return widget


def apply_theme(application: QApplication, name: str) -> None:
    c = THEMES[name]
    arrow = (ICONS / f"arrow-{name}.svg").as_posix()
    check = (ICONS / f"check-{name}.svg").as_posix()
    application.setStyleSheet(f"""
        * {{ font-size: 13pt; color: {c.text}; }}
        QWidget {{ background: {c.background}; }}
        QLabel {{ background: transparent; }}
        QLabel#title {{ font-size: 20pt; font-weight: 600; }}
        QLabel#note {{ color: {c.muted}; }}
        QFrame#bar {{ background: {c.surface}; border-bottom: 1px solid {c.border}; }}

        QPushButton {{
            background: {c.surface}; border: 1px solid {c.border}; border-radius: 6px;
            padding: 10px 22px;
        }}
        QPushButton#primary {{
            background: {c.accent}; color: {c.on_accent}; border-color: {c.accent};
            font-weight: 600;
        }}
        QPushButton:hover {{ border-color: {c.text}; }}
        QPushButton:focus {{ border: 2px solid {c.text}; padding: 9px 21px; }}
        QPushButton:disabled, QPushButton#primary:disabled {{
            background: transparent; color: {c.muted}; border: 1px dashed {c.border};
        }}

        QCheckBox {{ spacing: 10px; padding: 8px; background: transparent; }}
        QCheckBox::indicator {{
            width: 18px; height: 18px; border: 2px solid {c.muted}; border-radius: 4px;
            background: {c.surface};
        }}
        QCheckBox::indicator:checked {{
            background: {c.accent}; border-color: {c.accent}; image: url("{check}");
        }}
        QCheckBox::indicator:focus {{ border-color: {c.text}; }}

        QListWidget#navigation {{
            background: {c.surface}; border: none; border-right: 1px solid {c.border};
            outline: none;
        }}
        QListWidget#navigation::item {{ padding: 14px 18px; border-left: 4px solid transparent; }}
        QListWidget#navigation::item:selected {{
            background: {c.background}; color: {c.text}; border-left: 4px solid {c.accent};
        }}

        QListWidget#cars {{
            background: {c.surface}; border: 1px solid {c.border}; border-radius: 6px;
        }}
        QListWidget#cars::item {{ padding: 10px 12px; }}
        QListWidget#cars::item:selected {{ background: {c.accent}; color: {c.on_accent}; }}
        QListWidget#cars:disabled {{ color: {c.muted}; border-style: dashed; }}
        QLineEdit:read-only {{ background: transparent; border-style: dashed; }}

        QPlainTextEdit {{
            background: {c.surface}; border: 1px solid {c.border}; border-radius: 6px;
            padding: 8px;
        }}
        QProgressBar {{
            background: {c.surface}; border: 1px solid {c.border}; border-radius: 6px;
            text-align: center;
        }}
        QProgressBar::chunk {{ background: {c.border}; border-radius: 5px; }}

        QTableWidget {{
            background: {c.surface}; border: 1px solid {c.border}; gridline-color: {c.border};
            selection-background-color: {c.accent}; selection-color: {c.on_accent};
        }}
        QTableWidget::item {{ padding: 8px; }}
        QHeaderView::section {{
            background: {c.background}; border: none; border-bottom: 1px solid {c.border};
            padding: 8px; font-weight: 600;
        }}

        QTabWidget::pane {{ border: none; border-top: 1px solid {c.border}; padding-top: 10px; }}
        QTabBar::tab {{
            background: transparent; color: {c.muted}; padding: 8px 18px;
            border-bottom: 3px solid transparent;
        }}
        QTabBar::tab:selected {{ color: {c.text}; border-bottom: 3px solid {c.accent}; }}
        QTabBar::tab:focus {{ color: {c.text}; }}
        QSplitter::handle {{ background: transparent; width: 8px; }}

        QLineEdit, QSpinBox, QComboBox {{
            background: {c.surface}; border: 1px solid {c.border}; border-radius: 6px;
            padding: 8px;
        }}
        QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border: 2px solid {c.accent}; }}
        QComboBox::drop-down {{ border: none; width: 36px; }}
        QComboBox::down-arrow {{ image: url("{arrow}"); width: 14px; height: 14px; }}
        QComboBox QAbstractItemView {{
            background: {c.surface};
            selection-background-color: {c.accent}; selection-color: {c.on_accent};
        }}
    """)
