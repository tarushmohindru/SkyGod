"""Colours, the font and labels for the bar and its panels."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import QApplication, QLabel

from .desktop import windows

CARD, TEXT, SOFT = "#17181b", "#f3f4f6", "#d3d5dc"    # SOFT is clear on glass too
ORANGE, YELLOW = "#d97757", "#ffd75e"    # Claude works; Claude waits for the user


def animations_on():
    return not windows or windows.animations_on()


@lru_cache
def load_fonts():
    """Load Geist, which comes with the app, so that the bar looks the same on each computer."""
    for file in (Path(__file__).parent / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(file))


def font(pixels, weight=QFont.Weight.Normal):
    load_fonts()
    result = QFont()
    result.setFamilies(["Geist", "Segoe UI Variable Text", "Segoe UI"])
    result.setPixelSize(pixels)
    result.setWeight(weight)
    sharp = QApplication.primaryScreen().devicePixelRatio() >= 1.5
    # On a screen with few pixels, fit the letters to the pixel lines, or they look blurred.
    result.setHintingPreference(QFont.HintingPreference.PreferNoHinting if sharp
                                else QFont.HintingPreference.PreferVerticalHinting)
    return result


def label(text, pixels, colour):
    result = QLabel(text, font=font(pixels))
    result.setTextFormat(Qt.TextFormat.PlainText)
    result.setStyleSheet(f"color: {colour}")
    return result
