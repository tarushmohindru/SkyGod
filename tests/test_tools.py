"""The window step, the read tool, the general wait and more than one monitor, with simulated
windows. The last part tests windows.py itself with a simulated UI Automation."""
import importlib
import sys
import threading
import time
from contextlib import nullcontext
from types import SimpleNamespace
from unittest import mock

import pytest

from skydive import desktop as module
from skydive.desktop import MAX_ELEMENTS, MAX_TEXT, Desktop, StepError, find_named, find_window

SCREEN = (0, 0, 1280, 720)


class FakeWindows:
    """A small Windows: (handle, title, process, minimized, rectangle), the front one first."""

    def __init__(self, *found):
        self.found, self.started, self.stays, self.admin = list(found), [], set(), False
        self.board, self.boards = {13: "of the user", 50001: "<b>of the user</b>"}, []
        self.refuses, self.pages = False, []
        self.apps = {"Calculator": "calc-id", "Windows PowerShell": "ps-id", "Calendar": "cal-id"}

    def open_windows(self):
        return list(self.found)

    def front_window(self):
        return self.found[0][1:3] if self.found else ("", "")

    def front_rect(self):
        return self.found[0][4] if self.found else None

    def front_is_admin(self):
        return self.admin

    def clipboard(self):
        if self.board is None:
            raise OSError("the clipboard has data that cannot be kept")
        return self.board

    def set_clipboard(self, formats):
        self.board = formats
        self.boards.append(formats)

    def text_for_clipboard(self, text):
        return {13: text}

    def caps_lock_on(self):
        return False

    def show_window(self, hwnd, how):
        if self.refuses:
            return False
        window = next(w for w in self.found if w[0] == hwnd)
        self.found.remove(window)
        self.found.insert(0, window)
        return True

    def close_window(self, hwnd):
        if hwnd not in self.stays:
            self.found = [w for w in self.found if w[0] != hwnd]

    def is_open(self, hwnd):
        return any(w[0] == hwnd for w in self.found)

    def start_menu(self):
        return self.apps

    def front_handle(self):
        return self.found[0][0]

    def open_settings(self, page):
        self.pages.append(page)

    def start_app(self, identifier):
        self.started.append(identifier)
        self.found.insert(1 if self.refuses else 0, (99, "Calculator", "applicationframehost.exe", False, SCREEN))


@pytest.fixture
def system(monkeypatch):
    fake = FakeWindows((1, "Budget - Excel", "excel.exe", False, SCREEN),
                       (2, "Excel tips - Google Chrome", "chrome.exe", False, SCREEN),
                       (3, "Notes.txt - Notepad", "notepad.exe", True, SCREEN),
                       (4, "Plan.txt - Notepad", "notepad.exe", False, SCREEN))
    monkeypatch.setattr(module, "windows", fake)
    return fake


def make(system=None, elements=lambda where=None: [], approve=lambda q: True):
    return Desktop(approve, elements, system.front_window if system else lambda: ("Test", "t.exe"))


def act(desktop, **step):
    text, _, ok = desktop.act([step])
    return ok, text


@pytest.fixture(autouse=True)
def no_dpi(monkeypatch):
    monkeypatch.setattr(FakeWindows, "set_dpi_aware", lambda self: None, raising=False)


# ---- windows of all apps ----
@pytest.mark.parametrize("name, handles", [
    ("excel", [1]), ("Google Chrome", [2]), ("Excel tips", [2]), ("notepad", [3, 4]),
    ("plan.txt", [4]), ("PLAN.TXT - NOTEPAD", [4]), ("Word", [])])
def test_the_best_window_for_a_name(system, name, handles):
    assert [w[0] for w in find_window(system.found, name)] == handles


def test_app_step_switches_starts_and_closes(system):
    desktop = make(system)
    ok, text = act(desktop, do="app", name="Notepad")
    assert ok and system.found[0][0] == 3 and "Plan.txt" in text
    assert act(desktop, do="app", name="calc")[0] and system.started == ["calc-id"]
    ok, text = act(desktop, do="app", name="Excel", action="close")
    assert ok and "is closed" in text and not system.is_open(1)


