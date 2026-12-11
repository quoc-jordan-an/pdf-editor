# pdf-editor

Place a line, a paragraph, or a signature on a PDF, then save a separate copy. The file you open stays as it was.

```bash
pyenv local 3.12.12
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m pdf_editor
python -m pdf_editor lease.pdf
```

Python 3.11 or newer. The window opens on the Windows desktop from WSL when a display is available. Packaging a double-clicked `.exe` is later work.
