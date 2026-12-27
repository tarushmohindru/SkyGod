"""The bar at the top of the screen: type a task, see what Claude does, stop it, approve it."""
import asyncio
import math
import os
import sys
import threading
import time
from contextlib import contextmanager

from PySide6.QtCore import (QEasingCurve, QObject, QPointF, QRectF, QSizeF, Qt, QTimer,
                            QVariantAnimation, Signal)
from PySide6.QtGui import (QBrush, QColor, QFont, QFontMetrics, QLinearGradient, QPainter,
                           QPainterPath, QPen, QRadialGradient, QTransform)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from .app import App
from .desktop import windows
from .glass import GROW, SHRINK, Glass
from .marks import Marks
from .selector import SelectorPanel
from .style import CARD, ORANGE, SOFT, TEXT, YELLOW, animations_on, font, label

WIDE, NARROW, HEIGHT = 400, 168, 40     # the capsule fits its text between these widths
FLASH = 0.9                              # seconds of light after a model change
SHADOW = 22                             # free space around the capsule
MESSAGE_COLOURS = {"info": SOFT, "done": "#e6e7eb", "stop": "#ffc4be", "ask": "#e6e7eb"}
HINT = "Ask Claude"

STYLE = f"""
QLineEdit {{ background: transparent; border: none; padding: 0; color: {TEXT};
             selection-background-color: #8f4b36; placeholder-text-color: {SOFT}; }}
QLineEdit[busy="true"] {{ placeholder-text-color: {TEXT}; }}
QLabel {{ background: transparent; }}
QLabel#key {{ color: {SOFT}; background: rgba(255, 255, 255, 18); border-radius: 5px;
              padding: 2px 6px; }}
QPushButton {{ border: 1px solid transparent; border-radius: 14px; padding: 0 14px;
               min-height: 26px; color: {TEXT}; background: rgba(255, 255, 255, 24); }}
QPushButton:hover {{ background: rgba(255, 255, 255, 40); }}
QPushButton#allow {{ background: {TEXT}; color: {CARD}; }}
QPushButton#allow:hover {{ background: #ffffff; }}
QPushButton:focus {{ border-color: {ORANGE}; }}
QToolTip {{ color: {TEXT}; background: {CARD}; border: 1px solid #34363c; padding: 3px 6px; }}
"""