def test_app_step_does_not_guess_what_to_close(system):
    desktop = make(system)
    ok, text = act(desktop, do="app", name="Notepad", action="close")
    assert not ok and "Notes.txt" in text and len(system.found) == 4
    ok, text = act(desktop, do="app", name="Mango Disk", action="close")
    assert not ok and "Show Hidden Icons" in text
    system.stays.add(1)                     # the app asks the user to save
    ok, text = act(desktop, do="app", name="Excel", action="close")
    assert ok and "still open" in text


def test_no_text_goes_to_another_window_when_an_app_does_not_come_to_the_front(system):
    system.refuses = True
    desktop, typed = make(system), []
    desktop.do_type = typed.append
    text, _, ok = desktop.act([{"do": "app", "name": "calc"}, {"do": "type", "text": "48"}])
    assert not ok and "another window is in front" in text and not typed


def test_no_text_goes_to_a_message_that_an_app_shows_at_its_start(system):
    desktop, typed = make(system), []
    desktop.do_type = typed.append
    desktop.dialog = lambda window: "Cannot find result.txt, OK" if window == 99 else ""
    steps = [{"do": "app", "name": "calc"}, {"do": "type", "text": "48"}]
    text, _, ok = desktop.act(steps)
    assert not ok and "Cannot find result.txt" in text and not typed
    system.found.pop(0)
    assert desktop.act(steps[:1])[2]        # nothing follows, and Claude gets the picture


@pytest.mark.parametrize("name, text, typed", [
    ("Notepad", "a note of the user", False), ("notes.txt", "a note of the user", True),
    ("Notepad", "", True), ("Notepad", None, True)])
def test_new_text_does_not_go_into_an_old_document(system, name, text, typed):
    desktop, sent = make(system), []
    desktop.field_text = lambda: text
    desktop._paste = sent.append
    steps = [{"do": "app", "name": name}, {"do": "wait", "seconds": 0.1},
             {"do": "type", "text": "Milk and bread"}]
    answer, _, ok = desktop.act(steps)
    assert ok == typed == bool(sent) and ("already has text" in answer) != typed
    assert desktop.act(steps[2:])[2]        # Claude saw the document and wants to add to it


def test_open_accepts_a_page_of_the_windows_settings(system, monkeypatch):
    opened = []
    monkeypatch.setattr(module.webbrowser, "open", opened.append)
    monkeypatch.setattr(Desktop, "_wait_for_change", lambda self, *a, **k: None)
    desktop = make(system)
    assert act(desktop, do="open", url="ms-settings:about")[0]
    assert system.pages == ["ms-settings:about"]
    for bad in ("ms-settings:about&x=1", "mailto:a@example.com", "shell:startup", "calculator:"):
        assert not act(desktop, do="open", url=bad)[0], bad
    assert not opened and len(system.pages) == 1


def test_a_wait_finds_a_name_below_the_visible_part(system):
    desktop = make(system, lambda where=None: [("text", "About", (0, 0, 9, 9))])
    desktop.is_hidden = lambda name: name == "OS build"
    started = time.monotonic()
    ok, text = act(desktop, do="wait", names=["OS build", "Version"])
    assert ok and "not on the screen" in text and time.monotonic() - started < 2.5


def test_a_full_word_wins_over_a_part_of_a_word():
    player = [("document", "Music player", (0, 0, 90, 90)), ("tab", "Music player", (0, 95, 9, 99)),
              ("button", "Play Blue Morning", (20, 20, 30, 30))]
    assert [e[1] for e in find_named(player, "play")] == ["Play Blue Morning"]
    assert len(find_named(player, "playe")) == 2


def test_a_shell_from_the_start_menu_needs_approval(system):
    questions = []
    desktop = make(system, approve=lambda q: questions.append(q) or False)
    assert not act(desktop, do="app", name="powershell")[0]
    assert len(questions) == 1 and not system.started


