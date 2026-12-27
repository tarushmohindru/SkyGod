"""Release regressions. Never connect to Claude or send physical input."""
from unittest.mock import MagicMock, Mock

import pytest

from skygod import desktop
from skygod.app import App


@pytest.fixture
def pc(monkeypatch):
    win = Mock()
    win.caps_lock_on.return_value = False
    win.front_window.return_value = ("Notes.txt - Notepad", "notepad.exe")
    win.open_windows.return_value = [(1, "Notes.txt - Notepad", "notepad.exe", False, (0, 0, 5, 5))]
    monkeypatch.setattr(desktop, "windows", win)
    monkeypatch.setattr(desktop.keyboard, "Controller", MagicMock())
    monkeypatch.setattr(desktop.mouse, "Controller", Mock())
    pc = desktop.Desktop(lambda q: False, elements=Mock())
    pc.monitor = {"width": 1280, "height": 720}
    pc.look = Mock(return_value=("screen", None))
    pc.settle = Mock()
    return pc


def test_no_input_after_launch_timeout(pc, monkeypatch):
    desktop.windows.start_menu.return_value = {"Calendar": "id"}
    monkeypatch.setattr(desktop.time, "monotonic", Mock(side_effect=range(0, 200, 15)))
    _, _, ok = pc.act([{"do": "app", "name": "Calendar"}, {"do": "type", "text": "123"}])
    assert not ok and not pc.keyboard.method_calls


def test_existing_note_requires_review(pc):
    pc.field_text.return_value = "existing text"
    _, _, ok = pc.act([{"do": "app", "name": "Notepad"}, {"do": "type", "text": "hello"}])
    assert not ok and not pc.keyboard.method_calls
    desktop.windows.set_clipboard.assert_not_called()


def test_mismatch_stops_before_enter(pc):
    pc._check_typed = Mock(return_value="CHECK IT")
    _, _, ok = pc.act([{"do": "type", "text": "abc"}, {"do": "key", "keys": "enter"}])
    assert not ok
    pc.keyboard.tap.assert_not_called()


def test_clipboard_restore_does_not_repeat_text(pc):
    desktop.windows.set_clipboard.side_effect = [None, OSError("busy")]
    pc._check_typed = Mock(return_value=None)
    _, _, ok = pc.act([{"do": "type", "text": "hello"}])
    assert not ok
    pc.keyboard.tap.assert_called_once_with("v")
    pc.keyboard.type.assert_not_called()


def test_takeover_after_answer(pc, monkeypatch):
    monkeypatch.setattr(desktop.mouse, "Listener", Mock())
    monkeypatch.setattr(desktop.keyboard, "Listener", Mock())
    desktop.windows.is_ours.return_value = False
    listener = desktop.Takeover(pc, Mock(), "f9", Mock())
    listener.active = True
    pc.answered = desktop.time.monotonic()
    listener._clicked(10, 15, None, True)
    assert pc.stop.is_set()


def test_failed_microphone_releases_pause(pc):
    app = App.__new__(App)
    app.desktop, app.ui, app.microphone = pc, Mock(), Mock()
    app.microphone.start.side_effect = OSError("missing microphone")
    app.talk(True)
    assert pc.may_run.is_set()
