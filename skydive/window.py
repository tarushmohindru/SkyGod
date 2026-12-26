"""The bar at the top of the screen: type a task, see what Claude does, stop it, approve it."""
import asyncio
import math
import os
import sys
import threading
import time
from contextlib import contextmanager

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen,
                           QRadialGradient)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout, QWidget)

from .app import App
from .desktop import windows

WIDTH = 480
CARD, LINE, TEXT, SOFT = "#22211f", "#4a4844", "#f5f3ee", "#a8a49b"
STATE_COLOURS = {"idle": "#8f8b82", "work": "#e08a5f", "listen": "#5aa9e6",
                 "pause": "#c9a94d", "ask": "#f0b429"}
MESSAGE_COLOURS = {"info": SOFT, "done": TEXT, "stop": "#f19a8e", "ask": TEXT}
HINT = "Ask Claude to do something"

STYLE = f"""
QLineEdit {{ background: transparent; border: none; color: {TEXT};
             selection-background-color: #a85f3c; placeholder-text-color: {SOFT}; }}
QLineEdit[busy="true"] {{ placeholder-text-color: {TEXT}; }}
QLabel {{ background: transparent; }}
QPushButton {{ border: 1px solid {LINE}; border-radius: 15px; padding: 0 16px; min-height: 28px;
               color: {TEXT}; background: transparent; }}
QPushButton:hover {{ background: #33312e; }}
QPushButton:focus {{ border-color: {TEXT}; }}
QPushButton#allow {{ background: {TEXT}; color: {CARD}; border-color: {TEXT}; }}
QPushButton#allow:hover {{ background: #ffffff; }}
QPushButton#allow:focus {{ border-color: {STATE_COLOURS["ask"]}; }}
"""


