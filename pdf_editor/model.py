"""Placements on a source, plus undo of placement changes."""

from __future__ import annotations

import copy
import uuid
from dataclasses import dataclass

from pdf_editor.geometry import DEFAULT_FONT_SIZE


def new_id() -> str:
    return uuid.uuid4().hex


@dataclass
class LinePlacement:
    id: str
    page: int
    x: float
    y: float
    text: str
    font_size: float = DEFAULT_FONT_SIZE


@dataclass
class ParagraphPlacement:
    id: str
    page: int
    x: float
    y: float
    width: float
    height: float
    text: str
    font_size: float = DEFAULT_FONT_SIZE


@dataclass
class SignaturePlacement:
    id: str
    page: int
    x: float
    y: float
    width: float
    aspect: float
    png: bytes


Placement = LinePlacement | ParagraphPlacement | SignaturePlacement


class Session:
    """The placements on the open source, and the undo stack for those placements."""

    def __init__(self) -> None:
        self.placements: list[Placement] = []
        self.saved: list[Placement] = []
        self.undo_stack: list[list[Placement]] = []
        self.redo_stack: list[list[Placement]] = []
        self._before: list[Placement] | None = None

    def dirty(self) -> bool:
        return self.placements != self.saved

    def mark_saved(self) -> None:
        self.saved = copy.deepcopy(self.placements)

    def reset(self) -> None:
        self.placements = []
        self.saved = []
        self.undo_stack = []
        self.redo_stack = []
        self._before = None

    def find(self, placement_id: str) -> Placement | None:
        for placement in self.placements:
            if placement.id == placement_id:
                return placement
        return None

    def begin(self) -> None:
        if self._before is None:
            self._before = copy.deepcopy(self.placements)

    def commit(self) -> None:
        if self._before is None:
            return
        if self._before != self.placements:
            self.undo_stack.append(self._before)
            self.redo_stack.clear()
        self._before = None

    def change(self) -> None:
        """Record an immediate placement change. Call begin() first, mutate, then change()."""
        self.commit()

    def undo(self) -> None:
        self.commit()
        if not self.undo_stack:
            return
        self.redo_stack.append(copy.deepcopy(self.placements))
        self.placements = self.undo_stack.pop()

    def redo(self) -> None:
        self.commit()
        if not self.redo_stack:
            return
        self.undo_stack.append(copy.deepcopy(self.placements))
        self.placements = self.redo_stack.pop()

    def can_undo(self) -> bool:
        return bool(self.undo_stack) or (
            self._before is not None and self._before != self.placements
        )

    def can_redo(self) -> bool:
        return bool(self.redo_stack) and self._before is None
