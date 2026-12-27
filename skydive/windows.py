"""Windows-only parts: names and positions of controls (UI Automation), the
front window, the mouse and approval boxes."""
import ctypes
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from ctypes import wintypes

from PIL import Image

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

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
VALUE, PASSWORD, HAS_TEXT = 30045, 30019, 30040
TEXT_PATTERN, SCROLL_ITEM_PATTERN = 10014, 10017
TREE_CHILDREN, TREE_DESCENDANTS = 2, 4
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
user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindow.restype = wintypes.HWND
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
advapi32.OpenProcessToken.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
advapi32.GetTokenInformation.argtypes = [
    wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HANDLE
kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
kernel32.GlobalSize.argtypes = [wintypes.HANDLE]
kernel32.GlobalSize.restype = ctypes.c_size_t
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
user32.GetDC.argtypes = [wintypes.HWND]
user32.GetDC.restype = wintypes.HDC
user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
gdi32.CreateCompatibleDC.restype = wintypes.HDC
gdi32.CreateDIBSection.argtypes = [
    wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p),
    wintypes.HANDLE, wintypes.DWORD]
gdi32.CreateDIBSection.restype = wintypes.HBITMAP
gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
gdi32.SelectObject.restype = wintypes.HGDIOBJ
gdi32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
gdi32.StretchBlt.argtypes = [wintypes.HDC, *[ctypes.c_int] * 4, wintypes.HDC,
                             *[ctypes.c_int] * 4, wintypes.DWORD]
gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
gdi32.DeleteDC.argtypes = [wintypes.HDC]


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
    """Return False when this version of Windows cannot do it."""
    return bool(user32.SetWindowDisplayAffinity(hwnd, 0x11))


def copy_behind(hwnd, scale):
    """A small picture of the screen at the place of our window, which must be hidden from
    captures. Not with mss: it asks for a type of copy that can make the pointer flicker."""
    left, top, right, bottom = _rect(hwnd)
    width, height = max(1, round((right - left) * scale)), max(1, round((bottom - top) * scale))
    header = (ctypes.c_uint32 * 10)(    # 32-bit pixels, the top line first
        40, width, ctypes.c_uint32(-height).value, 1 | 32 << 16)
    pixels, screen = ctypes.c_void_p(), user32.GetDC(None)
    memory = gdi32.CreateCompatibleDC(screen)
    bitmap = gdi32.CreateDIBSection(screen, header, 0, ctypes.byref(pixels), None, 0)
    try:
        if not bitmap:
            raise OSError("Windows gave no memory for the picture")
        old = gdi32.SelectObject(memory, bitmap)
        gdi32.SetStretchBltMode(memory, 4)          # use the average of the pixels
        done = gdi32.StretchBlt(memory, 0, 0, width, height, screen, left, top,
                                right - left, bottom - top, 0xCC0020)
        gdi32.GdiFlush()
        data = ctypes.string_at(pixels, width * height * 4) if done else None
        gdi32.SelectObject(memory, old)
    finally:
        gdi32.DeleteObject(bitmap)
        gdi32.DeleteDC(memory)
        user32.ReleaseDC(None, screen)
    if data is None:
        raise OSError("Windows did not copy the screen")
    return Image.frombytes("RGB", (width, height), data, "raw", "BGRX")


