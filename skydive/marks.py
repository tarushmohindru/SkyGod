"""Marks on the screen: shapes and labels that Claude draws on top of the apps for the user."""
import math

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QWidget

from .style import CARD, ORANGE, TEXT, animations_on, font

LINE, EDGE = 3.5, 1.5                   # the width of a line, and of the dark edge around it
LABEL_WIDTH, GAP = 300, 10              # the widest label, and its distance from the shape
TAIL = 90                               # the length of an arrow when Claude gives no start
MARGIN = 14                             # space around the drawing for edges and arrow heads


def curve(points):
    """A smooth line through all the points (Catmull-Rom)."""
    path = QPainterPath(points[0])
    ends = [points[0], *points, points[-1]]
    for before, a, b, after in zip(ends, ends[1:], ends[2:], ends[3:]):
        path.cubicTo(a + (b - before) / 6, b - (after - a) / 6, b)
    return path


def nearest(box, point):
    """The point of the box that is nearest to a point."""
    return QPointF(min(max(point.x(), box.left()), box.right()),
                   min(max(point.y(), box.top()), box.bottom()))


class Mark:
    """One shape in the coordinates of the desktop. `area` is the monitor."""

    def __init__(self, mark, place, area):
        self.shape, self.text = mark["shape"], mark.get("text") or ""
        colour = QColor(mark.get("color") or ORANGE)
        self.colour = colour if colour.isValid() else QColor(ORANGE)
        self.path, self.label = QPainterPath(), None
        self.away = None                # arrow: the direction from the head to the tail
        if self.shape in ("line", "curve"):
            points = [place(p) for p in mark["points"]]
            if self.shape == "curve":
                self.path = curve(points)
            else:
                self.path.addPolygon(points)
            self.box = self.path.boundingRect()
            return
        x0, y0, x1, y1 = mark["box"]
        self.box = QRectF(place((x0, y0)), place((x1, y1)))
        if self.shape == "arrow":
            self.make_arrow(place(mark["start"]) if mark.get("start") else None, area)
            return
        if self.shape == "text":
            return
        if mark.get("around"):          # the box of a control: leave space around it
            space = 3 + (0.3 * min(self.box.width(), self.box.height())
                         if self.shape == "circle" else 2)
            self.box.adjust(-space, -space, space, space)
        self.box &= area.adjusted(LINE, LINE, -LINE, -LINE)
        if self.shape == "circle":
            self.path.addEllipse(self.box)
        else:
            corner = min(8, self.box.height() / 3, self.box.width() / 3)
            self.path.addRoundedRect(self.box, corner, corner)

    def make_arrow(self, start, area):
        middle = self.box.center()
        if start is None:               # come from the side with the most space
            x = 1 if middle.x() < area.center().x() else -1
            y = 1 if middle.y() < area.center().y() else -1
            wide = self.box.width() > 2 * self.box.height()
            side = QPointF(0, y) if wide else QPointF(0.8 * x, 0.6 * y)
            start = nearest(self.box, middle + side * 10_000) + side * TAIL
        tip = nearest(self.box, start)
        way = start - tip
        length = max(1.0, math.hypot(way.x(), way.y()))
        way /= length
        if self.box.width() > 0:        # do not touch the control
            tip += way * min(5, length / 4)
        self.away = way
        side, head = QPointF(-way.y(), way.x()), min(15, length / 2)
        self.path.moveTo(start)
        self.path.lineTo(tip)
        self.head = QPainterPath(tip + (way + side * 0.62) * head)
        self.head.lineTo(tip)
        self.head.lineTo(tip + (way - side * 0.62) * head)
        self.box = QRectF(start, start) # the label goes to the tail


