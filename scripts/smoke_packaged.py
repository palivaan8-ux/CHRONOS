r"""Launch a packaged CHRONOS.exe and verify it end-to-end on Windows.

Usage:
    python scripts/smoke_packaged.py path\to\CHRONOS.exe [--label onedir]

Checks performed on the actual frozen executable:
  * ``--version`` returns exactly ``CHRONOS 1.0.0``;
  * ``--self-check`` parses every bundled SVG, checks WAV headers, map data,
    tzdata offsets and Qt plugin paths without opening a profile;
  * a normal GUI launch (isolated CHRONOS_DATA_DIR under a throw-away folder,
    cwd outside the bundle, CHRONOS_SOUND_BACKEND=dummy by default) creates a
    real visible window titled ``CHRONOS - Temporal Observatory`` and writes a
    valid seed state.json inside the isolated profile;
  * posting WM_CLOSE exits the GUI and its bootloader cleanly with code 0;
  * the real %LOCALAPPDATA%\\CHRONOS profile is not created or modified.

Exit code 0 means every assertion passed. Works for onedir, onefile and
installed copies of the executable.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from ctypes import wintypes
from pathlib import Path

WM_CLOSE = 0x0010
TH32CS_SNAPPROCESS = 0x00000002


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


def _invalid_handle() -> int:
    return wintypes.HANDLE(-1).value


def _related_pids(root_pid: int) -> set[int]:
    """Return root_pid plus all descendants (onefile has a child process)."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == _invalid_handle():
        return {root_pid}
    children: dict[int, list[int]] = {}
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
        while ok:
            children.setdefault(int(entry.th32ParentProcessID), []).append(int(entry.th32ProcessID))
            ok = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snapshot)

    related = {root_pid}
    stack = [root_pid]
    while stack:
        parent = stack.pop()
        for child in children.get(parent, []):
            if child not in related:
                related.add(child)
                stack.append(child)
    return related


def _find_windows(root_pid: int) -> list[dict[str, object]]:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL

    related = _related_pids(root_pid)
    found: list[dict[str, object]] = []

    def callback(hwnd, _lparam):
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in related and user32.IsWindowVisible(hwnd):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buffer = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buffer, length + 1)
                title = buffer.value
                if "CHRONOS" in title and "Temporal Observatory" in title:
                    rect = _RECT()
                    user32.GetWindowRect(hwnd, ctypes.byref(rect))
                    found.append(
                        {
                            "hwnd": int(hwnd or 0),
                            "pid": int(pid.value),
                            "title": title,
                            "width": int(rect.right - rect.left),
                            "height": int(rect.bottom - rect.top),
                        }
                    )
        return True

    user32.EnumWindows(enum_proc_type(callback), 0)
    return found


def _post_close(hwnd: int) -> None:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    if not user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
        raise RuntimeError(f"PostMessageW(WM_CLOSE) failed for hwnd {hwnd}")


def _real_profile_fingerprint() -> list[tuple[str, int, int]] | None:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        return None
    root = Path(local) / "CHRONOS"
    if not root.exists():
        return None
    return sorted(
        (str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns)
        for p in root.rglob("*")
        if p.is_file()
    )


def _decode(data: bytes | None) -> str:
    return (data or b"").decode("utf-8", errors="replace").replace("\r\n", "\n").strip()


def _kill_tree(pid: int) -> None:
    try:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        pass


