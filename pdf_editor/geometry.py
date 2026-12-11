"""Placement geometry in PDF points. Origin is the top-left of the page, y grows downward."""

from __future__ import annotations

import pymupdf

DEFAULT_FONT_SIZE = 12.0
SIGNATURE_WIDTH = 180.0
MIN_SIGNATURE_WIDTH = 24.0
MIN_RECT = 8.0

_font: pymupdf.Font | None = None


def helv() -> pymupdf.Font:
    global _font
    if _font is None:
        _font = pymupdf.Font("helv")
    return _font


def line_height(font_size: float) -> float:
    font = helv()
    return (font.ascender - font.descender) * font_size


def text_width(text: str, font_size: float) -> float:
    if not text:
        return 0.0
    return helv().text_length(text, fontsize=font_size)


def wrap_paragraph(text: str, font_size: float, width: float) -> list[tuple[str, int]]:
    """Wrap text to a width. Each entry is the visible line and its start index in text."""
    if text == "":
        return [("", 0)]
    lines: list[tuple[str, int]] = []
    offset = 0
    chunks = text.split("\n")
    for chunk_i, chunk in enumerate(chunks):
        wrapped = _wrap_chunk(chunk, font_size, width, offset)
        lines.extend(wrapped or [("", offset)])
        offset += len(chunk)
        if chunk_i != len(chunks) - 1:
            offset += 1
    return lines


def _wrap_chunk(chunk: str, font_size: float, width: float, offset: int) -> list[tuple[str, int]]:
    if chunk == "":
        return []
    spans: list[tuple[str, int]] = []
    pos = offset
    parts = chunk.split(" ")
    for part_i, part in enumerate(parts):
        spans.append((part, pos))
        pos += len(part)
        if part_i != len(parts) - 1:
            pos += 1
    lines: list[tuple[str, int]] = []
    current: list[str] = []
    current_start = spans[0][1]
    for word, word_pos in spans:
        trial = " ".join(current + [word])
        if current and text_width(trial, font_size) > width:
            lines.append((" ".join(current), current_start))
            current = [word]
            current_start = word_pos
        else:
            if not current:
                current_start = word_pos
            current.append(word)
    if current:
        lines.append((" ".join(current), current_start))
    return lines


def line_baselines(top: float, font_size: float, count: int) -> list[float]:
    first = top + helv().ascender * font_size
    step = line_height(font_size)
    return [first + i * step for i in range(count)]


def line_bbox(x: float, baseline: float, text: str, font_size: float) -> tuple[float, float, float, float]:
    font = helv()
    top = baseline - font.ascender * font_size
    bottom = baseline - font.descender * font_size
    return (x, top, x + max(text_width(text, font_size), 4.0), bottom)


def paragraph_text_bottom(top: float, font_size: float, line_count: int) -> float:
    if line_count <= 0:
        return top
    last = line_baselines(top, font_size, line_count)[-1]
    return last - helv().descender * font_size


def signature_rect(x: float, y: float, width: float, aspect: float) -> tuple[float, float, float, float]:
    """Rectangle for a signature whose bottom-center is (x, y). aspect is height / width."""
    height = width * aspect
    return (x - width / 2, y - height, x + width / 2, y)


def contains(rect: tuple[float, float, float, float], x: float, y: float, pad: float = 0.0) -> bool:
    x0, y0, x1, y1 = rect
    return (x0 - pad) <= x <= (x1 + pad) and (y0 - pad) <= y <= (y1 + pad)


def caret_index_in_line(text: str, font_size: float, local_x: float) -> int:
    if local_x <= 0 or not text:
        return 0
    best = 0
    best_dist = abs(local_x)
    for i in range(1, len(text) + 1):
        dist = abs(text_width(text[:i], font_size) - local_x)
        if dist < best_dist:
            best = i
            best_dist = dist
    return best