class Orb(QWidget):
    """A small light that shows the state. It moves only while something happens."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)
        self.kind = "idle"
        self.timer = QTimer(self, interval=40, timeout=self.update)

    def set_kind(self, kind):
        self.kind = kind
        if kind in ("work", "listen", "ask"):
            self.timer.start()
        else:
            self.timer.stop()
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        colour, centre = QColor(STATE_COLOURS[self.kind]), QPointF(13, 13)
        if self.timer.isActive():
            speed = 5 if self.kind == "listen" else 3
            pulse = (math.sin(time.monotonic() * speed) + 1) / 2
            glow = QColor(colour)
            glow.setAlpha(int(40 + 50 * pulse))
            painter.setBrush(glow)
            painter.drawEllipse(centre, 9 + 3.5 * pulse, 9 + 3.5 * pulse)
        light = QRadialGradient(QPointF(10.5, 10), 11)
        light.setColorAt(0, colour.lighter(150))
        light.setColorAt(1, colour)
        painter.setBrush(light)
        painter.drawEllipse(centre, 7.5, 7.5)


class RoundButton(QAbstractButton):
    """A round button with a drawn icon: mic, wave, send, stop or close."""

    LABELS = {"mic": "Talk", "wave": "Finish talking", "send": "Send", "stop": "Stop Claude",
              "close": "Close the app"}

    def __init__(self, icon, clicked, size=32):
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
        c, solid = self.width() / 2, self.icon in ("send", "stop")
        painter.setPen(QPen(QColor(TEXT), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
        if solid:
            painter.setBrush(QColor("#ffffff" if self.underMouse() else TEXT))
        else:
            painter.setBrush(QColor("#3a3835") if self.underMouse() else Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(1, 1, 2 * c - 2, 2 * c - 2))
        ink = QColor(CARD if solid else SOFT if self.icon == "close" else TEXT)
        if not self.isEnabled():
            ink.setAlpha(80)
        painter.setPen(QPen(ink, 1.9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                            Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.icon == "stop":
            painter.setBrush(ink)
            painter.drawRoundedRect(QRectF(c - 4, c - 4, 8, 8), 1, 1)
        elif self.icon == "send":
            painter.drawPolyline([QPointF(c - 5, c - 1), QPointF(c, c - 6), QPointF(c + 5, c - 1)])
            painter.drawLine(QPointF(c, c - 6), QPointF(c, c + 6))
        elif self.icon == "close":
            painter.drawLine(QPointF(c - 4, c - 4), QPointF(c + 4, c + 4))
            painter.drawLine(QPointF(c + 4, c - 4), QPointF(c - 4, c + 4))
        elif self.icon == "wave":
            for x, h in ((-6, 3), (-2, 7), (2, 5), (6, 2)):
                painter.drawLine(QPointF(c + x, c - h), QPointF(c + x, c + h))
        else:
            painter.drawRoundedRect(QRectF(c - 3, c - 8, 6, 10), 3, 3)
            cup = QPainterPath(QPointF(c - 6, c - 1))
            cup.arcTo(QRectF(c - 6, c - 7, 12, 12), 180, 180)
            painter.drawPath(cup)
            painter.drawLine(QPointF(c, c + 5), QPointF(c, c + 8))


class Signals(QObject):
    """Carries calls from the agent's threads to the window's thread."""
    state = Signal(str, str)
    message = Signal(str, str, float)
    voice = Signal(str)
    question = Signal(str)
    answered = Signal()
    typing = Signal()
    finished = Signal()


class Bar(QWidget):
    def __init__(self, one_task=False):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setWindowTitle("Skydive clone")
        self.setStyleSheet(STYLE)
        self.app = None                     # set when the agent is ready
        self.kind, self.voice_state = "idle", "loading"
        self.previous = None                # the window that had the focus before ours
        self.answer, self.answer_ready = False, threading.Event()
        self.handle = None

        font = QFont()
        font.setFamilies(["Segoe UI Variable Text", "Segoe UI", "Inter"])
        font.setPixelSize(15)
        self.setFont(font)
        self.orb = Orb()
        self.field = QLineEdit(font=font)
        self.field.setAccessibleName("Task or correction for Claude")
        self.field.returnPressed.connect(self.send)
        self.field.textChanged.connect(self.refresh)
        self.main = RoundButton("mic", self.main_clicked)
        self.close_button = RoundButton("close", self.quit, 26)
        self.panel = QLabel(font=font, wordWrap=True)
        self.panel.setTextFormat(Qt.TextFormat.PlainText)
        self.panel.setContentsMargins(36, 0, 12, 8)
        self.allow = QPushButton("Allow", objectName="allow", clicked=lambda: self.reply(True))
        self.deny = QPushButton("Do not allow", clicked=lambda: self.reply(False))
        for button in (self.allow, self.deny):
            button.setFont(font)
        self.buttons = QWidget()

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        for widget in (self.orb, self.field, self.main, self.close_button):
            row.addWidget(widget)
        choices = QHBoxLayout(self.buttons)
        choices.setContentsMargins(36, 0, 12, 8)
        choices.addWidget(self.allow)
        choices.addWidget(self.deny)
        choices.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 9, 10, 9)
        layout.setSpacing(8)
        layout.addLayout(row)
        layout.addWidget(self.panel)
        layout.addWidget(self.buttons)
        self.panel.hide()
        self.buttons.hide()
        self.setFixedWidth(WIDTH)

        self.hide_panel = QTimer(self, singleShot=True, timeout=self.clear_panel)
        self.signals = Signals()
        self.signals.state.connect(self.set_state)
        self.signals.message.connect(self.set_message)
        self.signals.voice.connect(self.set_voice)
        self.signals.question.connect(self.set_question)
        self.signals.answered.connect(self.end_question)
        self.signals.typing.connect(self.start_typing)
        self.status = ""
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
        self.orb.set_kind(kind)
        if started:
            self.clear_panel()
        if started and not self.field.text():
            self.give_back_focus()          # Claude's keys must go to the app, not to the bar
        self.refresh()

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
        self.panel.show()
        self.fit()

    def clear_panel(self):
        if self.buttons.isVisible():
            return
        if self.panel.isVisible() and self.underMouse() and self.kind == "idle":
            self.hide_panel.start(3000)     # the user can still be reading it
            return
        self.panel.hide()
        if self.kind == "idle":
            self.status = ""
            self.refresh()
        self.fit()

    def set_question(self, question):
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
            self.main.setToolTip({"ready": "Talk", "loading": "Voice is loading",
                                  "off": "Voice is off"}[self.voice_state])
        text = self.status or HINT
        if self.kind == "work" and self.isActiveWindow():
            text = "Paused. Type a correction, or press Esc"
        busy = self.kind != "idle"
        if self.field.property("busy") != busy:
            self.field.setProperty("busy", busy)
            self.field.style().polish(self.field)
        metrics = QFontMetrics(self.field.font())
        self.field.setPlaceholderText(
            metrics.elidedText(text, Qt.TextElideMode.ElideRight, self.field.width() - 12))

    def fit(self):
        self.layout().activate()
        self.setFixedHeight(self.layout().heightForWidth(WIDTH)
                            if self.layout().hasHeightForWidth() else self.sizeHint().height())

    def place(self):
        area = QApplication.primaryScreen().availableGeometry()
        self.fit()
        self.move(area.x() + (area.width() - WIDTH) // 2, area.y() + 10)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        if windows and self.handle is None:
            self.handle = int(self.winId())
            windows.hide_from_capture(self.handle)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(LINE), 1))
        painter.setBrush(QColor(CARD))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 25, 25)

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
    bar = Bar(one_task=bool(args.task))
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
        keys = f"{args.type_key.upper()} opens this bar from any app."
        if not args.no_voice:
            keys += f" Hold {args.talk_key.upper()} to talk."
        bar.message(keys, "info", 10)
    threading.Thread(target=work, daemon=True, name="agent").start()
    if windows:
        threading.Thread(target=hotkey, daemon=True, name="hotkey").start()
    qt.exec()
    sys.stdout.flush()
    os._exit(0)  # a speech or listener thread must not keep the app open