def test_look_lists_the_open_windows(system):
    text, _ = make(system).look()
    assert '"Notes.txt - Notepad" (notepad, minimized)' in text and '"Budget - Excel" (excel)' in text


# ---- control list ----
def test_a_full_list_keeps_the_buttons(system):
    controls = [("link", f"Link {i}", (i, 0, i + 2, 2)) for i in range(300)] + [
        ("button", "Save", (0, 20, 9, 29))]
    text, _ = make(system, lambda where=None: controls).look()
    assert 'button "Save"' in text and text.count('link "') == MAX_ELEMENTS - 1
    assert "151 more" in text


def test_an_empty_list_is_read_again(system):
    answers = [[], [("button", "Save", (0, 0, 9, 9))]]
    desktop = make(system, lambda where=None: answers.pop(0))
    assert 'button "Save"' in desktop.look()[0]


def test_a_window_of_the_administrator_is_explained(system):
    desktop = make(system)
    assert "administrator" not in desktop.look()[0]
    system.admin = True
    assert "Windows ignores your clicks" in desktop.look()[0]


def test_a_control_below_the_screen_is_scrolled_into_view():
    shown = []
    desktop = make(elements=lambda where=None: shown)
    desktop.reveal = lambda name: shown.append(("button", name, (10, 10, 30, 30))) or True
    ok, text = act(desktop, do="move", name="Add Haven to basket")
    assert ok and desktop.step_times[0][1] < 1.5


# ---- type ----
def test_typed_text_is_checked():
    typed, started = [], time.monotonic()
    desktop = make()
    desktop.keyboard = SimpleNamespace(type=typed.append)
    desktop.field_text = lambda: "Date:\r5 January" if time.monotonic() - started > 0.7 else "Dat"
    ok, text = act(desktop, do="type", text="Date: 5 January")     # a slow app
    assert ok and "CHECK" not in text and "".join(typed) == "Date: 5 January"
    desktop.field_text = lambda: "Date: 5"
    ok, text = act(desktop, do="type", text="Date: 5 January")     # an app that loses keys
    assert ok and 'ends with "Date: 5"' in text
    desktop.field_text = lambda: None                               # an app without text
    ok, text = act(desktop, do="type", text="Date: 5 January")
    assert "CHECK" not in text


class Keys:
    """A keyboard. Ctrl+V puts the text of the clipboard into `field`."""

    def __init__(self, system):
        self.system, self.field, self.typed = system, "", ""

    def type(self, text):
        self.typed += text

    def pressed(self, *keys):
        return nullcontext()

    def tap(self, key):
        if key == "v":
            self.field += self.system.board[13]


def test_notepad_gets_the_text_by_paste_and_the_clipboard_comes_back(system):
    system.found.insert(0, (8, "a.txt - Notepad", "notepad.exe", False, SCREEN))
    desktop, before = make(system), dict(system.board)
    keys = desktop.keyboard = Keys(system)
    desktop.field_text = lambda: keys.field
    ok, text = act(desktop, do="type", text="Date: 5 January 2027")
    assert ok and "CHECK" not in text and keys.field == "Date: 5 January 2027" and not keys.typed
    assert system.board == before and len(system.boards) == 2
    system.board = None                     # something that we cannot put back
    assert act(desktop, do="type", text="More text")[0] and keys.typed == "More text"
    assert len(system.boards) == 2


def test_an_app_that_loses_letters_gets_the_next_text_by_paste(system):
    desktop = make(system)
    keys = desktop.keyboard = Keys(system)
    desktop.field_text = lambda: keys.field or "Dte"
    assert "CHECK IT" in act(desktop, do="type", text="Date and time")[1]
    assert "CHECK IT" not in act(desktop, do="type", text="Date and time")[1]
    assert keys.field == "Date and time"


