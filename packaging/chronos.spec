# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller entry point for CHRONOS (Windows x64).

Select the packaging shape with CHRONOS_BUILD_VARIANT:
  onedir   -> <dist>/CHRONOS/CHRONOS.exe plus _internal/ (portable folder)
  onefile  -> <dist>/CHRONOS.exe (single self-extracting executable)

Build through scripts/build_release.py so every artifact is staged and
hashed consistently.  Both variants use the same Analysis: native Qt
plugins, PySide6, tzdata and the complete assets tree are collected.
"""
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

PROJECT_ROOT = Path(SPECPATH).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from services.paths import APP_NAME, APP_VERSION  # noqa: E402

VARIANT = os.environ.get("CHRONOS_BUILD_VARIANT", "onedir").strip().lower()
if VARIANT not in {"onedir", "onefile"}:
    raise SystemExit(f"CHRONOS_BUILD_VARIANT must be 'onedir' or 'onefile', got {VARIANT!r}")

VERSION_FILE = PROJECT_ROOT / "packaging" / "version_info.txt"
APP_ICON = PROJECT_ROOT / "assets" / "icons" / "chronos.ico"

# The whole assets directory travels with the executable: 48 SVG line icons,
# two PNG brand images, two ICO files, eight WAV sounds and the Natural Earth
# land GeoJSON used by the World Clock map.  tzdata supplies the IANA
# database for zoneinfo on Windows, where the OS has no zoneinfo directory.
datas = [(str(PROJECT_ROOT / "assets"), "assets")]
datas += collect_data_files("tzdata")

hiddenimports = collect_submodules("tzdata")
# Windows-only audio fallback imported lazily inside SoundService.
if sys.platform == "win32":
    hiddenimports += ["winsound"]

a = Analysis(
    [str(PROJECT_ROOT / "main.py")],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "unittest",
        "pydoc",
        "PIL",
        "numpy",
    ],
    noarchive=False,
    optimize=0,
)
# CHRONOS ships an English Qt UI; the 128 Qt example translations collected
# by the stock PySide6 hook are unused weight and, in the one-file build,
# 128 extra files to unpack on every launch.
a.datas = [
    entry for entry in a.datas
    if not str(entry[0]).replace("\\", "/").startswith("PySide6/translations/")
]

pyz = PYZ(a.pure)

if VARIANT == "onefile":
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=str(APP_ICON),
        version=str(VERSION_FILE),
    )
else:
    exe = EXE(
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name=APP_NAME,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=str(APP_ICON),
        version=str(VERSION_FILE),
    )
    coll = COLLECT(
        exe,
        a.binaries,
        a.datas,
        strip=False,
        upx=False,
        upx_exclude=[],
        name=APP_NAME,
    )
