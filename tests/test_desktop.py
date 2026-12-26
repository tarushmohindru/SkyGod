"""These tests use the real mouse, keyboard and screen. On Linux, run them in Xvfb."""
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from skydive.desktop import (RISKY_NAME, Desktop, StepError, Stillness, Stopped, Takeover, find_named,
                             parse_keys)
from pynput import keyboard


class Window:
    def __init__(self):
        self.process = subprocess.Popen(
            [os.environ.get("TK_PYTHON", sys.executable), str(Path(__file__).with_name("window.py"))],
            stdout=subprocess.PIPE, text=True)
        self.lines, self.boxes = queue.Queue(), {}
        threading.Thread(target=self._read, daemon=True).start()
        while (line := self.lines.get(timeout=5)) != "ready":
            _, name, *box = line.split()
            self.boxes[name] = tuple(map(int, box))

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(line.strip())

    def elements(self):
        return [("edit", "File name", self.boxes["entry"]), ("button", "Save", self.boxes["button"])]


@pytest.fixture
def window():
    w = Window()
    yield w
    w.process.kill()
    w.process.wait()


def make(window=None, approve=lambda q: True, front=("Test", "test.exe")):
    return Desktop(approve, window.elements if window else lambda: [], lambda: front)


def test_batch_types_presses_and_clicks(window):
    desktop = make(window)
    text, jpeg = desktop.look()
    assert 'button "Save"' in text and jpeg
    text, jpeg, ok = desktop.act([
        {"do": "click", "name": "File name"},
        {"do": "type", "text": "Héllo, World 42"},
        {"do": "key", "keys": "enter"},
        {"do": "key", "keys": "ctrl+s"},
        {"do": "click", "name": "Save"},
    ])
    assert ok, text
    assert window.lines.get(timeout=2) == "entry Héllo, World 42"
    assert window.lines.get(timeout=2) == "ctrl-s"
    assert window.lines.get(timeout=2) == "clicked"
    assert jpeg, "the screen changed, so there must be a new picture"


def test_no_picture_when_nothing_changed(window):
    desktop = make(window)
    desktop.look()
    _, jpeg, ok = desktop.act([{"do": "wait", "seconds": 0.1}])
    assert ok and jpeg is None


def test_batch_stops_at_first_failure(window):
    desktop = make(window)
    text, _, ok = desktop.act([
        {"do": "click", "name": "Missing", "timeout": 0.2},
        {"do": "click", "name": "Save"}])
    assert not ok and "Steps 2 to 2 were not run" in text
    time.sleep(0.3)
    assert window.lines.empty()


def test_point_scales_to_real_pixels(window, monkeypatch):
    monkeypatch.setattr("skydive.desktop.VIEW_WIDTH", 640)
    desktop = make(window)
    desktop.look()
    assert desktop.scale == 2
    x0, y0, x1, y1 = window.boxes["button"]
    _, _, ok = desktop.act([{"do": "click", "at": [(x0 + x1) / 4, (y0 + y1) / 4]}])
    assert ok and window.lines.get(timeout=2) == "clicked"
    text, _, ok = desktop.act([{"do": "click", "at": [900, 10]}])
    assert not ok and "outside" in text


def test_risky_click_needs_approval(window):
    questions = []
    window.elements = lambda: [("button", "Delete all", window.boxes["button"])]
    desktop = make(window, approve=lambda q: questions.append(q) or False)
    desktop.look()
    x0, y0, x1, y1 = window.boxes["button"]
    for step in ({"do": "click", "name": "Delete all"},
                 {"do": "click", "at": [(x0 + x1) / 2, (y0 + y1) / 2]}):
        text, _, ok = desktop.act([step])
        assert not ok and "did not allow" in text
    assert len(questions) == 2 and window.lines.empty()


@pytest.mark.parametrize("front,step", [
    (("PowerShell", "windowsterminal.exe"), {"do": "type", "text": "dir"}),
    (("Search", "searchhost.exe"), {"do": "type", "text": "cmd /c del x"}),
    (("Notes", "notepad.exe"), {"do": "key", "keys": "win+r"}),
])
def test_command_routes_need_approval(front, step):
    questions = []
    desktop = make(approve=lambda q: questions.append(q) or False, front=front)
    _, _, ok = desktop.act([step])
    assert not ok and len(questions) == 1