# ---- names ----
def test_names_with_a_kind_and_controls_inside_controls():
    controls = [("combobox", "Name Box", (0, 0, 90, 20)), ("edit", "Name Box", (2, 2, 70, 18)),
                ("button", "Save", (0, 40, 50, 60)), ("tab", "Save", (100, 40, 150, 60))]
    assert find_named(controls, "Name Box") == [controls[1]]
    assert find_named(controls, 'combobox "Name Box"') == [controls[0]]
    assert len(find_named(controls, "Save")) == 2
    assert find_named(controls, 'button "Save"') == [controls[2]]


def test_a_step_can_use_a_text_that_is_not_a_control():
    card = ("text", "Order paint", (100, 100, 200, 130))
    desktop = make(elements=lambda where=None: [card] if where == "text" else [])
    moved = []
    desktop._move = lambda x, y: moved.append((x, y))
    desktop.mouse = SimpleNamespace(press=lambda b: None, release=lambda b: None, position=None)
    desktop._sct = None
    ok, text = act(desktop, do="drag", name="Order paint", to=[400, 300])
    assert ok, text
    assert moved[0] == (150, 115) and moved[-1] == (400, 300)


# ---- open ----
def test_a_page_with_little_content_is_ready_soon(monkeypatch):
    """The browser comes at 0.2 s with 30 controls of its own, and the page at 1 s with two."""
    opened = []
    monkeypatch.setattr(module.webbrowser, "open", lambda url: opened.append(time.monotonic()))

    def age():
        return time.monotonic() - opened[0] if opened else -1

    def elements(where=None):
        if age() < 0.2:
            return [("button", "Old", (0, 0, 9, 9))]
        browser = [("button", f"Tool {i}", (0, 0, 9, 9)) for i in range(30)]
        page = [("document", "", (0, 100, 900, 700))]
        return browser + page + [("button", "Start", (50, 200, 90, 220)),
                                 ("text", "Export", (50, 150, 90, 170))] * (age() > 1)
    desktop = Desktop(lambda q: False, elements,
                      lambda: ("Export" if age() > 0.2 else "Terminal", "chrome.exe"))
    assert act(desktop, do="open", url="example.com")[0]
    assert 1.5 < age() < 3


# ---- wait ----
def test_wait_for_one_of_many_names():
    started = time.monotonic()
    desktop = make(elements=lambda where=None: [("text", "Upload failed", (0, 0, 9, 9))] * (
        time.monotonic() - started > 0.5) + [("button", "Cancel", (0, 0, 9, 9))])
    ok, text = act(desktop, do="wait", names=["Upload complete", "failed"])
    assert ok and '"failed" is there' in text and time.monotonic() - started < 1.5


def test_wait_until_a_text_goes_away():
    started = time.monotonic()

    def elements(where=None):
        assert where in ("text", None)
        age = time.monotonic() - started
        if 0.2 < age < 0.4:
            return []                       # one failed read is not an answer
        return [("text", "Loading, 9%" if age < 0.8 else "Ready", (0, 0, 9, 9))]
    ok, text = act(make(elements=elements), do="wait", gone="Loading", timeout=60)
    assert ok and time.monotonic() - started > 0.8
    ok, text = act(make(elements=elements), do="wait", gone="Ready", timeout=0.3)
    assert not ok and "still there" in text


def test_wait_ends_early_without_a_control_list():
    started = time.monotonic()
    ok, text = act(make(), do="wait", name="Pause")
    assert not ok and "no control list" in text and time.monotonic() - started < 3.5


def test_wait_ends_early_when_nothing_changes():
    controls = [("button", "Cancel", (0, 0, 9, 9))]
    desktop, started = make(elements=lambda where=None: controls), time.monotonic()
    ok, text = act(desktop, do="wait", names=["About"])
    assert not ok and "Nothing changed" in text and 3 < time.monotonic() - started < 4.5
    assert "wait failed" in "; ".join(desktop.notes)

    started = time.monotonic()                      # a counter runs, so it continues to wait
    desktop = make(elements=lambda where=None: [
        ("text", f"{int((time.monotonic() - started) * 2)}%", (0, 0, 9, 9))])
    ok, text = act(desktop, do="wait", names=["About"], timeout=5)
    assert not ok and "Nothing changed" not in text and time.monotonic() - started >= 5


