"""The model selector: a row for Claude or Codex, a row for its models, and a bar for the effort.
The thumb of a row moves to the choice."""
import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QVBoxLayout, QWidget

from .models import EFFORTS, FIRST, MODELS, engine, last
from .style import CARD, ORANGE, SOFT, TEXT, animations_on, font, label


def mix(a, b, part):
    a, b = QColor(a), QColor(b)
    return QColor(*(round(x + (y - x) * part) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3])))


class Choice(QWidget):
    """A row of options. `place` is the position of the thumb, and moves smoothly."""

    picked = Signal(int)
    arrived = Signal()

    def __init__(self, title, names, index, height, time):
        super().__init__()
        self.names, self.index, self.place = names, index, float(index)
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.title = title
        self.setAccessibleName(f"{title}: {names[index]}")
        self.motion = QVariantAnimation(self, duration=time)
        self.motion.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.motion.valueChanged.connect(self.set_place)
        self.motion.finished.connect(self.arrived)

    def set_place(self, place):
        self.place = place
        self.update()

    def move_to(self, index):
        if index == self.index:
            return
        self.index = index
        self.setAccessibleName(f"{self.title}: {self.names[index]}")
        self.motion.stop()
        if animations_on():
            self.motion.setStartValue(self.place)
            self.motion.setEndValue(float(index))
            self.motion.start()
        else:
            self.set_place(float(index))
            self.arrived.emit()

    def pick(self, index):
        index = min(max(index, 0), len(self.names) - 1)
        if index != self.index:
            self.move_to(index)
            self.picked.emit(index)

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1}.get(event.key())
        if step:
            self.pick(self.index + step)
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):       # accepted: the bar must not start to move
        self.pick(self.index_at(event.position().x()))


class Row(Choice):
    def __init__(self, title, names, index, height=34, time=520):
        super().__init__(title, names, index, height, time)
        self.setFont(font(13))

    def show_names(self, names, index):
        """Other options, for example the models of the other engine."""
        self.motion.stop()
        self.names, self.index = names, index
        self.setAccessibleName(f"{self.title}: {names[index]}")
        self.set_place(float(index))

    def index_at(self, x):
        return int(x * len(self.names) / self.width())

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        step, height = (self.width() - 6) / len(self.names), self.height()
        painter.setPen(QPen(QColor(ORANGE), 1.2) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 18))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), height / 2, height / 2)
        # During the motion, the thumb becomes longer and orange.
        moving = 0.0
        if self.motion.state() == QVariantAnimation.State.Running:
            moving = math.sin(math.pi * self.motion.currentTime() / self.motion.duration())
        extra = step * 0.22 * moving
        left = max(3, 3 + self.place * step - extra / 2)
        thumb = QRectF(left, 3, min(step + extra, self.width() - 3 - left), height - 6)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(mix(TEXT, ORANGE, moving))
        painter.drawRoundedRect(thumb, thumb.height() / 2, thumb.height() / 2)
        # Dark letters on the thumb and light letters next to it, also in the middle of a word.
        on_thumb = QPainterPath()
        on_thumb.addRoundedRect(thumb, thumb.height() / 2, thumb.height() / 2)
        everything = QPainterPath()
        everything.addRect(QRectF(self.rect()))
        for area, colour in ((everything - on_thumb, SOFT), (on_thumb, CARD)):
            painter.setClipPath(area)
            painter.setPen(QColor(colour))
            for i, text in enumerate(self.names):
                painter.drawText(QRectF(3 + i * step, 0, step, height),
                                 Qt.AlignmentFlag.AlignCenter, text)