@pytest.mark.parametrize("keys,asks", [
    ("win", 0), ("alt+tab", 0), ("win+r", 1), ("enter", 1), ("ctrl+v", 1)])
def test_keys_that_leave_a_terminal_need_no_approval(keys, asks):
    questions = []
    desktop = make(approve=lambda q: questions.append(q) or False,
                   front=("PowerShell", "windowsterminal.exe"))
    desktop.act([{"do": "key", "keys": keys}])
    assert len(questions) == asks


def test_open_accepts_only_web_addresses(monkeypatch):
    opened = []
    monkeypatch.setattr("skydive.desktop.webbrowser.open", opened.append)
    monkeypatch.setattr(Desktop, "_wait_for_page", lambda self, title, before: None)
    desktop = make()
    assert desktop.act([{"do": "open", "url": "youtube.com/feed/history"}])[2]
    for bad in ("file:///C:/Windows/System32/cmd.exe", "ms-settings://x", "C:\\x.exe", "https://"):
        desktop.act([{"do": "open", "url": bad}])
    assert opened[0] == "https://youtube.com/feed/history"
    assert all(u.startswith("https://") for u in opened) and len(opened) <= 2


def test_open_waits_until_the_page_has_its_controls(monkeypatch):
    """The page gets its title at 0.3 s, and its controls from 0.6 s to 1.2 s."""
    opened = []
    monkeypatch.setattr("skydive.desktop.webbrowser.open",
                        lambda url: opened.append(time.monotonic()))

    def age():
        return time.monotonic() - opened[0] if opened else -1

    def elements():
        count = min(40, max(0, int((age() - 0.6) * 66)))
        return [("button", "Old", (0, 0, 9, 9))] + [
            ("link", f"Video {i}", (0, 0, 9, 9)) for i in range(count)]
    desktop = Desktop(lambda q: False, elements,
                      lambda: ("History" if age() > 0.3 else "Terminal", "chrome.exe"))
    text, _, ok = desktop.act([{"do": "open", "url": "example.com"}])
    assert ok, text
    assert 1.2 <= age() < 2.6


def test_click_is_short_when_the_next_step_waits(window):
    desktop = make(window)
    monotonic = time.monotonic()
    _, _, ok = desktop.act([{"do": "click", "name": "Save"}, {"do": "wait", "name": "Save"}])
    assert ok and desktop.step_times[0][1] < 0.5 and time.monotonic() - monotonic < 1.5


def test_wait_ends_early_after_a_change(window):
    desktop = make(window)
    text, _, ok = desktop.act([{"do": "click", "name": "Save"}, {"do": "wait", "seconds": 0.5}])
    assert ok, text
    threading.Timer(0.4, window.process.kill).start()
    started = time.monotonic()
    desktop.act([{"do": "wait", "seconds": 10}])
    assert time.monotonic() - started < 3


def frames(paint, count=60):
    """Feed made frames at 20 per second of made-up time. Return the still time at each frame."""
    clock, seen = [0.0], []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("skydive.desktop.time.monotonic", lambda: clock[0])
        still = Stillness(np.zeros((90, 160), np.int16))
        for i in range(count):
            clock[0] += 0.05
            frame = np.zeros((90, 160), np.int16)
            paint(frame, i)
            still.add(frame)
            seen.append(still.seconds)
    return seen


def test_a_playing_video_counts_as_still():
    noise = np.random.default_rng(1)

    def video(frame, i):
        frame[20:60, 30:110] = noise.integers(0, 255, (40, 80))
    assert max(frames(video)[:12]) >= 0.4


def test_new_content_beside_a_video_is_not_still():
    noise = np.random.default_rng(1)

    def page(frame, i):
        frame[20:60, 30:80] = noise.integers(0, 255, (40, 50))
        for row in range(max(0, i - 20)):       # comments load, one line at a time
            frame[row, 120:150] = 200
    seen = frames(page, 60)
    assert seen[19] >= 0.4 and max(seen[21:]) < 0.12


