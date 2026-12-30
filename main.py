"""CHRONOS — Temporal Observatory. Native PySide6 Windows desktop clock suite.

Run with:       python main.py
Version:        python main.py --version
Bundled check:  python main.py --self-check
"""
from __future__ import annotations

import os
import sys

# Make the project root importable when launched from another working directory.
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _set_windows_app_id() -> None:
    """Give CHRONOS its own taskbar identity, separate from every other clock app."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("CHRONOS.TemporalObservatory.Desktop.1")
    except Exception:
        pass


def _write_windows_stdout(text: str) -> bool:
    """Write bytes to redirected stdout or the launching console.

    A windowed (GUI-subsystem) PyInstaller build has no stdout stream of its
    own.  For ``CHRONOS.exe --version`` we therefore write directly to the
    inherited stdout pipe/file when one exists, or briefly attach to the
    parent console.  Normal GUI launches never call this helper.
    """
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
        kernel32.GetStdHandle.restype = wintypes.HANDLE
        kernel32.WriteFile.argtypes = [
            wintypes.HANDLE,
            wintypes.LPCVOID,
            wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
            wintypes.LPVOID,
        ]
        kernel32.WriteFile.restype = wintypes.BOOL

        invalid = wintypes.HANDLE(-1).value
        std_output = wintypes.DWORD(-11).value  # STD_OUTPUT_HANDLE
        handle = kernel32.GetStdHandle(std_output)
        if not handle or handle == invalid:
            if not kernel32.AttachConsole(wintypes.DWORD(-1).value):  # ATTACH_PARENT_PROCESS
                return False
            handle = kernel32.GetStdHandle(std_output)
            if not handle or handle == invalid:
                return False

        data = text.encode("ascii", errors="replace")
        written = wintypes.DWORD(0)
        if not kernel32.WriteFile(handle, data, len(data), ctypes.byref(written), None):
            return False
        return written.value == len(data)
    except Exception:
        return False


def _emit_cli_output(text: str) -> None:
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        if _write_windows_stdout(text):
            return
    stream = getattr(sys, "stdout", None)
    if stream is not None:
        try:
            stream.write(text)
            stream.flush()
        except (OSError, ValueError):
            pass


def _format_utc_offset(offset) -> str:
    """Format a timedelta as UTC+HH:MM / UTC-HH:MM for self-check output."""
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def _bundle_self_check() -> int:
    """Verify bundled assets, tzdata and Qt imports without opening a window.

    Used by the packaging smoke harness on the frozen executables. It never
    constructs Storage or MainWindow, so no profile or state file is touched.
    """
    import json
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    from zoneinfo import ZoneInfo

    from services.paths import (
        APP_NAME,
        APP_VERSION,
        ASSETS_DIR,
        ICONS_DIR,
        MAPS_DIR,
        SOUNDS_DIR,
    )

    lines = [f"{APP_NAME} {APP_VERSION} self-check"]
    failures: list[str] = []
    lines.append(f"frozen: {'yes' if getattr(sys, 'frozen', False) else 'no'}")
    lines.append(f"assets: {ASSETS_DIR}")

    try:
        from PySide6.QtCore import QByteArray, QLibraryInfo, qVersion
        from PySide6.QtMultimedia import QSoundEffect  # noqa: F401
        from PySide6.QtSvg import QSvgRenderer
        from PySide6.QtWidgets import QApplication  # noqa: F401

        svg_files = sorted(ICONS_DIR.glob("*.svg"))
        png_files = sorted(ICONS_DIR.glob("*.png"))
        ico_files = sorted(ICONS_DIR.glob("*.ico"))
        valid_svg = 0
        for icon in svg_files:
            raw = icon.read_text(encoding="utf-8").replace("{color}", "#FFFFFF")
            if QSvgRenderer(QByteArray(raw.encode("utf-8"))).isValid():
                valid_svg += 1
        lines.append(
            f"icons: {len(svg_files)} SVG ({valid_svg} valid), "
            f"{len(png_files)} PNG, {len(ico_files)} ICO"
        )
        if len(svg_files) != 48 or valid_svg != 48 or len(png_files) < 2 or len(ico_files) < 2:
            failures.append("icon bundle incomplete or an SVG failed to parse")

        plugins_path = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))
        platform_plugin = plugins_path / "platforms" / "qwindows.dll"
        multimedia_plugin = plugins_path / "multimedia"
        multimedia_ok = multimedia_plugin.is_dir() and any(multimedia_plugin.glob("*.dll"))
        lines.append(f"qt: {qVersion()}, plugins: {plugins_path}")
        lines.append(
            f"qt plugins: windows={'ok' if platform_plugin.is_file() else 'missing'}, "
            f"multimedia={'ok' if multimedia_ok else 'missing'}"
        )
        if not platform_plugin.is_file():
            failures.append("Qt Windows platform plugin is missing")
        if not multimedia_ok:
            failures.append("Qt multimedia plugin is missing")
    except Exception as exc:  # pragma: no cover - exercised by smoke harness
        failures.append(f"Qt import/plugin check failed: {exc!r}")

    try:
        wav_files = sorted(SOUNDS_DIR.glob("*.wav"))
        readable_wavs = 0
        for wav in wav_files:
            with wav.open("rb") as handle:
                header = handle.read(12)
            if len(header) == 12 and header[:4] == b"RIFF" and header[8:12] == b"WAVE":
                readable_wavs += 1
        lines.append(f"sounds: {readable_wavs}/{len(wav_files)} RIFF/WAVE files readable")
        if len(wav_files) != 8 or readable_wavs != 8:
            failures.append("sound bundle incomplete or a WAV header is invalid")
    except Exception as exc:
        failures.append(f"sound check failed: {exc!r}")

    try:
        map_files = sorted(MAPS_DIR.glob("*.geojson"))
        feature_count = 0
        if map_files:
            payload = json.loads(map_files[0].read_text(encoding="utf-8"))
            feature_count = len(payload.get("features", []))
        lines.append(f"maps: {len(map_files)} GeoJSON, {feature_count} land features")
        if len(map_files) != 1 or feature_count < 100:
            failures.append("world map GeoJSON missing or implausible")
    except Exception as exc:
        failures.append(f"map check failed: {exc!r}")

    try:
        moment = datetime(2026, 1, 15, 12, tzinfo=timezone.utc)
        expected = {
            "Europe/London": timedelta(0),
            "Asia/Tokyo": timedelta(hours=9),
            "America/New_York": timedelta(hours=-5),
            "Asia/Kolkata": timedelta(hours=5, minutes=30),
        }
        observed: list[str] = []
        for zone_name, offset in expected.items():
            actual = moment.astimezone(ZoneInfo(zone_name)).utcoffset()
            observed.append(f"{zone_name}={_format_utc_offset(actual)}")
            if actual != offset:
                failures.append(f"unexpected UTC offset for {zone_name}: {actual}")
        lines.append("timezones: " + ", ".join(observed))
    except Exception as exc:
        failures.append(f"tzdata check failed: {exc!r}")

    lines.extend(f"FAIL: {failure}" for failure in failures)
    lines.append("self-check: " + ("OK" if not failures else "FAILED"))
    _emit_cli_output("\n".join(lines) + "\n")
    return 0 if not failures else 1


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    from services.paths import APP_NAME, APP_VERSION

    if "--version" in args:
        _emit_cli_output(f"{APP_NAME} {APP_VERSION}\n")
        return 0
    if "--self-check" in args:
        return _bundle_self_check()

    _set_windows_app_id()

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QApplication

    from ui.icons import app_icon
    from ui.main_window import MainWindow
    from ui.theme import app_font

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    app = QApplication([sys.argv[0], *args])
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(f"{APP_NAME} — Temporal Observatory")
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("CHRONOS")
    app.setDesktopFileName("CHRONOS")
    app.setStyle("Fusion")
    app.setFont(app_font())
    app.setWindowIcon(app_icon())

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