def _poll_state(state_path: Path, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    last_error = "state.json not found"
    while time.monotonic() < deadline:
        if state_path.is_file():
            try:
                data = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return data
                last_error = "state.json is valid JSON but empty"
            except (OSError, ValueError) as exc:
                last_error = f"state.json unreadable: {exc}"
        time.sleep(0.1)
    raise AssertionError(last_error)


def smoke(exe: Path, label: str, sound_backend: str, startup_timeout: float) -> dict[str, object]:
    exe = exe.resolve()
    if not exe.is_file():
        raise AssertionError(f"executable not found: {exe}")

    real_before = _real_profile_fingerprint()
    tmp_root = Path(tempfile.mkdtemp(prefix="chronos-smoke-"))
    profile = tmp_root / "profile"
    workdir = tmp_root / "workdir"
    workdir.mkdir(parents=True, exist_ok=True)
    state_path = profile / "state.json"
    env = os.environ.copy()
    env["CHRONOS_DATA_DIR"] = str(profile)
    env["CHRONOS_REDUCED_MOTION"] = "1"
    if sound_backend != "auto":
        env["CHRONOS_SOUND_BACKEND"] = sound_backend
    else:
        env.pop("CHRONOS_SOUND_BACKEND", None)
    # Avoid accidental influence from a developer shell pointing at sources.
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    env.pop("QT_QPA_PLATFORM", None)

    print(f"[smoke] {label}: {exe}", flush=True)
    proc: subprocess.Popen[bytes] | None = None
    window: dict[str, object] | None = None
    try:
        # ---------------------------------------------------------- --version
        version_run = subprocess.run(
            [str(exe), "--version"], cwd=str(workdir), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
        )
        version_out = _decode(version_run.stdout)
        if version_run.returncode != 0 or version_out != "CHRONOS 1.0.0":
            raise AssertionError(
                f"--version mismatch: exit={version_run.returncode}, stdout={version_out!r}, "
                f"stderr={_decode(version_run.stderr)!r}"
            )
        print(f"[smoke] --version: {version_out} (exit 0)", flush=True)

        # ------------------------------------------------------- --self-check
        check_run = subprocess.run(
            [str(exe), "--self-check"], cwd=str(workdir), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90,
        )
        check_out = _decode(check_run.stdout)
        check_lines = check_out.splitlines()
        if check_run.returncode != 0 or "self-check: OK" not in check_lines:
            raise AssertionError(
                f"--self-check failed: exit={check_run.returncode}\nstdout:\n{check_out}\n"
                f"stderr:\n{_decode(check_run.stderr)}"
            )
        if "frozen: yes" not in check_lines:
            raise AssertionError("--self-check did not report frozen: yes")
        if profile.exists() and any(profile.iterdir()):
            raise AssertionError("--self-check unexpectedly wrote to the isolated profile")
        key_lines = [line for line in check_lines if line.split(":", 1)[0] in {"icons", "sounds", "maps", "timezones", "qt plugins"}]
        print(f"[smoke] --self-check: OK | " + " | ".join(key_lines), flush=True)

        # ---------------------------------------------------------- GUI launch
        started = time.monotonic()
        proc = subprocess.Popen(
            [str(exe)], cwd=str(workdir), env=env,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        deadline = started + startup_timeout
        next_notice = 10.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise AssertionError(f"GUI process exited before showing a window (code {proc.returncode})")
            windows = _find_windows(proc.pid)
            if windows:
                window = windows[0]
                break
            elapsed = time.monotonic() - started
            if elapsed >= next_notice:
                # One-file builds re-extract their runtime on each launch, which
                # can take a while on machines with real-time AV scanning.
                print(f"[smoke] still starting after {elapsed:.0f}s "
                      f"(one-file extraction may still be in progress)...", flush=True)
                next_notice += 15.0
            time.sleep(0.15)
        if window is None:
            raise AssertionError(f"no visible CHRONOS window after {startup_timeout:.0f}s")
        launch_seconds = time.monotonic() - started
        if float(window["width"]) < 800 or float(window["height"]) < 500:
            raise AssertionError(f"window geometry unexpectedly small: {window}")
        # Let the first paint, ticker and any startup save settle.
        time.sleep(1.5)
        if proc.poll() is not None:
            raise AssertionError(f"GUI exited shortly after showing its window (code {proc.returncode})")
        state = _poll_state(state_path, timeout=10.0)
        state_keys = sorted(state)
        if "world_cities" not in state or "last_page" not in state:
            raise AssertionError(f"seed state.json lacks expected keys, got {state_keys}")
        world_count = len(state.get("world_cities", []))
        if world_count < 1:
            raise AssertionError("seed state.json has an empty World Clock watchlist")
        stray = [p.name for p in tmp_root.iterdir() if p.name not in {"profile", "workdir"}]
        if stray:
            raise AssertionError(f"unexpected files beside isolated profile: {stray}")
        profile_files = sorted(p.name for p in profile.iterdir())
        print(
            f"[smoke] GUI: '{window['title']}' pid={window['pid']} "
            f"rect={window['width']}x{window['height']} shown in {launch_seconds:.2f}s",
            flush=True,
        )
        print(
            f"[smoke] state: {state_path.stat().st_size} bytes, {len(state_keys)} keys "
            f"({', '.join(state_keys)}), profile files={profile_files}",
            flush=True,
        )

        # -------------------------------------------------------- clean close
        close_started = time.monotonic()
        _post_close(int(window["hwnd"]))
        try:
            returncode = proc.wait(timeout=25.0)
        except subprocess.TimeoutExpired as exc:
            raise AssertionError("GUI did not exit within 25s after WM_CLOSE") from exc
        shutdown_seconds = time.monotonic() - close_started
        if returncode != 0:
            raise AssertionError(f"GUI exited with code {returncode} after WM_CLOSE")
        print(f"[smoke] WM_CLOSE: clean exit code 0 in {shutdown_seconds:.2f}s", flush=True)
        proc = None
    finally:
        if proc is not None and proc.poll() is None:
            related = _related_pids(proc.pid)
            _kill_tree(proc.pid)
            for related_pid in related - {proc.pid}:
                _kill_tree(related_pid)
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
        shutil.rmtree(tmp_root, ignore_errors=True)

    real_after = _real_profile_fingerprint()
    if real_after != real_before:
        raise AssertionError(
            "the real %LOCALAPPDATA%\\CHRONOS profile changed during the isolated smoke test"
        )
    state_word = "absent" if real_after is None else "present and unchanged"
    print(f"[smoke] real profile: {state_word} (never touched); isolated temp removed", flush=True)
    print(f"[smoke] {label}: OK", flush=True)
    return {"label": label, "exe": str(exe), "launch_seconds": launch_seconds, "window": window}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("exe", type=Path, help="path to the packaged CHRONOS.exe to launch")
    parser.add_argument("--label", default="packaged", help="label used in the output")
    parser.add_argument("--sound-backend", default="dummy", choices=("dummy", "auto", "qt", "winsound"))
    # One-file builds unpack ~800 files under %TEMP% on every launch. The
    # final build showed its window in about 4 seconds, but an earlier cold
    # launch took ~47 seconds while real-time AV scanned the new binary, so
    # keep a generous ceiling (one-dir launches in about a second).
    parser.add_argument("--startup-timeout", type=float, default=180.0)
    args = parser.parse_args(argv)
    if sys.platform != "win32":
        print("smoke_packaged.py only runs on Windows", file=sys.stderr)
        return 2
    try:
        smoke(args.exe, args.label, args.sound_backend, args.startup_timeout)
    except Exception as exc:
        print(f"[smoke] {args.label}: FAILED - {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
