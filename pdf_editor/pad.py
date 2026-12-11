"""A drawing pad for one signature. Strokes are black ink on transparency."""

from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QWidget


class SignaturePad(QWidget):
    ink_changed = Signal()
    stroke_started = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setMinimumSize(280, 120)
        self.setMouseTracking(True)
        self._strokes: list[list[QPointF]] = []
        self._current: list[QPointF] | None = None

    def clear_ink(self) -> None:
        self._strokes = []
        self._current = None
        self.update()
        self.ink_changed.emit()

    def has_ink(self) -> bool:
        return any(len(stroke) > 1 for stroke in self._strokes)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        self.stroke_started.emit()
        self._current = [event.position()]
        self._strokes.append(self._current)
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._current is None:
            return
        self._current.append(event.position())
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._current is None:
            return
        self._current.append(event.position())
        self._current = None
        self.update()
        self.ink_changed.emit()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#f4f1ea"))
        self._checker(painter)
        self._draw_strokes(painter, self.rect())
        painter.end()

    def to_png(self) -> bytes | None:
        bounds = self._ink_bounds()
        if bounds is None:
            return None
        image = QImage(bounds.size(), QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.translate(-bounds.topLeft())
        self._draw_strokes(painter, bounds)
        painter.end()
        buffer = QBuffer()
        buffer.open(QIODevice.WriteOnly)
        image.save(buffer, "PNG")
        return bytes(buffer.data())

    def _ink_bounds(self) -> QRect | None:
        points = [point for stroke in self._strokes if len(stroke) > 1 for point in stroke]
        if not points:
            return None
        xs = [point.x() for point in points]
        ys = [point.y() for point in points]
        pad = 6
        left = max(0, int(min(xs)) - pad)
        top = max(0, int(min(ys)) - pad)
        right = min(self.width(), int(max(xs)) + pad)
        bottom = min(self.height(), int(max(ys)) + pad)
        if right <= left or bottom <= top:
            return None
        return QRect(left, top, right - left, bottom - top)

    def _checker(self, painter: QPainter) -> None:
        size = 8
        light = QColor("#ffffff")
        dark = QColor("#e4e0d8")
        for y in range(0, self.height(), size):
            for x in range(0, self.width(), size):
                color = light if ((x // size) + (y // size)) % 2 == 0 else dark
                painter.fillRect(x, y, size, size, color)

    def _draw_strokes(self, painter: QPainter, clip: QRect) -> None:
        painter.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(Qt.black, 2.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        painter.setPen(pen)
        painter.setClipRect(clip)
        for stroke in self._strokes:
            if len(stroke) < 2:
                continue
            for start, end in zip(stroke, stroke[1:]):
                painter.drawLine(start, end)