class RoundButton(QAbstractButton):
    """A round button with a drawn icon: mic, wave, send, stop, clear or close."""

    LABELS = {"mic": "Talk", "wave": "Finish talking", "send": "Send", "stop": "Stop Claude",
              "clear": "Clear the marks", "close": "Close the app"}

    def __init__(self, icon, clicked, size=28):
        super().__init__()
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(clicked)
        self.set_icon(icon)

    def set_icon(self, icon):
        self.icon = icon
        self.setAccessibleName(self.LABELS[icon])
        self.setToolTip(self.LABELS[icon])
        self.update()

    def enterEvent(self, event):
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c, over = self.width() / 2, self.underMouse() and self.isEnabled()
        if self.icon == "send":
            back = QColor("#ffffff" if over else TEXT)
        else:
            back = QColor(255, 255, 255, (24 if self.icon == "stop" else 0) + (22 if over else 0))
        painter.setPen(QPen(QColor(ORANGE), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(back)
        painter.drawEllipse(QRectF(1, 1, 2 * c - 2, 2 * c - 2))
        ink = QColor({"send": CARD, "close": TEXT if over else SOFT,
                      "clear": TEXT if over else SOFT}.get(self.icon, TEXT))
        if not self.isEnabled():
            ink.setAlpha(70)
        painter.setPen(QPen(ink, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.icon == "stop":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ink)
            painter.drawRoundedRect(QRectF(c - 4, c - 4, 8, 8), 2, 2)
        elif self.icon == "send":
            painter.drawPolyline([QPointF(c - 4, c - 1), QPointF(c, c - 5), QPointF(c + 4, c - 1)])
            painter.drawLine(QPointF(c, c - 5), QPointF(c, c + 5))
        elif self.icon == "close":
            painter.drawLine(QPointF(c - 3.5, c - 3.5), QPointF(c + 3.5, c + 3.5))
            painter.drawLine(QPointF(c + 3.5, c - 3.5), QPointF(c - 3.5, c + 3.5))
        elif self.icon == "clear":          # an eraser
            painter.drawLine(QPointF(c - 1, c + 5.5), QPointF(c + 6, c + 5.5))
            painter.translate(c, c)
            painter.rotate(-45)
            painter.drawRoundedRect(QRectF(-6, -3.5, 11, 6.5), 1.5, 1.5)
            painter.drawLine(QPointF(-1.5, -3.5), QPointF(-1.5, 3))
        elif self.icon == "wave":
            painter.setPen(QPen(QColor(ORANGE), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i, x in enumerate((-6, -2, 2, 6)):
                h = 3.8 + 2.4 * math.sin(time.monotonic() * 7 + i * 1.7)
                painter.drawLine(QPointF(c + x, c - h), QPointF(c + x, c + h))
        else:
            painter.drawRoundedRect(QRectF(c - 2.5, c - 7, 5, 9), 2.5, 2.5)
            cup = QPainterPath(QPointF(c - 5, c - 0.5))
            cup.arcTo(QRectF(c - 5, c - 5.5, 10, 10), 180, 180)
            painter.drawPath(cup)
            painter.drawLine(QPointF(c, c + 4.5), QPointF(c, c + 7))


class Meter(QWidget):
    """A thin bar that shows a percentage."""

    def __init__(self, percent):
        super().__init__()
        self.percent = min(max(percent, 0), 100)
        self.setFixedHeight(4)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 28))
        painter.drawRoundedRect(QRectF(self.rect()), 2, 2)
        if self.percent:
            painter.setBrush(QColor("#ef4b45" if self.percent >= 90 else ORANGE))
            painter.drawRoundedRect(QRectF(0, 0, max(4, self.width() * self.percent / 100), 4), 2, 2)


class UsagePanel(QWidget):
    """The plan limits as meters, and one line for this app. See usage.summary()."""

    def __init__(self, data):
        super().__init__()
        self.setFixedWidth(WIDE)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 2, 18, 14)
        layout.setSpacing(12)
        for name, percent, when in data["limits"]:
            line = QHBoxLayout()
            line.setSpacing(8)
            line.addWidget(label(name, 13, TEXT))
            line.addWidget(label(when, 12, SOFT))
            line.addStretch()
            line.addWidget(label(f"{percent}% used", 13, TEXT))
            row = QVBoxLayout()
            row.setSpacing(6)
            row.addLayout(line)
            row.addWidget(Meter(percent))
            layout.addLayout(row)
        notes = QVBoxLayout()
        notes.setSpacing(4)
        for note in data["notes"]:
            text = label(note, 12, SOFT)
            text.setWordWrap(True)
            text.setFixedWidth(WIDE - 36)
            text.setFixedHeight(text.heightForWidth(WIDE - 36))
            notes.addWidget(text)
        layout.addLayout(notes)
        self.setFixedHeight(layout.sizeHint().height())


class Signals(QObject):
    """Carries calls from the agent's threads to the window's thread."""
    state = Signal(str, str)
    message = Signal(str, str, float)
    voice = Signal(str)
    question = Signal(str)
    usage = Signal(object)
    selector = Signal(str, str)
    marks = Signal(object, object)
    answered = Signal()
    typing = Signal()
    finished = Signal()


class Bar(QWidget):
    def __init__(self, one_task=False, type_key="F8", talk_key="F9"):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Skydive clone")
        self.setStyleSheet(STYLE)
        self.talk_key = talk_key
        self.app = None                     # set when the agent is ready
        self.kind, self.voice_state = "idle", "loading"
        self.previous = None                # the window that had the focus before ours
        self.answer, self.answer_ready = False, threading.Event()
        self.handle = None
        self.glass = self.backdrop = None   # copies the screen behind the bar; its last picture

        self.setFont(font(14))
        self.field = QLineEdit(font=font(14))
        self.field.setAccessibleName("Task or correction for Claude")
        self.field.returnPressed.connect(self.send)
        self.field.textChanged.connect(self.refresh)
        self.key = QLabel(type_key, objectName="key", font=font(11, QFont.Weight.Medium))
        self.main = RoundButton("mic", self.main_clicked)
        self.close_button = RoundButton("close", self.quit, 24)
        self.clear_button = RoundButton("clear", self.clear_marks, 24)
        self.marks = self.marked = None     # what Claude drew, and the window it belongs to
        self.panel = QLabel(font=font(13), wordWrap=True)
        self.panel.setTextFormat(Qt.TextFormat.PlainText)
        self.panel.setFixedWidth(WIDE - 36)
        self.allow = QPushButton("Allow", objectName="allow", clicked=lambda: self.reply(True))
        self.deny = QPushButton("Do not allow", clicked=lambda: self.reply(False))
        self.allow.setFont(font(13, QFont.Weight.DemiBold))
        self.deny.setFont(font(13))

        # The window keeps its size. The capsule changes its size inside it, which is smooth.
        self.card = QWidget(self)
        self.content = QWidget(self.card)
        row = QHBoxLayout()
        row.setContentsMargins(16, 0, 6, 0)      # the field adds 2 of its own
        row.setSpacing(6)
        for widget in (self.field, self.key, self.clear_button, self.close_button, self.main):
            row.addWidget(widget)
        row.setAlignment(self.key, Qt.AlignmentFlag.AlignVCenter)
        self.buttons = QWidget()
        choices = QHBoxLayout(self.buttons)
        choices.setContentsMargins(18, 0, 18, 14)
        choices.setSpacing(8)
        choices.addWidget(self.allow)
        choices.addWidget(self.deny)
        choices.addStretch()
        self.panel_row = QWidget()
        panel_layout = QHBoxLayout(self.panel_row)
        panel_layout.setContentsMargins(18, 0, 18, 14)
        panel_layout.addWidget(self.panel)
        layout = QVBoxLayout(self.content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        first = QWidget()
        first.setLayout(row)
        first.setFixedHeight(HEIGHT)
        layout.addWidget(first)
        self.extra = None                   # the usage or the model selector, when open
        layout.addWidget(self.panel_row)
        layout.addWidget(self.buttons)
        layout.addStretch()
        self.panel_row.hide()
        self.buttons.hide()
        self.close_button.hide()
        self.clear_button.hide()

        self.size_now = self.size_wanted = QSizeF(NARROW, HEIGHT)
        self.motion = QVariantAnimation(self, duration=220)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.valueChanged.connect(self.set_size)
        self.motion.finished.connect(self.trim)
        self.light = QTimer(self, interval=33, timeout=self.animate)
        self.setFixedSize(WIDE + 2 * SHADOW, HEIGHT + 2 * SHADOW)

        self.hide_panel = QTimer(self, singleShot=True, timeout=self.clear_panel)
        self.signals = Signals()
        self.signals.state.connect(self.set_state)
        self.signals.message.connect(self.set_message)
        self.signals.voice.connect(self.set_voice)
        self.signals.question.connect(self.set_question)
        self.signals.usage.connect(self.set_usage)
        self.signals.selector.connect(self.set_selector)
        self.signals.marks.connect(self.set_marks)
        self.signals.answered.connect(self.end_question)
        self.signals.typing.connect(self.start_typing)
        self.status, self.text, self.widest = "", "", 0
        self.flash = self.opened = 0        # when a model change was shown, when a panel opened
        self.refresh()
        if one_task:                        # do not take the focus from the user's app
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        if windows:
            QTimer(self, interval=200, timeout=self.remember_window).start()

    # ---- called by the agent, on any thread ----
    def state(self, kind, text=""):
        self.signals.state.emit(kind, text)

    def message(self, text, kind="info", seconds=None):
        self.signals.message.emit(text, kind, seconds or 0)

    def voice(self, state):
        self.signals.voice.emit(state)

    def usage(self, data):
        self.signals.usage.emit(data)

    def selector(self, model, effort):
        """Open the model selector. When it is open, move it to this choice."""
        self.signals.selector.emit(model, effort)

    def annotate(self, monitor, marks):
        """Draw these marks in place of the marks before."""
        self.signals.marks.emit(monitor, marks)

    def ask(self, question, stopped):
        """Wait for the user's answer. Claude's own clicks cannot answer: its hands wait here."""
        self.answer = False
        self.answer_ready.clear()
        self.signals.question.emit(question)
        while not self.answer_ready.wait(0.05):
            if stopped():
                break
        self.signals.answered.emit()
        return self.answer and not stopped()

    @contextmanager
    def clear_way(self):
        """Let Claude's click go through the bar to the app behind it."""
        if not (windows and self.handle):
            yield
            return
        windows.set_click_through(self.handle, True)
        try:
            yield
            time.sleep(0.03)                # Windows delivers the click after we return
        finally:
            windows.set_click_through(self.handle, False)

    # ---- show ----
    def set_state(self, kind, text):
        started = kind == "work" and self.kind == "idle"
        self.kind, self.status = kind, text
        (self.light.start if self.is_moving() else self.light.stop)()
        if started:
            self.widest = 0
            self.clear_panel()
        if started and not self.field.text():
            self.give_back_focus()          # Claude's keys must go to the app, not to the bar
        self.refresh()

    def is_moving(self):
        return self.kind == "listen" or (self.kind == "work" and animations_on())

    def set_voice(self, state):
        self.voice_state = state
        self.refresh()

    def set_message(self, text, kind, seconds):
        if self.buttons.isVisible():
            return                          # a question stays until the user answers it
        self.show_panel(text, kind)
        if seconds:
            self.hide_panel.start(int(seconds * 1000))

    def show_panel(self, text, kind):
        self.hide_panel.stop()
        self.panel.setStyleSheet(f"color: {MESSAGE_COLOURS[kind]}")
        self.panel.setText(text if len(text) < 700 else text[:699] + "…")
        self.panel_row.show()
        self.refresh()

    def set_usage(self, data):
        self.open_extra(UsagePanel(data), "Usage")

    def set_selector(self, model, effort):
        panel = self.extra
        if isinstance(panel, SelectorPanel):
            # Let the user see the old choice first, or they would miss the change.
            wait = max(0, 420 - int((time.monotonic() - self.opened) * 1000))
            QTimer.singleShot(wait, panel, lambda: panel.show_choice(model, effort))
            self.hide_panel.start(8000)
            return
        panel = SelectorPanel(model, effort, WIDE)
        panel.picked.connect(lambda m, e: self.app and self.app.pick(m, e))
        panel.changed.connect(self.model_changed)
        self.open_extra(panel, "Model")

    def set_marks(self, monitor, marks):
        if not marks and not self.marks:
            return
        if self.marks:
            self.marks.close()
            self.marks.deleteLater()
            self.marks = None
        if marks:
            if windows:
                self.remember_window()
            self.marked = self.previous
            # The bar soon opens for Claude's reply, so keep the labels out of that space.
            bar = QRectF(self.x() + SHADOW, self.y() + SHADOW, WIDE, 2.5 * HEIGHT)
            self.marks = Marks(monitor, marks, avoid=[bar])
            self.marks.show()
            self.raise_()                   # a question must stay on top of the marks
        self.refresh()

    def clear_marks(self):
        self.set_marks(None, [])

    def model_changed(self, text):
        if self.kind == "idle":
            self.status = text
        self.flash = time.monotonic()
        self.light.start()
        self.refresh()
        self.hide_panel.start(8000)

    def open_extra(self, panel, title):
        if self.buttons.isVisible():
            return
        self.remove_extra()
        self.panel_row.hide()
        self.extra, self.opened = panel, time.monotonic()
        self.content.layout().insertWidget(1, panel)
        panel.show()
        if self.kind == "idle":
            self.status = title
        self.refresh()
        self.hide_panel.start(20_000)

    def remove_extra(self):
        if self.extra:
            self.extra.hide()
            self.extra.deleteLater()
            self.extra = None

    @property
    def is_open(self):
        return bool(self.extra) or not self.panel_row.isHidden()

    def clear_panel(self):
        if self.buttons.isVisible():
            return
        if self.is_open and self.underMouse() and self.kind == "idle":
            self.hide_panel.start(3000)     # the user can still be reading it
            return
        self.panel_row.hide()
        if self.extra and not self.field.text():
            self.give_back_focus()          # a click on the panel gave the focus to the bar
        self.remove_extra()
        if self.kind == "idle":
            self.status = ""
        self.refresh()

    def set_question(self, question):
        self.remove_extra()
        self.show_panel(question, "ask")
        self.buttons.show()
        self.fit()

    def end_question(self):
        self.buttons.hide()
        self.clear_panel()

    def refresh(self):
        """Set the button and the grey text from the state."""
        if self.kind == "listen":
            icon = "wave"
        elif self.field.text().strip():
            icon = "send"
        else:
            icon = "mic" if self.kind == "idle" else "stop"
        if icon != self.main.icon:
            self.main.set_icon(icon)
        self.main.setEnabled(icon != "mic" or self.voice_state == "ready")
        if icon == "mic":
            self.main.setToolTip({"ready": f"Talk (or hold {self.talk_key})", "loading": "Voice is loading",
                                  "off": "Voice is off"}[self.voice_state])
        focus, idle = self.isActiveWindow(), self.kind == "idle"
        near = focus or self.underMouse()
        self.close_button.setVisible(near)
        self.clear_button.setVisible(bool(self.marks))
        self.key.setVisible(idle and not near and not self.is_open)
        text = self.status or (f"{HINT} to do something" if focus else HINT)
        if self.kind == "work" and focus:
            text = "Paused. Type a correction, or press Esc"
        if self.field.property("busy") == idle or self.field.property("busy") is None:
            self.field.setProperty("busy", not idle)
            self.field.style().polish(self.field)
        self.text = text
        self.fit()

    def fit(self):
        """Give the capsule the size of its content."""
        metrics = QFontMetrics(self.field.font())
        shown = [w for w in (self.key, self.clear_button, self.close_button, self.main)
                 if not w.isHidden()]
        others = 18 + 6 + 6 * len(shown) + sum(
            w.sizeHint().width() if w is self.key else w.width() for w in shown)
        width = others + metrics.horizontalAdvance(self.text) + 14
        if self.isActiveWindow() or self.field.text() or self.is_open:
            width = WIDE
        elif self.kind != "idle":
            width = self.widest = max(width, self.widest)   # do not go in and out at each step
        width = min(max(width, NARROW), WIDE)
        height = HEIGHT + (self.extra.height() if self.extra else 0)
        if not self.panel_row.isHidden():
            height += self.panel.heightForWidth(self.panel.width()) + 14
        if not self.buttons.isHidden():
            height += self.buttons.sizeHint().height()
        self.field.setPlaceholderText(metrics.elidedText(
            self.text, Qt.TextElideMode.ElideRight, int(width - others - 6)))
        wanted = QSizeF(width, height)
        if wanted == self.size_wanted and self.isVisible():
            return
        self.size_wanted = wanted
        self.motion.stop()
        self.setFixedHeight(int(max(height, self.size_now.height())) + 2 * SHADOW)
        self.set_size(self.size_now)        # the content gets its full height before the motion
        if self.isVisible() and animations_on():
            self.motion.setStartValue(self.size_now)
            self.motion.setEndValue(wanted)
            self.motion.start()
        else:
            self.set_size(wanted)
            self.trim()

    def set_size(self, size):
        self.size_now = size
        width, height = round(size.width()), round(size.height())
        self.card.setGeometry((self.width() - width) // 2, SHADOW, width, height)
        self.content.setGeometry(0, 0, width, max(height, int(self.size_wanted.height())))
        self.update()

    def trim(self):
        self.setFixedHeight(int(self.size_wanted.height()) + 2 * SHADOW)

    def place(self):
        area = QApplication.primaryScreen().availableGeometry()
        self.refresh()
        self.move(area.x() + (area.width() - self.width()) // 2, area.y() + 12 - SHADOW)

    def animate(self):
        if self.flash and time.monotonic() - self.flash > FLASH:
            self.flash = 0
            if not self.is_moving():
                self.light.stop()
        self.update()
        if self.main.icon == "wave":
            self.main.update()

    def enterEvent(self, event):
        super().enterEvent(event)
        self.refresh()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        if windows and self.handle is None:
            self.handle = int(self.winId())
            if windows.hide_from_capture(self.handle) and windows.transparency_on():
                self.glass = Glass(self.handle, self.devicePixelRatioF(), self.set_backdrop)

    def set_backdrop(self, picture):
        self.backdrop = picture
        self.update()

    def moveEvent(self, event):
        super().moveEvent(event)
        self.renew_glass()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.renew_glass()

    def renew_glass(self):
        if self.glass:
            self.glass.scale = self.devicePixelRatioF()
            self.glass.moved.set()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing
                               | QPainter.RenderHint.SmoothPixmapTransform)
        card, radius = QRectF(self.card.geometry()), HEIGHT / 2
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(SHADOW - 4):         # many faint layers make a soft shadow
            painter.setBrush(QColor(0, 0, 0, 1 + i // 3))
            grow = SHADOW - 6 - i
            painter.drawRoundedRect(card.adjusted(-grow, 4 - grow, grow, 4 + grow),
                                    radius + grow, radius + grow)
        painter.setBrush(self.glass_brush())
        painter.drawRoundedRect(card, radius, radius)
        shine = QLinearGradient(card.topLeft(), card.topLeft() + QPointF(0, HEIGHT / 2))
        shine.setColorAt(0, QColor(255, 255, 255, 36))
        shine.setColorAt(1, QColor(255, 255, 255, 0))
        painter.setBrush(shine)
        painter.drawRoundedRect(card, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # Light on two opposite corners, as on the edge of real glass.
        for size, part in ((6, 0.12), (3, 0.12), (1, 1)):
            rim = QLinearGradient(card.topLeft(), card.bottomRight())
            for place, strength in ((0, 170), (0.35, 60), (0.65, 45), (1, 130)):
                rim.setColorAt(place, QColor(255, 255, 255, int(strength * part)))
            edge = QPainterPath()
            half = size / 2
            edge.addRoundedRect(card.adjusted(half, half, -half, -half), radius - half,
                                radius - half)
            painter.setPen(QPen(rim, size))
            painter.drawPath(edge)
        if self.flash:
            left = max(0.0, 1 - (time.monotonic() - self.flash) / FLASH)
            for size, strength in ((9, 40), (5, 70), (1.8, 255)):
                colour = QColor(ORANGE)
                colour.setAlpha(int(strength * left))
                painter.setPen(QPen(colour, size))
                painter.drawPath(edge)
        elif self.kind == "work" and self.light.isActive():
            self.paint_light(painter, edge)
        elif self.kind != "idle":
            colour = QColor(YELLOW if self.kind == "ask" else ORANGE)
            if self.kind == "listen":
                colour.setAlpha(int(150 + 80 * math.sin(time.monotonic() * 4)))
            painter.setPen(QPen(colour, 1.3))
            painter.drawPath(edge)

    def glass_brush(self):
        if self.backdrop is None:
            return QColor(CARD)
        brush = QBrush(self.backdrop)
        size = SHRINK / GROW                 # one pixel of the glass, in pixels of the window
        brush.setTransform(QTransform.fromScale(size, size))
        return brush

    @staticmethod
    def paint_light(painter, edge):
        """A light that goes around the edge while Claude works."""
        spot = edge.pointAtPercent(time.monotonic() / 2.4 % 1)
        for size, strength in ((9, 28), (5, 50), (1.8, 255)):
            glow = QRadialGradient(spot, 110)
            for place, part in ((0, 1), (0.35, 0.55), (1, 0)):
                colour = QColor(ORANGE)
                colour.setAlpha(int(strength * part))
                glow.setColorAt(place, colour)
            painter.setPen(QPen(glow, size))
            painter.drawPath(edge)

    # ---- the user ----
    def send(self):
        text = self.field.text().strip()
        if text and self.app:
            self.field.clear()
            self.give_back_focus()
            self.app.submit(text)

    def main_clicked(self):
        if not self.app:
            return
        icon = self.main.icon
        if icon == "send":
            self.send()
        elif icon == "stop":
            self.app.stop_now()
            self.give_back_focus()
        else:
            self.app.talk(icon == "mic")
            if icon == "wave" and not self.field.text():
                self.give_back_focus()

    def reply(self, allowed):
        self.answer = allowed
        self.give_back_focus()
        self.answer_ready.set()

    def quit(self):
        self.hide()
        self.answer_ready.set()
        if self.app:
            self.app.stop_now()
            self.app.submit(None)
        else:
            QApplication.quit()

    def closeEvent(self, event):
        event.ignore()
        self.quit()

    def start_typing(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.field.setFocus()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.field.clear()
            self.give_back_focus()
            self.hide_panel.start(0)        # Esc also closes a reply or the usage
            self.clear_marks()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()

    def changeEvent(self, event):
        """While the bar has the focus, Claude waits: its keys would go into the bar."""
        if event.type() == event.Type.ActivationChange:
            if self.app:
                (self.app.desktop.hold if self.isActiveWindow()
                 else self.app.desktop.release)("type")
            self.refresh()
        super().changeEvent(event)

    def remember_window(self):
        self.previous = windows.other_front_window() or self.previous
        if self.marks:                      # marks make no sense on top of a different window
            self.marks.setVisible(self.previous == self.marked)

    def give_back_focus(self):
        if windows and self.isActiveWindow():
            windows.focus(self.previous)
        self.field.clearFocus()
        if self.app:
            self.app.desktop.release("type")


def run_with_window(args):
    """Qt has the main thread. The agent runs on its own thread."""
    qt = QApplication([])
    qt.setQuitOnLastWindowClosed(False)
    bar = Bar(one_task=bool(args.task), type_key=args.type_key.upper(),
              talk_key=args.talk_key.upper())
    bar.signals.finished.connect(lambda: qt.exit(0))  # quit() would first ask the bar to close

    async def agent():
        bar.app = App(args, bar)
        await bar.app.run()

    def work():
        try:
            asyncio.run(agent())
        except Exception as error:          # show it, because the terminal can be hidden
            print(f"Error: {error}")
            bar.app = None                  # the close button then closes the app directly
            bar.message(f"The app stopped: {error}", "stop")
        else:
            bar.signals.finished.emit()

    def hotkey():
        def pressed():
            windows.focus(bar.handle)
            bar.signals.typing.emit()
        from pynput import keyboard
        if not windows.on_hotkey(getattr(keyboard.Key, args.type_key).value.vk, pressed):
            print(f"Another app already uses {args.type_key.upper()}.")

    bar.place()
    bar.show()
    if not args.task:
        bar.start_typing()
    threading.Thread(target=work, daemon=True, name="agent").start()
    if windows:
        threading.Thread(target=hotkey, daemon=True, name="hotkey").start()
    qt.exec()
    sys.stdout.flush()
    os._exit(0)  # a speech or listener thread must not keep the app open
