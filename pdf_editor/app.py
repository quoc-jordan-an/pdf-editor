"""Start the placement window from a command."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from pdf_editor.window import MainWindow


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pdf-editor")
    parser.add_argument("pdf", nargs="?", type=Path, help="PDF to open. Omit to start with no file.")
    args = parser.parse_args(argv)
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    if args.pdf is not None:
        window.open_path(args.pdf.expanduser())
    return app.exec()
