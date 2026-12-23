"""A small label at the top of the screen that shows what Claude does.
It stays above other windows, lets clicks through and is not in Claude's pictures."""
import ctypes
import queue
import sys
import threading

COLOURS = {"work": "#1f2937", "done": "#166534", "stop": "#991b1b", "listen": "#1d4ed8"}


class Status:
    def __init__(self):
        self.updates = queue.Queue()
        threading.Thread(target=self._run, daemon=True, name="status").start()

    def show(self, text, kind="work", seconds=None):
        """Show the text. With `seconds`, hide it after that time."""
        self.updates.put((" ".join(text.split()), kind, seconds))

    def _run(self):
        # Tk must be used from one thread only, so all of it is in here.
        try:
            import tkinter
            root = tkinter.Tk()
        except Exception as error:
            print(f"The status label is off: {error}")
            return
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        label = tkinter.Label(root, fg="white", font=("Segoe UI", 12), padx=16, pady=8,
                              wraplength=root.winfo_screenwidth() // 2)
        label.pack()
        root.update_idletasks()
        if sys.platform == "win32":
            self._windows_style(root)
        hide = None

        def poll():
            nonlocal hide
            update = None
            while not self.updates.empty():
                update = self.updates.get()
            if update:
                text, kind, seconds = update
                if hide:
                    root.after_cancel(hide)
                    hide = None
                short = text if len(text) <= 160 else text[:159] + "…"
                label.config(text=short, bg=COLOURS[kind])
                root.update_idletasks()
                x = (root.winfo_screenwidth() - root.winfo_reqwidth()) // 2
                root.geometry(f"+{x}+8")
                root.deiconify()
                root.attributes("-topmost", True)
                if seconds:
                    hide = root.after(int(seconds * 1000), root.withdraw)
            root.after(50, poll)

        poll()
        root.mainloop()

    @staticmethod
    def _windows_style(root):
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
        root.attributes("-alpha", 0.92)
        hwnd = user32.GetAncestor(root.winfo_id(), 2)  # the top-level window
        # Click-through, no taskbar button, layered, and never the active window.
        style = user32.GetWindowLongPtrW(hwnd, -20) | 0x20 | 0x80 | 0x80000 | 0x8000000
        user32.SetWindowLongPtrW(hwnd, -20, style)
        user32.SetWindowDisplayAffinity(hwnd, 0x11)  # leave it out of screen captures
