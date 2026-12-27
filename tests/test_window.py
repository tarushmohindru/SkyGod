"""The bar without a real screen: Qt draws it in memory."""
import os
import threading
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QFont, QFontInfo
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from skygod.style import font
from skygod.window import HINT, WIDE, Bar


class FakeApp:
    def __init__(self):
        self.calls = []
        self.desktop = self

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args))


@pytest.fixture
def bar():
    qt = QApplication.instance() or QApplication([])
    bar = Bar()
    bar.app = FakeApp()
    bar.place()
    bar.show()
    bar.voice("ready")
    qt.processEvents()
    yield bar
    bar.hide()


def commands(bar):
    return [c for c in bar.app.calls if c[0] not in ("hold", "release")]


def test_enter_sends_the_task_and_clears_the_field(bar):
    assert bar.main.icon == "mic"
    QTest.keyClicks(bar.field, "  open notepad ")
    assert bar.main.icon == "send"
    QTest.keyClick(bar.field, Qt.Key.Key_Return)
    assert commands(bar) == [("submit", "open notepad")] and bar.field.text() == ""
    QTest.keyClick(bar.field, Qt.Key.Key_Return)
    assert len(commands(bar)) == 1


def test_button_stops_claude_during_a_task(bar):
    bar.state("work", "Clicking “Save”")
    QApplication.processEvents()
    assert bar.main.icon == "stop"
    QTest.mouseClick(bar.main, Qt.MouseButton.LeftButton)
    assert commands(bar) == [("stop_now",)]
    QTest.keyClicks(bar.field, "the other file")     # a correction
    assert bar.main.icon == "send"


def test_talk_button(bar):
    QTest.mouseClick(bar.main, Qt.MouseButton.LeftButton)
    bar.state("listen", "Listening")
    QApplication.processEvents()
    QTest.mouseClick(bar.main, Qt.MouseButton.LeftButton)
    assert commands(bar) == [("talk", True), ("talk", False)]
    bar.state("idle")
    bar.voice("off")
    QApplication.processEvents()
    assert not bar.main.isEnabled()


@pytest.mark.parametrize("button,expected", [("allow", True), ("deny", False), (None, False)])
def test_question(bar, button, expected):
    answers, stopped = [], threading.Event()
    worker = threading.Thread(
        target=lambda: answers.append(bar.ask("SkyGod wants to click Delete.", stopped.is_set)))
    worker.start()
    end = time.monotonic() + 3
    while not bar.buttons.isVisible() and time.monotonic() < end:
        QTest.qWait(10)
    bar.message("not now", "info", 1)
    QApplication.processEvents()
    assert "Delete" in bar.panel.text() and not answers
    if button:
        QTest.mouseClick(getattr(bar, button), Qt.MouseButton.LeftButton)
    else:
        stopped.set()
    worker.join(3)
    QApplication.processEvents()
    assert answers == [expected] and not bar.buttons.isVisible()


def test_focus_pauses_claude_and_escape_continues(bar):
    bar.start_typing()
    QApplication.processEvents()
    assert ("hold", "type") in bar.app.calls
    QTest.keyClicks(bar.field, "draft")
    QTest.keyClick(bar.field, Qt.Key.Key_Escape)
    assert bar.app.calls[-1] == ("release", "type") and bar.field.text() == ""


def test_bar_becomes_small_again(bar):
    QTest.qWait(300)
    small = bar.height()
    bar.message("A long reply. " * 20, "done", 0.1)
    QApplication.processEvents()
    assert bar.height() > small
    QTest.qWait(500)
    assert bar.height() == small and bar.field.placeholderText().startswith(HINT)


def test_width_follows_the_text_and_does_not_go_in_and_out(bar):
    bar.isActiveWindow = lambda: False
    widths = []
    for text in ("Looking", "Clicking “Save the changes”", "Looking", "Clicking “" + "x" * 90):
        bar.state("work", text)
        QTest.qWait(260)
        widths.append(bar.card.width())
    assert widths[0] < widths[1] == widths[2] < widths[3] == WIDE
    assert bar.field.placeholderText().endswith("…")
    assert bar.card.geometry().center().x() == bar.rect().center().x()