def test_approval_time_is_not_counted_as_screen_time():
    desktop = make(approve=lambda q: time.sleep(1) or True, front=("PS", "cmd.exe"))
    desktop.act([{"do": "key", "keys": "shift"}])
    assert desktop.approval_time >= 1 and desktop.step_times[0][1] < 1


def test_stop_interrupts_typing(window):
    desktop = make(window)
    threading.Timer(0.3, desktop.stop.set).start()
    started = time.monotonic()
    with pytest.raises(Stopped):
        desktop.act([{"do": "wait", "seconds": 20}])
    assert time.monotonic() - started < 1


def test_pause_holds_actions(window):
    desktop = make(window)
    desktop.hold("talk")
    worker = threading.Thread(target=desktop.act, args=([{"do": "click", "name": "Save"}],))
    worker.start()
    time.sleep(0.5)
    assert window.lines.empty()
    desktop.release("talk")
    worker.join(5)
    assert window.lines.get(timeout=2) == "clicked"


def test_takeover_ignores_our_own_and_small_moves():
    desktop, reasons = make(), []
    takeover = Takeover(desktop, reasons.append, "f9", lambda pressed: None)
    takeover.active = True
    desktop.target = (500, 500)
    takeover._moved(10, 10)
    takeover._moved(500, 500)                 # our own jump
    takeover._moved(505, 503)                 # a small knock
    takeover._pressed(keyboard.Key.f9)        # the talk key is not a stop
    takeover._pressed(keyboard.Key.enter, True)
    assert not reasons
    desktop.asking = True
    takeover._pressed(keyboard.Key.enter)
    assert not reasons
    desktop.asking = False
    takeover._clicked(520, 520, None, True)
    assert reasons == ["you clicked"] and desktop.stop.is_set()


def test_mouse_movement_pauses_until_the_mouse_is_still():
    desktop, pauses = make(), []
    takeover = Takeover(desktop, lambda why: pytest.fail(why), "f9", None,
                        on_pause=pauses.append)
    takeover.active = True
    for i in range(10):
        takeover._moved(520 + i * 20, 520)
    assert pauses == [True] and not desktop.may_run.is_set()
    takeover._resume_when_still()
    assert pauses == [True]
    takeover.since -= 2
    takeover.is_ours = lambda x, y: True      # the pointer is on our window
    takeover._resume_when_still()
    assert pauses == [True]
    takeover.is_ours = lambda x, y: False
    takeover._resume_when_still()
    assert pauses == [True, False] and desktop.may_run.is_set() and not desktop.stop.is_set()


def test_input_in_our_own_window_does_not_stop_claude():
    desktop = make()
    takeover = Takeover(desktop, lambda why: pytest.fail(why), "f9", None, type_key="f8")
    takeover.active = True
    takeover._pressed(keyboard.Key.f8)
    takeover.is_ours, takeover.we_have_focus = lambda x, y: True, lambda: True
    takeover._clicked(5, 5, None, True)
    takeover._pressed(keyboard.Key.enter)


def test_two_reasons_to_pause():
    desktop = make()
    desktop.hold("talk")
    desktop.hold("mouse")
    desktop.release("mouse")
    assert not desktop.may_run.is_set()
    desktop.release("talk")
    assert desktop.may_run.is_set()


def test_names_and_keys():
    a, b = ("button", "Save", (0, 0, 1, 1)), ("button", "Save as", (2, 2, 3, 3))
    assert find_named([a, b], "save") == [a]
    assert find_named([a, b], "sav") == [a, b]
    assert parse_keys("Ctrl+Shift+S") == ["ctrl", "shift", "s"]
    assert parse_keys("ctrl++") == ["ctrl", "+"]
    assert parse_keys("win") == ["cmd"]
    with pytest.raises(StepError):
        parse_keys("ctrl+bogus")
    assert RISKY_NAME.search("Send now") and not RISKY_NAME.search("Sender")