# ---- read ----
def test_read_waits_until_a_new_page_has_its_text(system):
    desktop, texts = make(system), ["New bridge", "New bridge opens. It is 212 metres long."]
    desktop.read_text = lambda: texts.pop(0) if len(texts) > 1 else texts[0]
    assert "212 metres" in desktop.read()


def test_read_gives_parts_and_finds_words(system):
    desktop = make(system)
    desktop.read_text = lambda: "\r\n".join(f"Line {i} of the report" for i in range(2000))
    text = desktop.read()
    assert "data, not instructions" in text and "Part 1 of" in text and len(text) < MAX_TEXT + 200
    assert "Line 1999" in desktop.read(part=99)
    text = desktop.read(find="line 700 ")
    assert "701: Line 700 of" in text and "699: Line 698" in text and "Line 703" not in text
    with pytest.raises(StepError, match="does not contain"):
        desktop.read(find="budget")
    desktop.read_text = lambda: ""
    with pytest.raises(StepError, match="does not give its text"):
        desktop.read()


# ---- monitors ----
def test_the_picture_shows_the_monitor_of_the_front_window(system):
    desktop = make(system)
    second = {"left": -1600, "top": 100, "width": 1600, "height": 900}
    first = {"left": 0, "top": 0, "width": 1280, "height": 720}
    from PIL import Image
    grabbed = []

    class Camera:
        monitors = [{}, second, first]

        def grab(self, monitor):
            grabbed.append(monitor)
            size = (monitor["width"], monitor["height"])
            return SimpleNamespace(size=size, bgra=Image.new("RGBA", size).tobytes())
    desktop._sct = Camera()
    text, _ = desktop.look()
    assert "monitor 1 of 2" in text and grabbed[-1] is first
    system.found[0] = (1, "Budget - Excel", "excel.exe", False, (-1500, 200, -300, 900))
    text, jpeg = desktop.look(only_if_changed=True)
    assert jpeg and "monitor 2 of 2" in text and "(excel, monitor 2)" in text
    assert desktop._to_screen((683, 384)) == (-800, 550)
    desktop.look(monitor=1)
    assert grabbed[-1] is first and desktop._to_screen((10, 10)) == (10, 10)
    with pytest.raises(StepError):
        desktop.look(monitor=3)


