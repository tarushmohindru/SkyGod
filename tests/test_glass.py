"""The glass of the bar, without a real screen."""
import os
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest

pytest.importorskip("PySide6")
from PIL import Image
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from skydive import glass
from skydive.style import SOFT, TEXT
from skydive.window import MESSAGE_COLOURS, SHADOW, Bar


def light(colour):
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
             for c in QColor(colour).getRgbF()[:3]]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


@pytest.mark.parametrize("behind", ["white", "black", "red", "lime", "blue", "yellow", "cyan",
                                    "magenta", "orange", "gray"])
def test_text_is_clear_on_each_colour(behind):
    colour = glass.frost(Image.new("RGB", (40, 10), behind)).pixelColor(60, 15)
    for text in (TEXT, SOFT, *MESSAGE_COLOURS.values()):
        assert (light(text) + 0.05) / (light(colour) + 0.05) >= 4.5


def test_glass_shows_the_colours_behind_the_bar():
    qt = QApplication.instance() or QApplication([])
    bar = Bar()
    bar.place()
    bar.show()
    bar.message("A reply. " * 20, "done")
    QTest.qWait(300)
    size = bar.width() // glass.SHRINK, bar.height() // glass.SHRINK
    small = Image.new("RGB", size, "red")
    small.paste("blue", (size[0] // 2, 0, *size))
    bar.set_backdrop(glass.frost(small))
    qt.processEvents()
    picture, y = bar.grab().toImage(), bar.height() - SHADOW - 8
    left, right = (picture.pixelColor(x, y) for x in (SHADOW + 30, bar.width() - SHADOW - 30))
    bar.hide()
    assert left.red() > 2 * left.blue() and right.blue() > 2 * right.red()


def run_for(seconds):
    """QTest.qWait would stop the threads of Python."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.01)


def test_new_picture_only_when_the_screen_changes(monkeypatch):
    screen, looks = {"colour": "white"}, []

    class Windows:
        @staticmethod
        def copy_behind(handle, scale):
            looks.append(time.monotonic())
            if len(looks) == 1:
                raise OSError("locked")
            return Image.new("RGB", (20, 10), screen["colour"])

    QApplication.instance() or QApplication([])
    monkeypatch.setattr(glass, "windows", Windows)
    pictures = []
    copier = glass.Glass(1, 1.0, pictures.append)
    copier.moved.set()                      # do not wait the full second after the error
    run_for(1.5)
    assert len(pictures) == 1 and len(looks) > 3
    screen["colour"] = "blue"
    run_for(0.4)
    copier.handle = None                    # ends the thread
    assert len(pictures) == 2
