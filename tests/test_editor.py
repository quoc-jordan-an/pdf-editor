"""Placement geometry, copy writing, and the window's place-and-save path."""

import os
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf

from pdf_editor.geometry import caret_index_in_line, signature_rect, text_width, wrap_paragraph
from pdf_editor.model import LinePlacement, Session
from pdf_editor.pdfio import PasswordProtected, image_has_transparency, open_source, write_copy


def make_pdf(path: Path, pages: int = 1) -> None:
    doc = pymupdf.open()
    for index in range(pages):
        page = doc.new_page(width=400, height=500)
        page.insert_text((72, 40), f"Page {index + 1} stays")
    doc.save(path)
    doc.close()


class GeometryTests(unittest.TestCase):
    def test_wrap_keeps_indexes_and_newlines(self) -> None:
        lines = wrap_paragraph("hello world", 12, text_width("hello wo", 12))
        self.assertGreaterEqual(len(lines), 2)
        self.assertEqual(lines[0][0], "hello")
        self.assertIn("world", lines[1][0])
        self.assertEqual(wrap_paragraph("ab\ncd", 12, 500), [("ab", 0), ("cd", 3)])
        self.assertEqual(wrap_paragraph("ab\n", 12, 500), [("ab", 0), ("", 3)])

    def test_caret_lands_on_the_nearer_character(self) -> None:
        self.assertEqual(caret_index_in_line("hello", 12, 0), 0)
        self.assertEqual(caret_index_in_line("hello", 12, 10_000), 5)

    def test_signature_bottom_center(self) -> None:
        x0, y0, x1, y1 = signature_rect(100, 200, 40, 0.5)
        self.assertEqual((x0 + x1) / 2, 100)
        self.assertEqual(y1, 200)
        self.assertEqual(y1 - y0, 20)


class SessionTests(unittest.TestCase):
    def test_undo_covers_a_placement_and_not_before_it(self) -> None:
        session = Session()
        session.begin()
        session.placements.append(LinePlacement("a", 0, 1, 2, "Hi"))
        session.commit()
        self.assertTrue(session.dirty())
        session.undo()
        self.assertEqual(session.placements, [])
        session.redo()
        self.assertEqual(session.placements[0].text, "Hi")


class PdfTests(unittest.TestCase):
    def test_password_is_refused(self) -> None:
        path = Path("/tmp/pdf-editor-locked.pdf")
        doc = pymupdf.open()
        doc.new_page()
        doc.save(
            path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            user_pw="secret",
            owner_pw="owner",
        )
        doc.close()
        with self.assertRaises(PasswordProtected):
            open_source(path)

    def test_copy_keeps_original_words_and_adds_the_line(self) -> None:
        folder = Path("/tmp/pdf-editor-copy")
        folder.mkdir(exist_ok=True)
        source = folder / "lease.pdf"
        dest = folder / "lease-copy.pdf"
        make_pdf(source)
        original = source.read_bytes()
        write_copy(
            original,
            dest,
            [LinePlacement("a", 0, 72, 120, "Jordan", 12)],
        )
        self.assertEqual(source.read_bytes(), original)
        text = pymupdf.open(dest)[0].get_text()
        self.assertIn("Page 1 stays", text)
        self.assertIn("Jordan", text)

    def test_paragraph_overflow_is_written(self) -> None:
        folder = Path("/tmp/pdf-editor-para")
        folder.mkdir(exist_ok=True)
        source = folder / "note.pdf"
        dest = folder / "note-copy.pdf"
        make_pdf(source)
        from pdf_editor.model import ParagraphPlacement

        write_copy(
            source.read_bytes(),
            dest,
            [ParagraphPlacement("p", 0, 72, 80, 40, 10, "one two three four", 12)],
        )
        text = pymupdf.open(dest)[0].get_text()
        for word in ("one", "two", "three", "four"):
            self.assertIn(word, text)

    def test_solid_png_is_not_transparent(self) -> None:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), 0)
        pix.clear_with(255)
        self.assertFalse(image_has_transparency(pix.tobytes("png")))

    def test_clear_png_is_transparent(self) -> None:
        pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), 1)
        pix.clear_with(0)
        pix.set_pixel(1, 1, (0, 0, 0, 0))
        self.assertTrue(image_has_transparency(pix.tobytes("png")))


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from PySide6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def test_click_types_a_line_and_the_source_stays(self) -> None:
        from PySide6.QtCore import QEvent, Qt
        from PySide6.QtGui import QKeyEvent

        from pdf_editor.window import MainWindow

        folder = Path("/tmp/pdf-editor-window")
        folder.mkdir(exist_ok=True)
        source = folder / "form.pdf"
        make_pdf(source, pages=2)
        window = MainWindow()
        self.assertTrue(window.open_path(source))
        window._set_tool("line")
        window._pressed(window.view.pdf_to_scene(0, 80, 150))
        window._key(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_J, Qt.KeyboardModifier.NoModifier, "J"))
        window._finish_edit()
        dest = folder / "form-copy.pdf"
        before = source.read_bytes()
        write_copy(window.source_bytes, dest, window.session.placements)
        self.assertEqual(source.read_bytes(), before)
        text = pymupdf.open(dest)[0].get_text()
        self.assertIn("J", text)
        self.assertIn("Page 1 stays", text)
        window.session.mark_saved()
        window.close()


if __name__ == "__main__":
    unittest.main()
