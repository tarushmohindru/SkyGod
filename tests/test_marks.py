"""The marks that Claude draws: the tool part on the real screen, and the drawing in memory."""
import os
import threading
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from skydive.desktop import Desktop, StepError, Takeover
from skydive.marks import Marks
from skydive.window import Bar

SAVE = ("button", "Save", (100, 200, 180, 230))
MONITOR = {"left": 0, "top": 0, "width": 800, "height": 800}     # the screen that Qt simulates


@pytest.fixture
def desktop():
    desktop = Desktop(lambda q: True, lambda where=None: [SAVE], lambda: ("Test", "test.exe"))
    desktop.shown_marks = []
    desktop.show_marks = lambda monitor, marks: desktop.shown_marks.append(marks)
    return desktop


@pytest.fixture
def qt():
    return QApplication.instance() or QApplication([])


def test_marks_get_real_places(desktop, monkeypatch):
    monkeypatch.setattr("skydive.desktop.VIEW_WIDTH", 640)
    desktop.look()
    scale = desktop.scale
    assert scale > 1
    text, jpeg = desktop.annotate([
        {"shape": "box", "name": "save", "text": "1"},
        {"shape": "circle", "at": [60, 50], "to": [20, 10], "color": "red"},
        {"shape": "arrow", "name": "Save", "at": [10, 10]},
        {"shape": "arrow", "to": [30, 40]},
        {"shape": "curve", "points": [[1, 1], [5, 9], [20, 3]]},
        {"shape": "text", "at": [10, 20], "text": "Hello"}])
    assert jpeg and "sees" in text
    box, circle, to_name, to_point, curve, label = desktop.shown_marks[-1]
    assert box["box"] == SAVE[2] and box["around"]
    assert circle["box"] == tuple(round(v * scale) for v in (20, 10, 60, 50))
    assert to_name["start"] == (10 * scale, 10 * scale) and to_name["box"] == SAVE[2]
    assert to_point["box"] == (30 * scale, 40 * scale) * 2 and to_point["start"] is None
    assert len(curve["points"]) == 3 and label["text"] == "Hello"


@pytest.mark.parametrize("mark,reason", [
    ({"shape": "box", "name": "Missing"}, "No control named"),
    ({"shape": "box", "at": [1, 1]}, "missing field 'to'"),
    ({"shape": "line", "points": [[1, 1]]}, "two or more points"),
    ({"shape": "text", "at": [1, 1]}, "missing field 'text'"),
    ({"shape": "arrow", "to": [9000, 1]}, "outside"),
])
def test_a_wrong_mark_draws_nothing(desktop, mark, reason):
    with pytest.raises(StepError, match=reason):
        desktop.annotate([{"shape": "box", "name": "Save"}, mark])
    assert not desktop.shown_marks


def test_act_and_a_scroll_clear_the_marks(desktop):
    desktop.act([{"do": "wait", "seconds": 0.1}])
    assert desktop.shown_marks == [[]]
    takeover = Takeover(desktop, lambda why: pytest.fail(why), "f9", None)
    takeover._scrolled(5, 5, 0, -1)
    assert desktop.shown_marks == [[], []]


def test_window_has_only_the_size_of_the_drawing_and_ignores_clicks(qt):
    marks = Marks(MONITOR, [{"shape": "box", "box": SAVE[2], "around": True}])
    size = marks.geometry()
    assert size.contains(100, 200) and size.contains(180, 230)
    assert size.width() < 130 and size.height() < 80
    flags = marks.windowFlags()
    assert flags & Qt.WindowType.WindowTransparentForInput
    assert flags & Qt.WindowType.WindowDoesNotAcceptFocus


def test_labels_do_not_cover_each_other_or_the_bar(qt):
    bar = QRectF(200, 0, 400, 60)
    row = [{"shape": "box", "box": (300 + 60 * i, 70, 350 + 60 * i, 100), "text": f"Button {i}"}
           for i in range(4)]
    corner = {"shape": "arrow", "box": (790, 790, 790, 790), "text": "In the corner " * 9}
    marks = Marks(MONITOR, [*row, corner], avoid=[bar]).marks
    labels = [m.label for m in marks]
    for i, label in enumerate(labels):
        assert QRectF(0, 0, 800, 800).contains(label)
        assert not any(label.intersects(o) for o in [bar, *labels[:i]])


def test_every_shape_is_drawn_from_the_start_to_the_end(qt, capfd):
    place = {"box": (300, 300, 500, 400), "points": [(300, 300), (400, 400), (500, 300)]}
    for shape in ("box", "circle", "highlight", "arrow", "line", "curve", "text"):
        marks = Marks(MONITOR, [{"shape": shape, "text": "Label", "color": "red", **place}])
        marks.show()
        inked = []
        for part in (0.0, 0.5, 1.0):
            marks.motion.stop()
            marks.set_part(part)
            image = marks.grab().toImage()
            assert image.pixelColor(0, 0).alpha() == 0
            inked.append(sum(image.pixelColor(x, y).alpha() > 60
                             for x in range(0, image.width(), 2) for y in range(0, image.height(), 2)))
        assert inked[0] < inked[1] <= inked[2] and inked[2] > 200, (shape, inked)
        marks.close()
    assert "Error" not in capfd.readouterr().err


@pytest.mark.parametrize("how", ["button", "escape", "claude"])
def test_bar_shows_a_button_that_clears_the_marks(qt, how):
    bar = Bar()
    bar.place()
    bar.show()
    qt.processEvents()
    assert bar.clear_button.isHidden()
    mark = [{"shape": "circle", "box": (300, 300, 400, 400)}]
    worker = threading.Thread(target=lambda: bar.annotate(MONITOR, mark))
    worker.start()                      # as the agent does it
    worker.join()
    qt.processEvents()
    first = bar.marks
    assert first.isVisible() and bar.clear_button.isVisible()
    assert bar.card.width() >= bar.clear_button.geometry().right()
    bar.annotate(MONITOR, mark)
    assert bar.marks is not first
    if how == "button":
        QTest.mouseClick(bar.clear_button, Qt.MouseButton.LeftButton, pos=QPoint(5, 5))
    elif how == "escape":
        QTest.keyClick(bar.field, Qt.Key.Key_Escape)
    else:
        bar.annotate(MONITOR, [])
    qt.processEvents()
    assert bar.marks is None and bar.clear_button.isHidden()
    bar.hide()


def test_marks_hide_while_a_different_window_is_in_front(qt, monkeypatch):
    windows = mock.MagicMock()
    monkeypatch.setattr("skydive.window.windows", windows)
    windows.other_front_window.return_value = 1
    bar = Bar()
    bar.show()
    bar.annotate(MONITOR, [{"shape": "circle", "box": (300, 300, 400, 400)}])
    # None: our own bar is in front, so the marks stay.
    for front, visible in ((1, True), (None, True), (2, False), (None, False), (1, True)):
        windows.other_front_window.return_value = front
        bar.remember_window()
        assert bar.marks.isVisible() == visible, front
    windows.hide_from_capture.assert_called_once_with(bar.handle)   # not the marks
    bar.clear_marks()
    bar.hide()
