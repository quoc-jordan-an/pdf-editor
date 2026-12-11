# Start the window from a command

The program is the Qt window already designed: one Source, Placements, and a Copy. You start it by running a command, and the window opens. The double-clicked Windows exe is later work, tracked in https://github.com/quoc-jordan-an/pdf-editor/issues/1. PySide is the window. PyMuPDF reads the Source and writes the Copy.

## Considered Options

- **One-shot command that writes the Copy and exits**: no window. Set aside, because starting the program from a command still shows the pages, tools, and drawing pad.
- **Windows exe first**: packaging before the window exists. Deferred to issue 1.

## Consequences

- Day-to-day use is running the Python program so the window opens, including from WSL with Python 3.12 through WSLg.
- PyInstaller, a Windows Python install, and the desktop exe are not part of this step.