class EffortBar(Choice):
    """A bar with a stop for each effort level. Click it, or drag the knob."""

    THICK, KNOB = 14, 11                    # the height of the bar, and the radius of the knob

    def __init__(self, index):
        super().__init__("Effort", list(EFFORTS.values()), index, 2 * self.KNOB + 2, 280)

    def index_at(self, x):
        return round((x - self.KNOB - 1) * (len(self.names) - 1) / (self.width() - 2 * self.KNOB - 2))

    def mouseMoveEvent(self, event):
        self.pick(self.index_at(event.position().x()))

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        first, thick = self.KNOB + 1, self.THICK
        middle, step = self.height() / 2, (self.width() - 2 * first) / (len(self.names) - 1)
        knob = first + self.place * step
        painter.setBrush(QColor(255, 255, 255, 28))
        painter.drawRoundedRect(QRectF(0, middle - thick / 2, self.width(), thick), thick / 2,
                                thick / 2)
        painter.setBrush(QColor(ORANGE))
        painter.drawRoundedRect(QRectF(0, middle - thick / 2, knob, thick), thick / 2, thick / 2)
        for i in range(len(self.names)):
            if i > self.place:
                painter.setBrush(QColor(255, 255, 255, 90))
                painter.drawEllipse(QPointF(first + i * step, middle), 2, 2)
        painter.setPen(QPen(QColor(ORANGE), 1.5) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(TEXT))
        painter.drawEllipse(QPointF(knob, middle), self.KNOB, self.KNOB)


class SelectorPanel(QWidget):
    """picked(model, effort) is for the user's own choice; one of the two is empty."""

    picked = Signal(str, str)
    changed = Signal(str)                   # the text to show after a change

    def __init__(self, model, effort, width):
        super().__init__()
        self.setFixedWidth(width)
        self.sides, self.levels = list(FIRST), list(EFFORTS)
        self.engines = Row("Engine", self.sides, self.sides.index(engine(model)), 30, 320)
        self.ids = self.ids_of(model)
        self.models = Row("Model", self.names(), self.ids.index(model) if model in MODELS else 0)
        self.efforts = EffortBar(self.levels.index(effort))
        self.about = label("", 12, SOFT)
        self.level = label("", 13, TEXT)
        self.engines.picked.connect(self.pick_engine)
        self.models.picked.connect(lambda i: self.picked.emit(self.ids[i], ""))
        self.efforts.picked.connect(lambda i: self.picked.emit("", self.levels[i]))
        for row in (self.engines, self.models):
            row.arrived.connect(
                lambda: self.changed.emit(f"Now with {self.models.names[self.models.index]}"))
        for row in (self.models, self.efforts):
            row.motion.valueChanged.connect(self.write)
            row.arrived.connect(self.write)
        line = QHBoxLayout()
        line.addWidget(label("Effort", 13, TEXT))
        line.addStretch()
        line.addWidget(self.level)
        ends = QHBoxLayout()
        ends.addWidget(label("Faster", 11, SOFT))
        ends.addStretch()
        ends.addWidget(label("Thinks more", 11, SOFT))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 2, 18, 14)
        layout.setSpacing(0)
        for item, space in ((self.engines, 8), (self.models, 8), (self.about, 16), (line, 6),
                            (self.efforts, 5), (ends, 0)):
            (layout.addLayout if isinstance(item, QHBoxLayout) else layout.addWidget)(item)
            layout.addSpacing(space)
        self.write()
        self.setFixedHeight(layout.sizeHint().height())

    @staticmethod
    def ids_of(model):
        return [m for m in MODELS if engine(m) == engine(model)]

    def names(self):
        return [MODELS[m][0] for m in self.ids]

    def pick_engine(self, index):
        model = last(self.sides[index])
        self.show_choice(model, self.levels[self.efforts.index])
        self.picked.emit(model, "")

    def write(self, _=None):
        """Show the words of the option that is nearest to the thumb."""
        self.about.setText(MODELS[self.ids[round(self.models.place)]][1])
        self.level.setText(self.efforts.names[round(self.efforts.place)])

    def show_choice(self, model, effort):
        if model in MODELS and model not in self.ids:
            self.ids = self.ids_of(model)
            self.models.show_names(self.names(), self.ids.index(model))
            self.engines.move_to(self.sides.index(engine(model)))
            self.write()
        elif model in MODELS:
            self.models.move_to(self.ids.index(model))
        self.efforts.move_to(self.levels.index(effort))