class Marks(QWidget):
    """A window for all the marks. It is only as large as the drawing, and clicks go through it.
    Screenshots show it, so Claude and a shared screen see the marks too."""

    def __init__(self, monitor, marks, avoid=()):
        flags = Qt.WindowType
        super().__init__(None, flags.FramelessWindowHint | flags.Tool | flags.WindowStaysOnTopHint
                         | flags.WindowTransparentForInput | flags.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle("Skydive marks")
        corner = monitor["left"], monitor["top"]
        screen = next((s for s in QApplication.screens()
                       if s.geometry().topLeft().toTuple() == corner), QApplication.primaryScreen())
        area, scale = QRectF(screen.geometry()), screen.devicePixelRatio()

        def place(point):               # Qt counts from the corner of the monitor, with a scale
            return area.topLeft() + QPointF(point[0] - corner[0], point[1] - corner[1]) / scale

        self.text_font = font(14, QFont.Weight.Medium)
        self.marks = [Mark(m, place, area) for m in marks]
        self.put_labels(area, [QRectF(r) for r in avoid])
        drawing = QRectF()
        for mark in self.marks:
            drawing |= mark.path.boundingRect().adjusted(-1, -1, 1, 1)
            drawing |= mark.label or QRectF()
        self.setGeometry((drawing.adjusted(-MARGIN, -MARGIN, MARGIN, MARGIN) & area)
                         .toAlignedRect())
        self.part = 1.0                 # how much of the drawing is visible
        self.motion = QVariantAnimation(self, duration=350, startValue=0.0, endValue=1.0)
        self.motion.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.motion.valueChanged.connect(self.set_part)
        if animations_on():
            self.part = 0.0
            self.motion.start()

    def set_part(self, part):
        self.part = part
        self.update()

    def put_labels(self, area, taken):
        """Put each label next to its shape, where it covers the least."""
        metrics = QFontMetrics(self.text_font)
        shapes = [m.path.boundingRect() for m in self.marks]
        for mark in self.marks:
            if not mark.text:
                continue
            size = metrics.boundingRect(0, 0, LABEL_WIDTH, 2000, Qt.TextFlag.TextWordWrap,
                                        mark.text)
            w, h, box = size.width() + 22, size.height() + 12, mark.box
            middle = box.center()
            places = [(box.right() + GAP, middle.y() - h / 2, (1, 0)),
                      (middle.x() - w / 2, box.bottom() + GAP, (0, 1)),
                      (middle.x() - w / 2, box.top() - GAP - h, (0, -1)),
                      (box.left() - GAP - w, middle.y() - h / 2, (-1, 0))]
            # In a full place, such as a row of buttons, a label can be farther away.
            far = [(x, y + side[1] * row * (h + 8), side) for row in (1, 2, 3)
                   for x, y, side in places[1:3]]
            if mark.away:               # an arrow: first the side that is opposite its head
                places.sort(key=lambda p: -(p[2][0] * mark.away.x() + p[2][1] * mark.away.y()))
            elif mark.shape == "text" and box.isEmpty():
                places, far = [(box.x(), box.y(), None)], []
            others = taken + [s for m, s in zip(self.marks, shapes) if m is not mark]
            best = None
            for x, y, _ in places + far:
                label = QRectF(min(max(x, area.left() + 6), area.right() - w - 6),
                               min(max(y, area.top() + 6), area.bottom() - h - 6), w, h)
                covered = sum((label & o).width() * (label & o).height() for o in [*others, box])
                if best is None or covered < best[0]:
                    best = covered, label
            mark.label = best[1]
            taken.append(mark.label)

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(-self.x(), -self.y())
        for mark in self.marks:
            self.paint_shape(painter, mark)
        painter.setOpacity(self.part)
        painter.setFont(self.text_font)
        for mark in self.marks:
            if mark.label:
                self.paint_link(painter, mark)
        for mark in self.marks:
            if mark.label:
                painter.setPen(QPen(mark.colour, 1.5))
                painter.setBrush(QColor(CARD))
                painter.drawRoundedRect(mark.label, 9, 9)
                painter.setPen(QColor(TEXT))
                painter.drawText(mark.label.adjusted(11, 6, -11, -6),
                                 Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignCenter, mark.text)

    @staticmethod
    def paint_link(painter, mark):
        """A thin line from a shape to its label, when the label is not directly next to it."""
        start = nearest(mark.box, mark.label.center())
        end = nearest(mark.label, start)
        if math.hypot(end.x() - start.x(), end.y() - start.y()) > 2 * GAP:
            painter.setPen(QPen(mark.colour, 1.5))
            painter.drawLine(start, end)

    def paint_shape(self, painter, mark):
        if mark.path.isEmpty():
            return
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if mark.shape == "highlight":
            fill = QColor(mark.colour)
            fill.setAlphaF(0.32 * self.part)
            painter.fillPath(mark.path, fill)
            return
        path = QPainterPath(mark.path)
        if mark.shape == "arrow" and self.part == 1:
            path.addPath(mark.head)
        for colour, width in ((QColor(0, 0, 0, 70), LINE + 2 * EDGE), (mark.colour, LINE)):
            pen = QPen(colour, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap,
                       Qt.PenJoinStyle.RoundJoin)
            if self.part < 1:           # draw the line from its start to its end
                length = path.length() / width
                pen.setDashPattern([max(0.01, length * self.part), length + 1])
            painter.setPen(pen)
            painter.drawPath(path)
