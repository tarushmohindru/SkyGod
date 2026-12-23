"""Windows-only parts: names and positions of controls (UI Automation), the
front window, approval boxes and speech."""
import ctypes
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from ctypes import wintypes

sys.coinit_flags = 0  # multithreaded COM. comtypes reads this when it is imported.
import comtypes  # noqa: E402
import comtypes.client  # noqa: E402

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

# Without declared types, 64-bit window handles can be cut to 32 bits.
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
_EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [_EnumProc, wintypes.LPARAM]

CONTROL_TYPES = {
    50000: "button", 50002: "checkbox", 50003: "combobox", 50004: "edit", 50005: "link",
    50007: "list item", 50011: "menu item", 50013: "radio", 50015: "slider", 50016: "spinner",
    50019: "tab", 50024: "tree item", 50029: "data item", 50030: "document", 50031: "button",
}
NAME, CONTROL_TYPE, RECT, ENABLED, OFFSCREEN = 30005, 30003, 30001, 30010, 30022
TREE_DESCENDANTS = 4


def set_dpi_aware():
    """Make screenshots and clicks use the same real pixels at any display scale."""
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))  # per monitor, v2
    except AttributeError:
        user32.SetProcessDPIAware()


def _pid(hwnd):
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def front_window():
    """Return (title, process file name) of the front window."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return "", ""
    title = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(hwnd, title, 300)
    process = ""
    handle = kernel32.OpenProcess(0x1000, False, _pid(hwnd))  # query limited information
    if handle:
        path = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            process = os.path.basename(path.value).lower()
        kernel32.CloseHandle(handle)
    return title.value, process


def _windows_to_read():
    """The front window, plus menus and popups of the same process above it."""
    front = user32.GetForegroundWindow()
    if not front:
        return []
    pid, found = _pid(front), []

    def visit(hwnd, _):
        if hwnd == front:
            return False  # windows arrive top first, so the rest are behind it
        if user32.IsWindowVisible(hwnd) and _pid(hwnd) == pid:
            found.append(hwnd)
        return True

    user32.EnumWindows(_EnumProc(visit), 0)
    return found[:5] + [front]


class Elements:
    """Reads controls in one cached call for each window. An app that hangs
    cannot block us, because the call runs on its own thread with a time limit."""

    def __init__(self, timeout=1.5):
        self.timeout = timeout
        self._new_worker()

    def _new_worker(self):
        self.uia = None
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="uia")

    def __call__(self):
        try:
            return self.pool.submit(self._read).result(self.timeout)
        except FutureTimeout:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self._new_worker()
        except Exception:  # COM errors: the window closed while we read it
            pass
        return []

    def _start(self):
        comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        module = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(
            module.CUIAutomation, interface=module.IUIAutomation)
        cache = uia.CreateCacheRequest()
        for prop in (NAME, CONTROL_TYPE, RECT):
            cache.AddProperty(prop)
        condition = uia.CreateAndCondition(
            uia.CreatePropertyCondition(ENABLED, True),
            uia.CreatePropertyCondition(OFFSCREEN, False))
        return uia, cache, condition

    def _read(self):
        if self.uia is None:
            self.uia = self._start()
        uia, cache, condition = self.uia
        out = []
        for hwnd in _windows_to_read():
            found = uia.ElementFromHandle(hwnd).FindAllBuildCache(
                TREE_DESCENDANTS, condition, cache)
            for i in range(found.Length):
                item = found.GetElement(i)
                kind = CONTROL_TYPES.get(item.CachedControlType)
                if not kind:
                    continue
                name = " ".join((item.CachedName or "").split())
                if not name and kind != "edit":
                    continue
                box = item.CachedBoundingRectangle
                if box.right > box.left and box.bottom > box.top:
                    out.append((kind, name, (box.left, box.top, box.right, box.bottom)))
        return out


def ask_yes_no(question):
    # Yes/No, warning icon, "No" is the default, always on top.
    flags = 0x4 | 0x30 | 0x100 | 0x40000 | 0x10000
    return user32.MessageBoxW(None, question, "Skydive clone: allow this?", flags) == 6


def caps_lock_on():
    return bool(user32.GetKeyState(0x14) & 1)


class Speaker:
    """Text to speech with the voice that Windows already has."""

    def __init__(self):
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="speech")
        self.voice = None

    def _say(self, text):
        if self.voice is None:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            self.voice = comtypes.client.CreateObject("SAPI.SpVoice")
        self.voice.Speak(text, 1 | 2 | 16)  # async, drop earlier speech, plain text

    def say(self, text):
        self.pool.submit(self._say, text)

    def finish(self, timeout=15):
        """Wait until the speech ends, so that the app does not close during a sentence."""
        def wait():
            if self.voice is not None:
                self.voice.WaitUntilDone(int(timeout * 1000))
        self.pool.submit(wait).result(timeout + 1)

    def hush(self):
        self.say("")