@pytest.mark.parametrize("kind", ["idle", "work", "listen", "ask"])
def test_each_state_can_be_drawn(bar, kind, capfd):
    bar.state(kind, "Text")
    QTest.qWait(50)
    empty = bar.grab().toImage().pixelColor(0, 0).alpha()
    assert empty == 0 and "Error" not in capfd.readouterr().err


def test_extra(bar):
    QTest.qWait(300)
    small = bar.height()
    data = {"title": "Claude usage", "limits": [("5-hour limit", 23, "resets in 2 h"), ("Weekly limit", 95, "")],
            "notes": ["This app today: 2 tasks"]}
    bar.usage(data)
    bar.usage(data)                                     # a second question replaces the panel
    QTest.qWait(300)
    assert bar.is_open and bar.height() > small + 80
    assert bar.field.placeholderText() == "Claude usage"
    bar.message("A short reply.", "done", 5)            # Claude's reply goes below the numbers
    QTest.qWait(300)
    assert bar.extra.geometry().bottom() < bar.panel_row.geometry().top()
    bar.start_typing()
    QTest.keyClick(bar.field, Qt.Key.Key_Escape)
    QTest.qWait(500)
    assert not bar.is_open and bar.height() == small


def test_our_own_font_is_used(bar):
    for weight in (QFont.Weight.Normal, QFont.Weight.Medium, QFont.Weight.DemiBold):
        assert QFontInfo(font(14, weight)).family().startswith("Geist")
    assert QFontInfo(bar.field.font()).family() == QFontInfo(bar.panel.font()).family() == "Geist"


def test_selector_shows_the_old_choice_and_then_moves(bar):
    bar.isActiveWindow = lambda: False
    bar.selector("claude-sonnet-5-6", "low")
    bar.selector("claude-opus-5-6", "high")             # the request named the new choice
    QTest.qWait(200)
    row = bar.extra.models
    assert row.place == 1 and bar.field.placeholderText() == "Model"
    QTest.qWait(550)
    assert 1 < row.place < 2
    QTest.qWait(600)
    assert row.place == 2 and bar.extra.efforts.place == 2
    assert bar.field.placeholderText() == "Now with Opus 5.6" and bar.flash
    assert not commands(bar)                            # only a click is a new choice


def test_clicks_in_the_selector(bar):
    bar.selector("claude-sonnet-5-6", "low")
    QApplication.processEvents()
    row, effort = bar.extra.models, bar.extra.efforts
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    QTest.mouseClick(effort, Qt.MouseButton.LeftButton, pos=QPoint(effort.width() - 5, 10))
    QTest.keyClick(effort, Qt.Key.Key_Left)
    assert commands(bar) == [("pick", "claude-haiku-5-5", ""), ("pick", "", "max"),
                             ("pick", "", "xhigh")]


def test_change_to_codex_and_back(bar, tmp_path, monkeypatch):
    monkeypatch.setattr("skygod.models.FILE", tmp_path / "settings.json")
    bar.isActiveWindow = lambda: False
    bar.selector("claude-haiku-5-5", "low")
    QApplication.processEvents()
    panel = bar.extra
    QTest.mouseClick(panel.engines, Qt.MouseButton.LeftButton,
                     pos=QPoint(panel.engines.width() - 10, 10))
    assert commands(bar) == [("pick", "gpt-6.1-terra", "")]
    assert panel.models.names[panel.models.index] == "Terra 6.1"
    assert "computer use" in panel.about.text()
    QTest.qWait(500)
    assert bar.field.placeholderText() == "Now with Terra 6.1"
    panel.show_choice("claude-opus-5-6", "high")        # a request in words changes it too
    QTest.qWait(500)
    assert panel.engines.place == 0 and panel.models.place == 2
