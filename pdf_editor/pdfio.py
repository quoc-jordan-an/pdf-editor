"""Read a source PDF and write a copy with placements laid on top."""

from __future__ import annotations

from pathlib import Path

import pymupdf

from pdf_editor.geometry import (
    line_baselines,
    line_height,
    text_width,
    wrap_paragraph,
)
from pdf_editor.model import LinePlacement, ParagraphPlacement, Placement, SignaturePlacement


class PasswordProtected(Exception):
    """The source asks for a password."""


class UnreadablePdf(Exception):
    """The file is not a PDF this program can open."""


def open_source(path: Path) -> tuple[bytes, list[tuple[float, float]]]:
    try:
        doc = pymupdf.open(path)
    except Exception as exc:
        raise UnreadablePdf(str(exc)) from exc
    if doc.is_encrypted and doc.needs_pass:
        if not doc.authenticate(""):
            doc.close()
            raise PasswordProtected(path.name)
    if doc.page_count < 1:
        doc.close()
        raise UnreadablePdf("This PDF has no pages.")
    sizes = [(page.rect.width, page.rect.height) for page in doc]
    data = path.read_bytes()
    doc.close()
    return data, sizes


def render_page(source: bytes, index: int, scale: float) -> pymupdf.Pixmap:
    doc = pymupdf.open(stream=source, filetype="pdf")
    try:
        page = doc[index]
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    finally:
        doc.close()


def render_text_block(lines: list[str], font_size: float, scale: float) -> pymupdf.Pixmap | None:
    content = [line for line in lines]
    if not any(content):
        return None
    width = max((text_width(line, font_size) for line in content), default=1.0)
    width = max(width, 1.0)
    height = max(line_height(font_size) * len(content), 1.0)
    doc = pymupdf.open()
    try:
        page = doc.new_page(width=width, height=height)
        for baseline, line in zip(line_baselines(0, font_size, len(content)), content):
            if not line:
                continue
            page.insert_text(
                (0, baseline),
                line,
                fontsize=font_size,
                fontname="helv",
                color=(0, 0, 0),
            )
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=True)
    finally:
        doc.close()


def write_copy(source: bytes, dest: Path, placements: list[Placement]) -> None:
    doc = pymupdf.open(stream=source, filetype="pdf")
    try:
        for placement in placements:
            page = doc[placement.page]
            if isinstance(placement, LinePlacement):
                if placement.text:
                    page.insert_text(
                        (placement.x, placement.y),
                        placement.text,
                        fontsize=placement.font_size,
                        fontname="helv",
                        color=(0, 0, 0),
                    )
            elif isinstance(placement, ParagraphPlacement):
                lines = [text for text, _ in wrap_paragraph(placement.text, placement.font_size, placement.width)]
                for baseline, line in zip(
                    line_baselines(placement.y, placement.font_size, len(lines)),
                    lines,
                ):
                    if line:
                        page.insert_text(
                            (placement.x, baseline),
                            line,
                            fontsize=placement.font_size,
                            fontname="helv",
                            color=(0, 0, 0),
                        )
            elif isinstance(placement, SignaturePlacement):
                from pdf_editor.geometry import signature_rect

                rect = signature_rect(placement.x, placement.y, placement.width, placement.aspect)
                page.insert_image(pymupdf.Rect(*rect), stream=placement.png, keep_proportion=True)
        dest.parent.mkdir(parents=True, exist_ok=True)
        doc.save(dest)
    finally:
        doc.close()


def image_has_transparency(data: bytes) -> bool:
    """True when some pixel is see-through, so the page can show around the ink."""
    try:
        pix = pymupdf.Pixmap(data)
    except Exception:
        return False
    if not pix.alpha:
        return False
    samples = pix.samples
    step = pix.n
    return any(samples[i] < 255 for i in range(step - 1, len(samples), step))


def png_aspect(data: bytes) -> float:
    pix = pymupdf.Pixmap(data)
    if pix.width <= 0:
        return 1.0
    return pix.height / pix.width

