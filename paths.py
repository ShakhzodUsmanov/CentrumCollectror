"""Path resolution that works both when running from source and when frozen
into a PyInstaller build.

- APP_DIR: writable folder for data files (prices.db, routes.json). Next to the
  exe when frozen, the source folder otherwise.
- RESOURCE_DIR: read-only bundled resources (templates/, static_dist/). Points
  at PyInstaller's unpack dir (_internal) when frozen.

Also pins PLAYWRIGHT_BROWSERS_PATH to a `ms-playwright` folder next to the exe
when frozen, so the portable build ships its own Chromium and never downloads
anything on the target machine.
"""
import os
import sys

FROZEN = getattr(sys, "frozen", False)

if FROZEN:
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
    os.environ.setdefault(
        "PLAYWRIGHT_BROWSERS_PATH", os.path.join(APP_DIR, "ms-playwright")
    )
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = APP_DIR
