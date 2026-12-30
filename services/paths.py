"""Filesystem locations used by the application.

When running from source, assets sit beside the project modules.  In a
PyInstaller build they are unpacked under ``sys._MEIPASS``: the ``_internal``
folder of a one-dir build, or the private extraction folder of a one-file
build.  Keeping this decision in one place means icons, sounds and the map
never depend on the current working directory or on where the exe was copied.
"""
from __future__ import annotations

import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    # PyInstaller 6 sets _MEIPASS for both one-dir (…/_internal) and one-file
    # (a temporary _MEI… folder) bundles.
    APP_ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
else:
    APP_ROOT = Path(__file__).resolve().parent.parent

ASSETS_DIR = APP_ROOT / "assets"
ICONS_DIR = ASSETS_DIR / "icons"
SOUNDS_DIR = ASSETS_DIR / "sounds"
MAPS_DIR = ASSETS_DIR / "maps"

APP_NAME = "CHRONOS"
APP_VERSION = "1.0.0"
TAGLINE = "Temporal Observatory"


def asset(*parts: str) -> Path:
    """Return an absolute path inside the bundled assets folder."""
    return ASSETS_DIR.joinpath(*parts)
