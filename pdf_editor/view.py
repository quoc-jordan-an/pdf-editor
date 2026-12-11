"""Scrollable stack of PDF pages. The window paints placements on top."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPainter, QPixmap
from PySide6.QtWidgets import QGraphicsItem, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView

from pdf_editor.pdfio import render_page

PAGE_GAP = 16
PAGE_MARGIN = 8


def pixmap_image(pix) -> QImage:
    format_ = QImage.Format_RGBA8888 if pix.alpha else QImage.Format_RGB888
    image = QImage(pix.samples, pix.width, pix.height, pix.stride, format_)
    return image.copy()


class OverlayItem(QGraphicsItem):
    def __init__(self, view: "PageView") -> None:
        super().__init__()
        self.view = view
        self._rect = QRectF()
        self.setZValue(10)

    def boundingRect(self) -> QRectF:
        return self._rect

    def set_area(self, rect: QRectF) -> None:
        self.prepareGeometryChange()
        self._rect = QRectF(rect)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        if self.view.draw_overlay is not None:
            self.view.draw_overlay(painter)


class PageView(QGraphicsView):
    pressed = Signal(object)
    moved = Signal(object)
    released = Signal(object)
    key_pressed = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self.setBackgroundBrush(Qt.GlobalColor.darkGray)
        self.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setTransformationAnchor(QGraphicsView.AnchorViewCenter)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.source: bytes | None = None
        self.page_sizes: list[tuple[float, float]] = []
        self.tops: list[float] = []
        self.scale = 1.0
        self.draw_overlay = None
        self._cache: dict[tuple[int, int], QPixmap] = {}
        self._overlay = OverlayItem(self)
        self.scene().addItem(self._overlay)
        self._panning = False
        self._pan_origin = QPointF()
        self._pan_scroll = (0, 0)

    def clear_document(self) -> None:
        self.source = None
        self.page_sizes = []
        self.tops = []
        self._cache.clear()
        self._rebuild()

    def set_document(self, source: bytes, page_sizes: list[tuple[float, float]]) -> None:
        self.source = source
        self.page_sizes = page_sizes
        self._cache.clear()
        self.fit_width(scroll_top=True)
        QTimer.singleShot(0, lambda: self.fit_width(scroll_top=True))

    def fit_width(self, scroll_top: bool = False) -> None:
        if not self.page_sizes:
            self._rebuild()
            return
        available = max(self.viewport().width() - 24, 40)
        self.scale = available / self.page_sizes[0][0]
        self._rebuild()
        if scroll_top:
            self.verticalScrollBar().setValue(0)
            self.horizontalScrollBar().setValue(0)

    def zoom_by(self, factor: float) -> None:
        if not self.page_sizes:
            return
        center = self.mapToScene(self.viewport().rect().center())
        self.scale = min(6.0, max(0.25, self.scale * factor))
        self._rebuild()
        self.centerOn(center)

    def refresh_overlay(self) -> None:
        self._overlay.update()

    def scene_to_pdf(self, pos: QPointF) -> tuple[int, float, float] | None:
        for index, top in enumerate(self.tops):
            width = self.page_sizes[index][0] * self.scale
            height = self.page_sizes[index][1] * self.scale
            local_x = pos.x() - PAGE_MARGIN
            if top <= pos.y() <= top + height and 0 <= local_x <= width:
                return index, local_x / self.scale, (pos.y() - top) / self.scale
        return None

    def pdf_to_scene(self, page: int, x: float, y: float) -> QPointF:
        return QPointF(PAGE_MARGIN + x * self.scale, self.tops[page] + y * self.scale)

    def wheelEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.1 if event.angleDelta().y() > 0 else 1 / 1.1)
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event) -> None:
        self.setFocus()
        if event.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_origin = event.position()
            self._pan_scroll = (
                self.horizontalScrollBar().value(),
                self.verticalScrollBar().value(),
            )
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self.pressed.emit(self.mapToScene(event.position().toPoint()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._panning:
            delta = event.position() - self._pan_origin
            self.horizontalScrollBar().setValue(self._pan_scroll[0] - int(delta.x()))
            self.verticalScrollBar().setValue(self._pan_scroll[1] - int(delta.y()))
            event.accept()
            return
        if event.buttons() & Qt.LeftButton:
            self.moved.emit(self.mapToScene(event.position().toPoint()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MiddleButton and self._panning:
            self._panning = False
            event.accept()
            return
        if event.button() == Qt.LeftButton:
            self.released.emit(self.mapToScene(event.position().toPoint()))
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event) -> None:
        self.key_pressed.emit(event)
        if not event.isAccepted():
            super().keyPressEvent(event)

    def _rebuild(self) -> None:
        center_before = None
        if self.page_sizes and self.scene().items():
            center_before = self.mapToScene(self.viewport().rect().center())
        scene = self.scene()
        for item in list(scene.items()):
            if item is not self._overlay:
                scene.removeItem(item)
        self.tops = []
        top = float(PAGE_MARGIN)
        max_width = 0.0
        if self.source is not None:
            for index, (width, height) in enumerate(self.page_sizes):
                self.tops.append(top)
                pixmap = self._page_pixmap(index)
                item = QGraphicsPixmapItem(pixmap)
                item.setPos(PAGE_MARGIN, top)
                scene.addItem(item)
                top += height * self.scale + PAGE_GAP
                max_width = max(max_width, width * self.scale)
        area = QRectF(0, 0, max(max_width + 16, 32), max(top, 32))
        scene.setSceneRect(area)
        self._overlay.set_area(area)
        self._overlay.setPos(0, 0)
        self._overlay.update()
        if center_before is not None and self.page_sizes:
            self.centerOn(center_before)

    def _page_pixmap(self, index: int) -> QPixmap:
        key = (index, round(self.scale * 100))
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        assert self.source is not None
        image = pixmap_image(render_page(self.source, index, self.scale))
        pixmap = QPixmap.fromImage(image)
        self._cache[key] = pixmap
        return pixmap
