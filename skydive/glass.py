"""The glass of the bar: a blurred, darker copy of the screen behind the window."""
import threading

import numpy as np
from PIL import Image, ImageFilter
from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QImage

from .desktop import windows

SHRINK = 6                              # a small copy is sufficient for a blur, and fast
GROW = 3                                # the glass is larger again than the small copy
BLUR = 2.2                              # in pixels of the small copy
DARK, RANGE = 20, 0.26                  # black becomes 20 and white 86: white text stays clear
COLOUR = 0.5                            # the part of the colour that stays


def frost(small):
    """Make the glass from a small picture of the screen."""
    pixels = np.asarray(small.filter(ImageFilter.GaussianBlur(BLUR)), np.float32)
    light = pixels @ np.float32([[0.21], [0.72], [0.07]])   # as the eye sees it
    pixels = np.clip(DARK + light * RANGE + (pixels - light) * COLOUR, 0, 255)
    glass = Image.fromarray(pixels.round().astype(np.uint8))
    # Bicubic, because the simple scaling of Qt shows the large pixels.
    glass = glass.resize((glass.width * GROW, glass.height * GROW), Image.BICUBIC)
    return QImage(glass.tobytes(), glass.width, glass.height, glass.width * 3,
                  QImage.Format.Format_RGB888).copy()


class Glass(QObject):
    """Copies the screen behind a window again and again, on its own thread. The window must be
    hidden from captures, or the copy would show the window itself."""

    changed = Signal(QImage)

    def __init__(self, handle, scale, show):
        super().__init__()
        self.changed.connect(show)                  # before the start, or the first can be lost
        self.handle, self.scale = handle, scale     # scale: real pixels for each Qt pixel
        self.moved = threading.Event()              # set it when the window moves or grows
        threading.Thread(target=self.run, daemon=True, name="glass").start()

    def run(self):
        before = None
        while self.handle:
            self.moved.clear()
            try:
                small = windows.copy_behind(self.handle, 1 / (SHRINK * self.scale))
            except OSError:                         # for example, the computer is locked
                self.moved.wait(1)
                continue
            now = np.asarray(small, np.int16)
            same = before is not None and before.shape == now.shape \
                and np.abs(now - before).max() <= 2
            if not same:
                before = now
                self.changed.emit(frost(small))
            self.moved.wait(0.2 if same else 0.04)  # look less often while nothing moves
