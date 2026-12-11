"""The placement window: one source, four tools, and a copy on save."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdf_editor.geometry import (
    DEFAULT_FONT_SIZE,
    MIN_RECT,
    MIN_SIGNATURE_WIDTH,
    SIGNATURE_WIDTH,
    caret_index_in_line,
    contains,
    helv,
    line_bbox,
    line_height,
    paragraph_text_bottom,
    signature_rect,
    text_width,
    wrap_paragraph,
)
from pdf_editor.model import (
    LinePlacement,
    ParagraphPlacement,
    Placement,
    Session,
    SignaturePlacement,
    new_id,
)
from pdf_editor.pad import SignaturePad
from pdf_editor.pdfio import (
    PasswordProtected,
    UnreadablePdf,
    image_has_transparency,
    open_source,
    png_aspect,
    render_text_block,
    write_copy,
)
from pdf_editor.store import load_signature, save_signature
from pdf_editor.view import PageView, pixmap_image


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.resize(1100, 800)
        self.session = Session()
        self.source_path: Path | None = None
        self.source_bytes: bytes | None = None
        self.page_sizes: list[tuple[float, float]] = []
        self.tool = "select"
        self.selected_id: str | None = None
        self.editing_id: str | None = None
        self.caret = 0
        self.armed = "pad"
        self.saved_png = load_signature()
        if self.saved_png and not image_has_transparency(self.saved_png):
            self.saved_png = None
        self._drag: dict | None = None
        self._rubber: tuple[float, float, float, float] | None = None
        self._rubber_page: int | None = None
        self._text_cache: dict[tuple, QImage] = {}
        self._size_guard = False

        self.view = PageView()
        self.view.draw_overlay = self._paint_overlay
        self.view.pressed.connect(self._pressed)
        self.view.moved.connect(self._moved)
        self.view.released.connect(self._released)
        self.view.key_pressed.connect(self._key)

        self._tools = QButtonGroup(self)
        self._tools.setExclusive(True)
        self.setCentralWidget(self._build_body())
        self._build_toolbar()
        self._shortcuts()
        self._refresh_saved_preview()
        self._refresh_arm()
        self.signature_panel.setVisible(False)
        self._refresh_chrome()

    def open_path(self, path: Path) -> bool:
        if not self._confirm_discard():
            return False
        if not path.is_file():
            QMessageBox.warning(self, "Missing file", f"{path} is not a file.")
            return False
        try:
            data, sizes = open_source(path)
        except PasswordProtected:
            QMessageBox.warning(
                self,
                "Locked PDF",
                f"{path.name} asks for a password. It was left untouched.",
            )
            return False
        except (UnreadablePdf, OSError) as exc:
            QMessageBox.warning(self, "Cannot open", str(exc))
            return False
        self._close_edit()
        self.source_path = path
        self.source_bytes = data
        self.page_sizes = sizes
        self.session.reset()
        self.selected_id = None
        self.editing_id = None
        self._text_cache.clear()
        self.view.set_document(data, sizes)
        self._refresh_chrome()
        return True

    def _build_body(self) -> QWidget:
        body = QWidget()
        layout = QHBoxLayout(body)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.view, 1)
        self.signature_panel = QWidget()
        self.signature_panel.setFixedWidth(300)
        side = QVBoxLayout(self.signature_panel)
        side.addWidget(QLabel("Signature"))
        self.saved_button = QPushButton("Use saved")
        self.saved_button.clicked.connect(lambda: self._arm("saved"))
        self.saved_preview = QLabel()
        self.saved_preview.setFixedHeight(72)
        self.saved_preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        side.addWidget(self.saved_button)
        side.addWidget(self.saved_preview)
        side.addWidget(QLabel("Draw"))
        self.pad = SignaturePad()
        self.pad.stroke_started.connect(lambda: self._arm("pad"))
        side.addWidget(self.pad, 1)
        clear = QPushButton("Clear pad")
        clear.clicked.connect(self.pad.clear_ink)
        side.addWidget(clear)
        side.addStretch(0)
        layout.addWidget(self.signature_panel)
        return body

    def _build_toolbar(self) -> None:
        bar = self.addToolBar("Tools")
        bar.setMovable(False)
        open_btn = QPushButton("Open")
        open_btn.clicked.connect(self._open_dialog)
        save_btn = QPushButton("Save")
        save_btn.clicked.connect(self.save_copy)
        bar.addWidget(open_btn)
        bar.addWidget(save_btn)
        bar.addSeparator()
        for name, label in (
            ("select", "Select"),
            ("line", "Line"),
            ("paragraph", "Paragraph"),
            ("signature", "Signature"),
        ):
            button = QToolButton()
            button.setText(label)
            button.setCheckable(True)
            button.setChecked(name == "select")
            button.clicked.connect(lambda checked, tool=name: self._set_tool(tool))
            self._tools.addButton(button)
            bar.addWidget(button)
        bar.addSeparator()
        self.size_box = QSpinBox()
        self.size_box.setRange(6, 96)
        self.size_box.setValue(int(DEFAULT_FONT_SIZE))
        self.size_box.setSuffix(" pt")
        self.size_box.valueChanged.connect(self._size_changed)
        self.size_box.editingFinished.connect(self.session.commit)
        bar.addWidget(QLabel("Size"))
        bar.addWidget(self.size_box)
        bar.addSeparator()
        undo = QPushButton("Undo")
        redo = QPushButton("Redo")
        undo.clicked.connect(self.do_undo)
        redo.clicked.connect(self.do_redo)
        self.undo_button = undo
        self.redo_button = redo
        bar.addWidget(undo)
        bar.addWidget(redo)
        bar.addSeparator()
        fit = QPushButton("Fit width")
        fit.clicked.connect(lambda: self.view.fit_width(scroll_top=False))
        zoom_in = QPushButton("+")
        zoom_out = QPushButton("−")
        zoom_in.clicked.connect(lambda: self.view.zoom_by(1.1))
        zoom_out.clicked.connect(lambda: self.view.zoom_by(1 / 1.1))
        bar.addWidget(zoom_out)
        bar.addWidget(zoom_in)
        bar.addWidget(fit)
        bar.addSeparator()
        imported = QPushButton("Import signature")
        imported.clicked.connect(self._import_signature)
        bar.addWidget(imported)

    def _shortcuts(self) -> None:
        QShortcut(QKeySequence.StandardKey.Undo, self, self.do_undo)
        QShortcut(QKeySequence.StandardKey.Redo, self, self.do_redo)
        QShortcut(QKeySequence.StandardKey.Save, self, self.save_copy)
        QShortcut(QKeySequence.StandardKey.Open, self, self._open_dialog)

    def _set_tool(self, tool: str) -> None:
        self._finish_edit()
        self.tool = tool
        self.signature_panel.setVisible(tool == "signature")
        if tool == "signature":
            self._arm("saved" if self.saved_png else "pad")
        self._refresh_chrome()

    def _arm(self, which: str) -> None:
        if which == "saved" and not self.saved_png:
            which = "pad"
        self.armed = which
        self._refresh_arm()

    def _refresh_arm(self) -> None:
        saved_on = self.armed == "saved"
        self.saved_button.setEnabled(self.saved_png is not None)
        self.saved_button.setStyleSheet(
            "font-weight: bold; border: 2px solid #1d4ed8;" if saved_on else ""
        )
        self.pad.setStyleSheet(
            "border: 2px solid #1d4ed8;" if self.armed == "pad" else "border: 2px solid transparent;"
        )

    def _refresh_saved_preview(self) -> None:
        if not self.saved_png:
            self.saved_preview.setText("No saved signature")
            self.saved_preview.setPixmap(QPixmap())
            return
        image = QImage.fromData(self.saved_png)
        self.saved_preview.setPixmap(
            QPixmap.fromImage(image).scaled(
                260,
                64,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def _open_dialog(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open PDF", "", "PDF (*.pdf)")
        if path:
            self.open_path(Path(path))

    def save_copy(self) -> bool:
        if self.source_bytes is None or self.source_path is None:
            return False
        self._finish_edit()
        suggested = str(self.source_path.with_name(f"{self.source_path.stem}-copy.pdf"))
        dest, _ = QFileDialog.getSaveFileName(self, "Save copy", suggested, "PDF (*.pdf)")
        if not dest:
            return False
        dest_path = Path(dest)
        if dest_path.suffix.lower() != ".pdf":
            dest_path = dest_path.with_suffix(".pdf")
        try:
            write_copy(self.source_bytes, dest_path, self.session.placements)
        except Exception as exc:
            QMessageBox.warning(self, "Save failed", str(exc))
            return False
        self.session.mark_saved()
        self._refresh_chrome()
        return True

    def _import_signature(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Saved signature", "", "PNG (*.png)")
        if not path:
            return
        data = Path(path).read_bytes()
        if not image_has_transparency(data):
            QMessageBox.warning(
                self,
                "Need transparency",
                "The saved signature has to be a PNG with transparency around the ink. "
                "A solid background would cover the page.",
            )
            return
        save_signature(data)
        self.saved_png = data
        self._refresh_saved_preview()
        if self.tool == "signature":
            self._arm("saved")
        self._refresh_arm()

    def do_undo(self) -> None:
        self._finish_edit()
        self.session.undo()
        self._drop_missing_selection()
        self._refresh_chrome()

    def do_redo(self) -> None:
        self._finish_edit()
        self.session.redo()
        self._drop_missing_selection()
        self._refresh_chrome()

    def closeEvent(self, event) -> None:
        if self._confirm_discard():
            event.accept()
        else:
            event.ignore()

    def _confirm_discard(self) -> bool:
        self._finish_edit()
        if not self.session.dirty():
            return True
        box = QMessageBox(self)
        box.setWindowTitle("Save copy?")
        box.setText("Placements are not in the last copy.")
        save = box.addButton("Save", QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton("Discard", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton("Cancel", QMessageBox.ButtonRole.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return self.save_copy()
        return clicked is discard

    def _pressed(self, scene_pos: QPointF) -> None:
        if not self.page_sizes:
            return
        hit = self.view.scene_to_pdf(scene_pos)
        if self.tool == "line":
            self._finish_edit()
            if hit is None:
                return
            page, x, y = hit
            self.session.begin()
            placement = LinePlacement(new_id(), page, x, y, "", DEFAULT_FONT_SIZE)
            self.session.placements.append(placement)
            self.selected_id = placement.id
            self.editing_id = placement.id
            self.caret = 0
            self._refresh_chrome()
            return
        if self.tool == "paragraph":
            self._finish_edit()
            if hit is None:
                return
            page, x, y = hit
            self._drag = {"mode": "rubber", "page": page, "x": x, "y": y}
            self._rubber_page = page
            self._rubber = (x, y, x, y)
            self.view.refresh_overlay()
            return
        if self.tool == "signature":
            self._finish_edit()
            if hit is None:
                return
            self._place_signature(hit)
            return
        self._select_press(scene_pos, hit)

    def _moved(self, scene_pos: QPointF) -> None:
        if not self._drag:
            return
        mode = self._drag["mode"]
        if mode == "rubber":
            hit = self.view.scene_to_pdf(scene_pos)
            if hit is None or hit[0] != self._drag["page"]:
                return
            _, x, y = hit
            self._rubber = (self._drag["x"], self._drag["y"], x, y)
            self.view.refresh_overlay()
            return
        if mode == "move":
            origin = self._drag["origin_scene"]
            delta = scene_pos - self._drag["press_scene"]
            placed = self.view.scene_to_pdf(origin + delta)
            if placed is None:
                return
            placement = self.session.find(self._drag["id"])
            if placement is None:
                return
            placement.page, placement.x, placement.y = placed
            self.view.refresh_overlay()
            return
        if mode == "resize-paragraph":
            hit = self.view.scene_to_pdf(scene_pos)
            if hit is None:
                return
            placement = self.session.find(self._drag["id"])
            if not isinstance(placement, ParagraphPlacement):
                return
            x, y, width, height = _resize_rect(self._drag["rect"], self._drag["handle"], hit[1], hit[2])
            placement.x, placement.y = x, y
            placement.width, placement.height = width, height
            placement.page = self._drag["page"]
            self.view.refresh_overlay()
            return
        if mode == "resize-signature":
            hit = self.view.scene_to_pdf(scene_pos)
            placement = self.session.find(self._drag["id"])
            if hit is None or not isinstance(placement, SignaturePlacement):
                return
            if hit[0] != placement.page:
                return
            placement.width = max(MIN_SIGNATURE_WIDTH, abs(hit[1] - placement.x) * 2)
            self.view.refresh_overlay()

    def _released(self, scene_pos: QPointF) -> None:
        drag = self._drag
        self._drag = None
        if not drag:
            return
        if drag["mode"] == "rubber":
            self._rubber = None
            rect = _normalized(drag["x"], drag["y"], *_current_rubber_end(drag, scene_pos, self.view))
            if rect[2] >= MIN_RECT and rect[3] >= MIN_RECT:
                self.session.begin()
                placement = ParagraphPlacement(
                    new_id(),
                    drag["page"],
                    rect[0],
                    rect[1],
                    rect[2],
                    rect[3],
                    "",
                    DEFAULT_FONT_SIZE,
                )
                self.session.placements.append(placement)
                self.selected_id = placement.id
                self.editing_id = placement.id
                self.caret = 0
            self._refresh_chrome()
            return
        self.session.commit()
        self._refresh_chrome()

    def _key(self, event) -> None:
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier):
            event.ignore()
            return
        key = event.key()
        if key == Qt.Key.Key_Delete:
            self._delete_selected()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self._finish_edit()
            event.accept()
            return
        placement = self.session.find(self.editing_id) if self.editing_id else None
        if placement is None:
            selected = self.session.find(self.selected_id) if self.selected_id else None
            if isinstance(selected, (LinePlacement, ParagraphPlacement)):
                self.session.begin()
                self.editing_id = selected.id
                self.caret = len(selected.text)
                placement = selected
        if placement is None or not isinstance(placement, (LinePlacement, ParagraphPlacement)):
            event.ignore()
            return
        text = placement.text
        if key == Qt.Key.Key_Backspace:
            if self.caret > 0:
                placement.text = text[: self.caret - 1] + text[self.caret :]
                self.caret -= 1
            event.accept()
        elif key in (Qt.Key.Key_Left,):
            self.caret = max(0, self.caret - 1)
            event.accept()
        elif key == Qt.Key.Key_Right:
            self.caret = min(len(text), self.caret + 1)
            event.accept()
        elif key == Qt.Key.Key_Home:
            self.caret = 0
            event.accept()
        elif key == Qt.Key.Key_End:
            self.caret = len(text)
            event.accept()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if isinstance(placement, ParagraphPlacement):
                placement.text = text[: self.caret] + "\n" + text[self.caret :]
                self.caret += 1
            event.accept()
        else:
            character = event.text()
            if character and character.isprintable():
                placement.text = text[: self.caret] + character + text[self.caret :]
                self.caret += len(character)
                event.accept()
            else:
                event.ignore()
                return
        self.view.refresh_overlay()
        self._refresh_chrome()

    def _select_press(self, scene_pos: QPointF, hit: tuple[int, float, float] | None) -> None:
        if hit is not None:
            handle = self._hit_handle(hit[0], hit[1], hit[2])
            if handle is not None:
                placement = self.session.find(self.selected_id)
                self._finish_edit()
                self.session.begin()
                if isinstance(placement, ParagraphPlacement):
                    self._drag = {
                        "mode": "resize-paragraph",
                        "id": placement.id,
                        "page": placement.page,
                        "handle": handle,
                        "rect": (placement.x, placement.y, placement.width, placement.height),
                    }
                elif isinstance(placement, SignaturePlacement):
                    self._drag = {"mode": "resize-signature", "id": placement.id}
                return
        placement = self._hit_placement(hit) if hit else None
        if placement is None:
            self._finish_edit()
            self.selected_id = None
            self._refresh_chrome()
            return
        if isinstance(placement, (LinePlacement, ParagraphPlacement)) and placement.id == self.selected_id:
            if self.editing_id != placement.id:
                self._finish_edit()
                self.session.begin()
                self.editing_id = placement.id
            self.selected_id = placement.id
            self.caret = self._caret_at(placement, hit[1], hit[2]) if hit else len(_text_of(placement))
            self._refresh_chrome()
            return
        self._finish_edit()
        self.selected_id = placement.id
        self.session.begin()
        anchor = self.view.pdf_to_scene(placement.page, placement.x, placement.y)
        self._drag = {
            "mode": "move",
            "id": placement.id,
            "press_scene": scene_pos,
            "origin_scene": anchor,
        }
        self._refresh_chrome()

    def _place_signature(self, hit: tuple[int, float, float]) -> None:
        png = self._armed_png()
        if png is None:
            return
        page, x, y = hit
        self.session.begin()
        placement = SignaturePlacement(
            new_id(),
            page,
            x,
            y,
            SIGNATURE_WIDTH,
            png_aspect(png),
            png,
        )
        self.session.placements.append(placement)
        self.session.commit()
        self.selected_id = placement.id
        self._refresh_chrome()

    def _armed_png(self) -> bytes | None:
        if self.armed == "saved":
            return self.saved_png
        if self.armed == "pad" and self.pad.has_ink():
            return self.pad.to_png()
        return None

    def _finish_edit(self) -> None:
        placement = self.session.find(self.editing_id) if self.editing_id else None
        self.editing_id = None
        if isinstance(placement, (LinePlacement, ParagraphPlacement)) and placement.text == "":
            self.session.placements = [item for item in self.session.placements if item.id != placement.id]
            if self.selected_id == placement.id:
                self.selected_id = None
        self.session.commit()

    def _delete_selected(self) -> None:
        placement_id = self.editing_id or self.selected_id
        if placement_id is None:
            return
        self.editing_id = None
        if self.session._before is not None:
            before = self.session._before
            self.session._before = None
            self.session.placements = before
        if any(item.id == placement_id for item in self.session.placements):
            self.session.begin()
            self.session.placements = [item for item in self.session.placements if item.id != placement_id]
            self.session.commit()
        self.selected_id = None
        self._refresh_chrome()

    def _close_edit(self) -> None:
        self.editing_id = None
        self.session.commit()

    def _drop_missing_selection(self) -> None:
        if self.selected_id and self.session.find(self.selected_id) is None:
            self.selected_id = None

    def _size_changed(self, value: int) -> None:
        if self._size_guard:
            return
        placement = self.session.find(self.selected_id) if self.selected_id else None
        if not isinstance(placement, (LinePlacement, ParagraphPlacement)):
            return
        if self.session._before is None:
            self.session.begin()
        placement.font_size = float(value)
        self.view.refresh_overlay()
        self._refresh_title()

    def _refresh_chrome(self) -> None:
        placement = self.session.find(self.selected_id) if self.selected_id else None
        self._size_guard = True
        if isinstance(placement, (LinePlacement, ParagraphPlacement)):
            self.size_box.setEnabled(True)
            self.size_box.setValue(int(round(placement.font_size)))
        else:
            self.size_box.setEnabled(False)
            self.size_box.setValue(int(DEFAULT_FONT_SIZE))
        self._size_guard = False
        self.undo_button.setEnabled(self.session.can_undo())
        self.redo_button.setEnabled(self.session.can_redo())
        self._refresh_title()
        self.view.refresh_overlay()

    def _refresh_title(self) -> None:
        name = self.source_path.name if self.source_path else "No file"
        mark = " *" if self.session.dirty() else ""
        self.setWindowTitle(f"{name}{mark} — pdf-editor")

    def _paint_overlay(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        for placement in self.session.placements:
            self._paint_placement(painter, placement, active=True)
        if self._rubber and self._rubber_page is not None:
            rect = _normalized(*self._rubber)
            scene = self._pdf_rect(self._rubber_page, rect)
            pen = QPen(QColor("#1d4ed8"), 1, Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(scene)

    def _paint_placement(self, painter: QPainter, placement: Placement, active: bool) -> None:
        selected = placement.id == self.selected_id
        if isinstance(placement, LinePlacement):
            self._paint_text_block(
                painter,
                placement.page,
                placement.x,
                placement.y - helv().ascender * placement.font_size,
                [placement.text],
                placement.font_size,
            )
            if selected:
                self._stroke_rect(painter, placement.page, line_bbox(placement.x, placement.y, placement.text, placement.font_size), selected=True)
        elif isinstance(placement, ParagraphPlacement):
            lines = [text for text, _ in wrap_paragraph(placement.text, placement.font_size, placement.width)]
            self._paint_text_block(painter, placement.page, placement.x, placement.y, lines, placement.font_size)
            guide = (placement.x, placement.y, placement.x + placement.width, placement.y + placement.height)
            self._stroke_rect(painter, placement.page, guide, selected=selected, dashed=True)
        elif isinstance(placement, SignaturePlacement):
            rect = signature_rect(placement.x, placement.y, placement.width, placement.aspect)
            image = QImage.fromData(placement.png)
            target = self._pdf_rect(placement.page, rect)
            painter.drawImage(target, image)
            if selected:
                self._stroke_rect(painter, placement.page, rect, selected=True)
        if selected:
            self._paint_handles(painter, placement)
            if placement.id == self.editing_id and isinstance(placement, (LinePlacement, ParagraphPlacement)):
                self._paint_caret(painter, placement)

    def _paint_text_block(
        self,
        painter: QPainter,
        page: int,
        x: float,
        top: float,
        lines: list[str],
        font_size: float,
    ) -> None:
        key = (tuple(lines), round(font_size, 2), round(self.view.scale, 3))
        image = self._text_cache.get(key)
        if image is None:
            pix = render_text_block(lines, font_size, self.view.scale)
            if pix is None:
                return
            image = pixmap_image(pix)
            self._text_cache[key] = image
        painter.drawImage(self.view.pdf_to_scene(page, x, top), image)

    def _paint_caret(self, painter: QPainter, placement: LinePlacement | ParagraphPlacement) -> None:
        point = self._caret_point(placement)
        if point is None:
            return
        scene = self.view.pdf_to_scene(placement.page, point[0], point[1])
        height = line_height(placement.font_size) * self.view.scale
        painter.setPen(QPen(QColor("#1d4ed8"), 1))
        painter.drawLine(scene, QPointF(scene.x(), scene.y() + height))

    def _paint_handles(self, painter: QPainter, placement: Placement) -> None:
        if isinstance(placement, LinePlacement):
            return
        rect = self._guide_rect(placement)
        if rect is None:
            return
        for box in _handle_boxes(rect, self.view.scale).values():
            scene = self._pdf_rect(placement.page, box)
            painter.setPen(QPen(QColor("#1d4ed8"), 1))
            painter.setBrush(QColor("#ffffff"))
            painter.drawRect(scene)

    def _stroke_rect(self, painter: QPainter, page: int, rect: tuple[float, float, float, float], selected: bool, dashed: bool = False) -> None:
        color = QColor("#1d4ed8") if selected else QColor("#64748b")
        pen = QPen(color, 1, Qt.PenStyle.DashLine if dashed else Qt.PenStyle.SolidLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(self._pdf_rect(page, rect))

    def _pdf_rect(self, page: int, rect: tuple[float, float, float, float]) -> QRectF:
        x0, y0, x1, y1 = rect
        a = self.view.pdf_to_scene(page, x0, y0)
        b = self.view.pdf_to_scene(page, x1, y1)
        return QRectF(a, b).normalized()

    def _hit_placement(self, hit: tuple[int, float, float]) -> Placement | None:
        page, x, y = hit
        for placement in reversed(self.session.placements):
            if placement.page != page:
                continue
            rect = self._hit_rect(placement)
            if rect and contains(rect, x, y, pad=3):
                return placement
        return None

    def _hit_handle(self, page: int, x: float, y: float) -> str | None:
        placement = self.session.find(self.selected_id) if self.selected_id else None
        if placement is None or placement.page != page or isinstance(placement, LinePlacement):
            return None
        rect = self._guide_rect(placement)
        if rect is None:
            return None
        for name, box in _handle_boxes(rect, self.view.scale).items():
            if isinstance(placement, SignaturePlacement) and name not in {"nw", "ne", "sw", "se"}:
                continue
            if contains(box, x, y):
                return name
        return None

    def _hit_rect(self, placement: Placement) -> tuple[float, float, float, float] | None:
        if isinstance(placement, LinePlacement):
            return line_bbox(placement.x, placement.y, placement.text or " ", placement.font_size)
        if isinstance(placement, ParagraphPlacement):
            lines = wrap_paragraph(placement.text, placement.font_size, placement.width)
            bottom = paragraph_text_bottom(placement.y, placement.font_size, len(lines))
            return (
                placement.x,
                placement.y,
                placement.x + placement.width,
                max(placement.y + placement.height, bottom),
            )
        return signature_rect(placement.x, placement.y, placement.width, placement.aspect)

    def _guide_rect(self, placement: Placement) -> tuple[float, float, float, float] | None:
        if isinstance(placement, ParagraphPlacement):
            return (placement.x, placement.y, placement.x + placement.width, placement.y + placement.height)
        if isinstance(placement, SignaturePlacement):
            return signature_rect(placement.x, placement.y, placement.width, placement.aspect)
        return None

    def _caret_at(self, placement: LinePlacement | ParagraphPlacement, x: float, y: float) -> int:
        if isinstance(placement, LinePlacement):
            return caret_index_in_line(placement.text, placement.font_size, x - placement.x)
        lines = wrap_paragraph(placement.text, placement.font_size, placement.width)
        if not lines:
            return 0
        step = line_height(placement.font_size)
        index = min(max(int((y - placement.y) / step), 0), len(lines) - 1)
        line, start = lines[index]
        return start + caret_index_in_line(line, placement.font_size, x - placement.x)

    def _caret_point(self, placement: LinePlacement | ParagraphPlacement) -> tuple[float, float] | None:
        if isinstance(placement, LinePlacement):
            return (
                placement.x + text_width(placement.text[: self.caret], placement.font_size),
                placement.y - helv().ascender * placement.font_size,
            )
        lines = wrap_paragraph(placement.text, placement.font_size, placement.width)
        if not lines:
            return None
        chosen = 0
        for index, (line, start) in enumerate(lines):
            if start <= self.caret:
                chosen = index
        line, start = lines[chosen]
        baseline_top = placement.y + chosen * line_height(placement.font_size)
        return (
            placement.x + text_width(line[: self.caret - start], placement.font_size),
            baseline_top,
        )


def _text_of(placement: Placement) -> str:
    if isinstance(placement, (LinePlacement, ParagraphPlacement)):
        return placement.text
    return ""


def _normalized(x0: float, y0: float, x1: float, y1: float) -> tuple[float, float, float, float]:
    left, right = sorted((x0, x1))
    top, bottom = sorted((y0, y1))
    return left, top, right - left, bottom - top


def _current_rubber_end(drag: dict, scene_pos: QPointF, view: PageView) -> tuple[float, float]:
    hit = view.scene_to_pdf(scene_pos)
    if hit is None or hit[0] != drag["page"]:
        return drag["x"], drag["y"]
    return hit[1], hit[2]


def _resize_rect(
    rect: tuple[float, float, float, float],
    handle: str,
    x: float,
    y: float,
) -> tuple[float, float, float, float]:
    origin_x, origin_y, width, height = rect
    x0, y0, x1, y1 = origin_x, origin_y, origin_x + width, origin_y + height
    if "w" in handle:
        x0 = min(x, x1 - MIN_RECT)
    if "e" in handle:
        x1 = max(x, x0 + MIN_RECT)
    if "n" in handle:
        y0 = min(y, y1 - MIN_RECT)
    if "s" in handle:
        y1 = max(y, y0 + MIN_RECT)
    return x0, y0, x1 - x0, y1 - y0


def _handle_boxes(rect: tuple[float, float, float, float], scale: float) -> dict[str, tuple[float, float, float, float]]:
    x0, y0, x1, y1 = rect
    points = {
        "nw": (x0, y0),
        "n": ((x0 + x1) / 2, y0),
        "ne": (x1, y0),
        "e": (x1, (y0 + y1) / 2),
        "se": (x1, y1),
        "s": ((x0 + x1) / 2, y1),
        "sw": (x0, y1),
        "w": (x0, (y0 + y1) / 2),
    }
    half = 5 / max(scale, 0.01)
    boxes = {}
    for name, (x, y) in points.items():
        boxes[name] = (x - half, y - half, x + half, y + half)
    return boxes