def transparency_on():
    """False when the user turned off transparency effects in the Windows settings."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows"
                            r"\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:
        return True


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


def _title(hwnd):
    title = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(hwnd, title, 300)
    return title.value


def _process(pid):
    """The file name of a program, in lower case."""
    name, handle = "", kernel32.OpenProcess(0x1000, False, pid)  # query limited information
    if handle:
        path = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size)):
            name = os.path.basename(path.value).lower()
        kernel32.CloseHandle(handle)
    return name


def _rect(hwnd):
    box = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(box))
    return box.left, box.top, box.right, box.bottom


def front_window():
    """Return (title, process file name) of the front window."""
    hwnd = _front()
    return (_title(hwnd), _process(_pid(hwnd))) if hwnd else ("", "")


def front_is_admin():
    """True when the front window runs as administrator and this app does not. Windows then
    ignores our clicks and keys in that window."""
    hwnd = _front()
    return bool(hwnd) and _is_admin(_pid(hwnd)) and not _is_admin(os.getpid())


def _is_admin(pid):
    process = kernel32.OpenProcess(0x1000, False, pid)
    if not process:
        return False                    # unknown
    token, admin, size = wintypes.HANDLE(), wintypes.DWORD(), wintypes.DWORD()
    try:
        if not advapi32.OpenProcessToken(process, 8, ctypes.byref(token)):
            return ctypes.get_last_error() == 5     # access denied: it has more rights than we
        advapi32.GetTokenInformation(token, 20, ctypes.byref(admin), 4, ctypes.byref(size))
        kernel32.CloseHandle(token)
        return bool(admin.value)
    finally:
        kernel32.CloseHandle(process)


def front_rect():
    """The place of the front window on the desktop, or None."""
    hwnd = _front()
    return _rect(hwnd) if hwnd and not user32.IsIconic(hwnd) else None


# ---- the windows of all apps ----
class _ProcessEntry(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("pid", wintypes.DWORD),
                ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
                ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
                ("file", wintypes.WCHAR * 260)]


kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_ProcessEntry)]


def our_programs():
    """This process and the programs that started it, such as the terminal. To close one of
    them would also close this app."""
    entry, parents = _ProcessEntry(size=ctypes.sizeof(_ProcessEntry)), {}
    snapshot = kernel32.CreateToolhelp32Snapshot(2, 0)
    more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
    while more:
        parents[entry.pid] = (entry.parent, entry.file.lower())
        more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    kernel32.CloseHandle(snapshot)
    pid, found = os.getpid(), set()
    while pid in parents and pid not in found and parents[pid][1] != "explorer.exe":
        found.add(pid)
        pid = parents[pid][0]
    return found


def open_windows():
    """The windows that Alt+Tab shows, the front one first: (handle, title, process, minimized,
    rectangle)."""
    found, own = [], os.getpid()

    def visit(hwnd, _):
        style = user32.GetWindowLongPtrW(hwnd, -20)
        tool, app = style & 0x80, style & 0x40000
        if (not user32.IsWindowVisible(hwnd) or tool or (user32.GetWindow(hwnd, 4) and not app)
                or _pid(hwnd) == own):
            return True
        hidden = wintypes.DWORD()       # a Store app in the background, or another desktop
        ctypes.windll.dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd), 14, ctypes.byref(hidden), 4)
        title, process = _title(hwnd), _process(_pid(hwnd))
        if title and not hidden.value and (process, title) != ("explorer.exe", "Program Manager"):
            found.append((hwnd, title, process, bool(user32.IsIconic(hwnd)), _rect(hwnd)))
        return True

    user32.EnumWindows(_EnumProc(visit), 0)
    return found


def show_window(hwnd, how):
    """how: "front", "minimize" or "maximize". Return False when Windows refused it."""
    if how == "minimize":
        user32.ShowWindow(hwnd, 6)
        return True
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, 9)      # restore
    if how == "maximize":
        user32.ShowWindow(hwnd, 3)
    for _ in range(10):
        _allow_front()
        user32.SetForegroundWindow(hwnd)
        time.sleep(0.05)
        if user32.GetForegroundWindow() == hwnd:
            return True
    return False


def close_window(hwnd):
    """Ask a window to close, as its cross does. The app can still ask the user to save."""
    if _pid(hwnd) in our_programs():
        raise ValueError("this app runs in that window, so it must stay open")
    user32.PostMessageW(hwnd, 0x10, 0, 0)


def is_open(hwnd):
    return bool(user32.IsWindow(hwnd) and user32.IsWindowVisible(hwnd))


_apps = {}


def start_menu():
    """{name: identifier} of the apps in the Start menu."""
    if not _apps:
        comtypes = start_com()
        shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
        items = shell.NameSpace("shell:AppsFolder").Items()
        for i in range(items.Count):
            item = items.Item(i)
            _apps[item.Name] = item.Path
    return _apps


def _allow_front():
    """Windows lets only the program with the last input event change the front window."""
    nothing = _Input(0, _MouseInput(0, 0, 0, 0, 0, 0))
    user32.SendInput(1, ctypes.byref(nothing), ctypes.sizeof(_Input))


def start_app(identifier):
    os.startfile(f"shell:AppsFolder\\{identifier}")


def open_settings(page):
    """A page of the Windows settings, such as ms-settings:about."""
    _allow_front()
    os.startfile(page)


def front_handle():
    return user32.GetForegroundWindow()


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
    """Reads controls and text through UI Automation. An app that hangs cannot block us,
    because each call runs on its own thread with a time limit."""

    def __init__(self, timeout=1.5):
        self.timeout = timeout
        self.problem = ""       # why the last list is empty or not complete
        self.slow = {}          # {window: when one call for the full window took too long}
        self._new_worker()

    def _new_worker(self):
        self.uia = None
        self.pool = ThreadPoolExecutor(1, thread_name_prefix="uia")

    def _call(self, work, *args, timeout=None):
        """Return the result, or None and set `problem`."""
        try:
            return self.pool.submit(work, *args).result(timeout or self.timeout)
        except FutureTimeout:
            self.pool.shutdown(wait=False, cancel_futures=True)
            self._new_worker()
            self.problem = "the app was too slow"
        except Exception as error:      # COM errors: the window changed while we read it
            self.problem = f"{type(error).__name__}: {error}"[:120]
        return None

    def __call__(self, where=None):
        """The controls of the front window. where: "taskbar" for the taskbar, or "text" to
        include the texts that are on the screen."""
        self.problem = ""
        front = _front()
        if where != "taskbar" and time.monotonic() - self.slow.get(front, -60) < 60:
            return self._in_parts(front, where)
        out = self._call(self._read, where)
        if out is None and self.problem == "the app was too slow":
            self.slow[front] = time.monotonic()
            return self._in_parts(front, where)
        if out is None:                 # try one more time, now that the change is complete
            time.sleep(0.05)
            out = self._call(self._read, where)
        return out or []

    def _in_parts(self, hwnd, where):
        """For a very large window: read level by level, and keep what we have at the end."""
        out, self.problem = [], ""
        self._call(self._walk, hwnd, where, out, time.monotonic() + self.timeout,
                   timeout=self.timeout + 0.5)
        self.problem = f"a large window, so the list is not complete {self.problem}".strip()
        return list(out)

    def _start(self):
        comtypes = start_com()
        module = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(
            module.CUIAutomation, interface=module.IUIAutomation)

        def request(*properties):
            cache = uia.CreateCacheRequest()
            for prop in properties:
                cache.AddProperty(prop)
            return cache

        condition = uia.CreateAndCondition(
            uia.CreatePropertyCondition(ENABLED, True),
            uia.CreatePropertyCondition(OFFSCREEN, False))
        self.text_pattern = module.IUIAutomationTextPattern
        self.scroll_pattern = module.IUIAutomationScrollItemPattern
        self.text_cache = request(NAME, CONTROL_TYPE, VALUE, PASSWORD, RECT)
        return uia, request(NAME, CONTROL_TYPE, RECT), condition

    @staticmethod
    def _describe(item, texts=False):
        number = item.CachedControlType
        kind = CONTROL_TYPES.get(number) or ("text" if texts and number == 50020 else None)
        name = " ".join((item.CachedName or "").split())
        box = item.CachedBoundingRectangle
        may_have_no_name = kind == "edit" or texts and kind == "document"
        if kind and (name or may_have_no_name) and box.right > box.left and box.bottom > box.top:
            return kind, name, (box.left, box.top, box.right, box.bottom)
        return None

    def _read(self, where=None):
        self.uia = self.uia or self._start()
        uia, cache, condition = self.uia
        out = []
        taskbar = user32.FindWindowW("Shell_TrayWnd", None) if where == "taskbar" else None
        for hwnd in [taskbar] if taskbar else _windows_to_read():
            found = uia.ElementFromHandle(hwnd).FindAllBuildCache(
                TREE_DESCENDANTS, condition, cache)
            out += filter(None, (self._describe(found.GetElement(i), where == "text")
                                 for i in range(found.Length)))
        return out

    def _walk(self, hwnd, where, out, end):
        self.uia = self.uia or self._start()
        uia, cache, condition = self.uia
        level = [uia.ElementFromHandle(hwnd)]
        while level and time.monotonic() < end:
            deeper = []
            for parent in level:
                if time.monotonic() > end:
                    return
                found = parent.FindAllBuildCache(TREE_CHILDREN, condition, cache)
                for i in range(found.Length):
                    item = found.GetElement(i)
                    deeper.append(item)
                    if control := self._describe(item, where == "text"):
                        out.append(control)
            level = deeper

    def reveal(self, name):
        """Scroll a control into view that is in the window but not on the screen."""
        return bool(self._call(self._reveal, name))

    def _reveal(self, name):
        self.uia = self.uia or self._start()
        uia, _, _ = self.uia
        item = uia.ElementFromHandle(_front()).FindFirst(
            TREE_DESCENDANTS, uia.CreatePropertyConditionEx(NAME, name, 1))     # 1: any case
        pattern = item and item.GetCurrentPattern(SCROLL_ITEM_PATTERN)
        if not pattern:
            return False
        pattern.QueryInterface(self.scroll_pattern).ScrollIntoView()
        return True

    def is_hidden(self, name):
        """Is a control or a text with this name in the window, but not on the screen?"""
        return bool(self._call(self._find_hidden, name))

    def _find_hidden(self, name):
        self.uia = self.uia or self._start()
        uia, _, _ = self.uia
        return bool(uia.ElementFromHandle(_front()).FindFirst(
            TREE_DESCENDANTS, uia.CreateAndCondition(
                uia.CreatePropertyCondition(OFFSCREEN, True),
                uia.CreatePropertyConditionEx(NAME, name, 3))))    # 3: any case, a part

    def field_text(self):
        """The text of the field that has the focus, or None when the app does not give it."""
        return self._call(self._field_text, timeout=0.6)

    def _field_text(self):
        self.uia = self.uia or self._start()
        item = self.uia[0].GetFocusedElement()
        if item.GetCurrentPropertyValue(PASSWORD):
            return None
        if item.GetCurrentPropertyValue(HAS_TEXT):
            pattern = item.GetCurrentPattern(TEXT_PATTERN).QueryInterface(self.text_pattern)
            return pattern.DocumentRange.GetText(100_000)
        return item.GetCurrentPropertyValue(VALUE) or None

    def text(self):
        """The text of the front window, also the part that is not on the screen."""
        self.problem = ""
        return self._call(self._text, timeout=6) or ""

    def _text(self):
        self.uia = self.uia or self._start()
        uia, _, _ = self.uia
        window = uia.ElementFromHandle(_front())
        documents = window.FindAllBuildCache(TREE_DESCENDANTS, uia.CreateAndCondition(
            uia.CreatePropertyCondition(HAS_TEXT, True),
            uia.CreatePropertyCondition(PASSWORD, False)), self.text_cache)
        places = []
        for i in range(documents.Length):
            item = documents.GetElement(i)
            box = item.CachedBoundingRectangle
            size = max(0, box.right - box.left) * max(0, box.bottom - box.top)
            # Documents, text fields, and large text areas such as a terminal.
            if item.CachedControlType in (50030, 50004) or size > 100_000:
                places.append((size, i))
        for _, i in sorted(places, reverse=True)[:5]:
            pattern = documents.GetElement(i).GetCurrentPattern(TEXT_PATTERN)
            text = pattern.QueryInterface(self.text_pattern).DocumentRange.GetText(400_000) or ""
            if len(text.strip()) > 20:
                return text
        # No text document, such as a table or a settings page: take the names and the values.
        items = window.FindAllBuildCache(TREE_DESCENDANTS, uia.CreatePropertyCondition(
            PASSWORD, False), self.text_cache)
        lines = []
        for i in range(items.Length):
            item = items.GetElement(i)
            name = " ".join((item.CachedName or "").split())
            value = " ".join(str(item.GetCachedPropertyValue(VALUE) or "").split())
            line = f"{name}: {value}" if name and value and value != name else name or value
            if line and (not lines or lines[-1] != line):
                lines.append(line)
        return "\n".join(lines)


# ---- the clipboard ----
def _open_clipboard():
    for _ in range(10):                 # another app can use it for a moment
        if user32.OpenClipboard(None):
            return
        time.sleep(0.02)
    raise OSError("the clipboard is in use")


def clipboard():
    """Everything on the clipboard, as {format: bytes}, so that it can be put back. Raises
    OSError when a part of it cannot be kept."""
    saved, total = {}, 0
    _open_clipboard()
    try:
        kind = 0
        while kind := user32.EnumClipboardFormats(kind):
            # These are not blocks of memory. Windows makes them again from the other formats.
            if kind in (2, 3, 9, 14, 0x80, 0x82, 0x83, 0x8E):
                continue
            handle = user32.GetClipboardData(kind)
            size = kernel32.GlobalSize(handle) if handle else 0
            place = kernel32.GlobalLock(handle) if size else None
            total += size
            if not place or total > 50_000_000:
                raise OSError("the clipboard has data that cannot be kept")
            saved[kind] = ctypes.string_at(place, size)
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()
    return saved


def set_clipboard(formats):
    _open_clipboard()
    try:
        user32.EmptyClipboard()
        for kind, data in formats.items():
            handle = kernel32.GlobalAlloc(2, max(1, len(data)))     # memory that can move
            ctypes.memmove(kernel32.GlobalLock(handle), data, len(data))
            kernel32.GlobalUnlock(handle)
            user32.SetClipboardData(kind, handle)
    finally:
        user32.CloseClipboard()


def text_for_clipboard(text):
    """The text, with the marks that keep it out of the clipboard history and the cloud."""
    text = "\r\n".join(text.replace("\r\n", "\n").split("\n"))
    marks = ("ExcludeClipboardContentFromMonitorProcessing", "CanIncludeInClipboardHistory",
             "CanUploadToCloudClipboard")
    return {13: (text + "\0").encode("utf-16-le"),
            **{user32.RegisterClipboardFormatW(mark): bytes(4) for mark in marks}}


def ask_yes_no(question):
    # Yes/No, warning icon, "No" is the default, always on top.
    flags = 0x4 | 0x30 | 0x100 | 0x40000 | 0x10000
    return user32.MessageBoxW(None, question, "Skydive clone: allow this?", flags) == 6


def caps_lock_on():
    return bool(user32.GetKeyState(0x14) & 1)
