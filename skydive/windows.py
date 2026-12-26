"""Windows-only parts: names and positions of controls (UI Automation), the
front window, approval boxes and speech."""
import ctypes
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from ctypes import wintypes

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
_last_front = None      # the last front window that is not our own


user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.WindowFromPoint.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.IsWindow.argtypes = [wintypes.HWND]
user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]


def start_com():
    """Start COM on the calling thread and return comtypes. Do not call it on the main
    thread: Qt needs another COM mode there, and the first import sets the mode."""
    sys.coinit_flags = 0  # multithreaded; comtypes reads this when it is imported
    import comtypes
    import comtypes.client
    comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
    return comtypes


# ---- the mouse ----
class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_int32), ("dy", ctypes.c_int32), ("data", ctypes.c_uint32),
                ("flags", ctypes.c_uint32), ("time", ctypes.c_uint32), ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    _fields_ = [("type", ctypes.c_uint32), ("mouse", _MouseInput)]  # type 0 is the mouse


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]


def click(x, y, button="left", count=1):
    """Move and click in one call. Windows puts no other input between the events of one
    call, so the click goes to the correct point although the user moves the mouse."""
    left, top, width, height = (user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    px, py = (int((v - start + 0.5) * 65536 / size)     # 65536 units for the whole desktop
              for v, start, size in ((x, left, width), (y, top, height)))
    down, up = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[button]
    flags = [0x1 | 0x8000 | 0x4000] + [down, up] * count
    events = (_Input * len(flags))(*(_Input(0, _MouseInput(px, py, 0, f, 0, 0)) for f in flags))
    if user32.SendInput(len(flags), events, ctypes.sizeof(_Input)) != len(flags):
        raise ValueError("Windows did not accept the click")


# ---- our own window ----
def we_have_focus():
    hwnd = user32.GetForegroundWindow()
    return bool(hwnd) and _pid(hwnd) == os.getpid()


def is_ours(x, y):
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    return bool(hwnd) and _pid(hwnd) == os.getpid()


def other_front_window():
    """The handle of the front window, or None when it is our own."""
    hwnd = user32.GetForegroundWindow()
    return hwnd if hwnd and _pid(hwnd) != os.getpid() else None


def focus(hwnd):
    if hwnd and user32.IsWindow(hwnd):
        user32.SetForegroundWindow(hwnd)


def hide_from_capture(hwnd):
    user32.SetWindowDisplayAffinity(hwnd, 0x11)


def animations_on():
    """False when the user turned off animation effects in the Windows settings."""
    value = wintypes.BOOL(True)
    user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)
    return bool(value.value)


def set_click_through(hwnd, on):
    style = user32.GetWindowLongPtrW(hwnd, -20) | 0x80000
    user32.SetWindowLongPtrW(hwnd, -20, style | 0x20 if on else style & ~0x20)


def on_hotkey(vk, callback):
    """Call back each time the key is pressed in any app. Blocks: use a thread. Windows lets
    a program that receives a hotkey take the focus, which it does not permit otherwise."""
    if not user32.RegisterHotKey(None, 1, 0x4000, vk):  # no auto-repeat
        return False
    message = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        if message.message == 0x0312:
            callback()
    return True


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


def _front():
    """The front window. While our own bar is in front, the window that was there before it."""
    global _last_front
    _last_front = other_front_window() or _last_front
    return _last_front if _last_front and user32.IsWindow(_last_front) else None


def front_window():
    """Return (title, process file name) of the front window."""
    hwnd = _front()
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
    front = _front()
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
        comtypes = start_com()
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
            self.voice = start_com().client.CreateObject("SAPI.SpVoice")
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