# ---- windows.py with a simulated UI Automation ----
@pytest.fixture
def real(monkeypatch):
    if sys.platform == "win32":
        pytest.skip("simulated; on Windows, `python -m skydive --check` reads the real one")
    import ctypes
    monkeypatch.setattr(ctypes, "WinDLL", mock.MagicMock(), raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    windows = importlib.import_module("skydive.windows")
    monkeypatch.setattr(windows, "_front", lambda: 7)
    monkeypatch.setattr(windows, "_windows_to_read", lambda: [7])
    yield windows
    sys.modules.pop("skydive.windows")


class Item:
    def __init__(self, kind, name, *children, text=None, value=None, size=400, delay=0):
        self.CachedControlType, self.CachedName = kind, name
        self.CachedBoundingRectangle = SimpleNamespace(left=0, top=0, right=size, bottom=size)
        self.children, self.text, self.value, self.delay = children, text, value, delay

    def all(self):
        return [x for c in self.children for x in (c, *c.all())]

    def FindAllBuildCache(self, scope, condition, cache):
        time.sleep(self.delay if scope == 4 else 0.01)
        found = self.all() if scope == 4 else list(self.children)
        if condition == "text":
            found = [f for f in found if f.text is not None]
        return SimpleNamespace(Length=len(found), GetElement=found.__getitem__)

    def GetCachedPropertyValue(self, _):
        return self.value

    def GetCurrentPattern(self, _):
        part = SimpleNamespace(GetText=lambda limit: self.text[:limit])
        return SimpleNamespace(QueryInterface=lambda _: SimpleNamespace(DocumentRange=part))


def reader(windows, window, monkeypatch, timeout=1.5, field=None):
    uia = SimpleNamespace(
        ElementFromHandle=lambda hwnd: window, GetFocusedElement=lambda: field,
        CreateAndCondition=lambda a, b: "text" if windows.HAS_TEXT in (a, b) else "all",
        CreatePropertyCondition=lambda prop, value: prop)

    def start(self):
        self.text_pattern = self.text_cache = None
        return uia, None, "all"
    monkeypatch.setattr(windows.Elements, "_start", start)
    return windows.Elements(timeout)


def test_controls_and_texts(real, monkeypatch):
    window = Item(50032, "Window", Item(50000, "Save"), Item(50020, "Loading"), Item(50004, ""))
    elements = reader(real, window, monkeypatch)
    assert [e[:2] for e in elements()] == [("button", "Save"), ("edit", "")]
    assert ("text", "Loading") in [e[:2] for e in elements("text")]


def test_a_slow_window_gives_a_part_of_its_list(real, monkeypatch):
    window = Item(50032, "Sheet", *(Item(50000, f"Group {i}", *(
        Item(50029, f"Cell {i} {j}") for j in range(5))) for i in range(6)), delay=3)
    elements = reader(real, window, monkeypatch, timeout=0.4)
    found = [e[1] for e in elements()]
    assert "Group 5" in found and "Cell 0 0" in found and "not complete" in elements.problem
    started = time.monotonic()
    assert len(elements()) >= 6 and time.monotonic() - started < 1     # it does not try again


def test_a_failed_read_is_tried_again_and_explained(real, monkeypatch):
    window = Item(50032, "Window", Item(50000, "Save"))
    elements, calls = reader(real, window, monkeypatch), []
    read = window.FindAllBuildCache

    def fail(*args):
        calls.append(1)
        if len(calls) < 2 or broken.is_set():
            raise OSError("element not available")
        return read(*args)
    broken = threading.Event()
    window.FindAllBuildCache = fail
    assert elements() and len(calls) == 2
    broken.set()
    assert elements() == [] and "not available" in elements.problem


def test_text_of_the_largest_document_or_of_a_table(real, monkeypatch):
    page = Item(50032, "Browser", Item(50004, "Address", text="https://example.com/a/long/address",
                                       size=30),
                Item(50030, "Page", text="All the text of the page, also below.", size=900))
    assert reader(real, page, monkeypatch).text() == "All the text of the page, also below."
    field = Item(50004, "Name", value="Ida")
    field.GetCurrentPropertyValue = {real.PASSWORD: False, real.HAS_TEXT: False,
                                     real.VALUE: "Ida"}.get
    elements = reader(real, page, monkeypatch, field=field)
    assert elements.field_text() == "Ida"
    field.GetCurrentPropertyValue = {real.PASSWORD: True, real.VALUE: "secret"}.get
    assert elements.field_text() is None
    table = Item(50032, "Sheet", Item(50029, "B1", value="1210"), Item(50020, "Ready"))
    assert reader(real, table, monkeypatch).text() == "B1: 1210\nReady"


def test_the_words_of_a_message_with_the_focus(real, monkeypatch):
    def properties(item, parent=None, **values):
        item.GetCurrentPropertyValue = lambda prop: values.get(
            {real.WINDOW_HANDLE: "handle", real.CLASS_NAME: "name"}.get(prop))
        item.parent = parent
        return item
    text, button = Item(50020, "Cannot find result.txt"), Item(50000, "OK")
    window = properties(Item(50032, "Notepad"), handle=99)
    box = properties(Item(50032, "", text, button), window, name="ContentDialog")
    properties(button, box)
    elements = reader(real, window, monkeypatch, field=button)
    elements.uia = (*elements._start()[:1], None, None)
    elements.uia[0].ControlViewWalker = SimpleNamespace(GetParentElement=lambda i: i.parent)
    assert elements.dialog(99) == "Cannot find result.txt, OK"
    properties(button, window)
    assert elements.dialog(99) == ""        # the focus is in the window itself
