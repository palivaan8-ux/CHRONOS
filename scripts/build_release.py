"""Build, stage and hash the Windows release artifacts for CHRONOS 1.0.0.

Usage (from the project root, with the project virtual environment):
    python scripts/build_release.py

The script performs the complete deterministic pipeline:
  1. confirm build metadata versions agree with services/paths.py;
  2. run PyInstaller for the onedir portable build and the onefile build,
     each with its own clean work/dist folder;
  3. verify the bundled assets and Qt/tzdata runtime inside the onedir build;
  4. zip the portable onedir folder, copy the onefile exe into release/;
  5. compile installer/CHRONOS.iss with Inno Setup 6 (ISCC);
  6. write release/SHA256SUMS.txt and a root SHA256SUMS.txt that points at
     release/ (paths relative to the project root).

No GUI process is started here, so the real %LOCALAPPDATA%\\CHRONOS profile is
never touched.  Tests and launch smoke checks are separate scripts.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGING = ROOT / "packaging"
DIST = PACKAGING / "dist"
BUILD = PACKAGING / "build"
LOGS = BUILD / "logs"
RELEASE = ROOT / "release"
ASSETS = ROOT / "assets"
EXPECTED_ICONS = 52
EXPECTED_SOUNDS = 8
EXPECTED_MAPS = 1

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.paths import APP_NAME, APP_VERSION  # noqa: E402

PORTABLE_ZIP = f"{APP_NAME}-{APP_VERSION}-portable-windows-x64.zip"
ONEFILE_EXE = f"{APP_NAME}-{APP_VERSION}-onefile-windows-x64.exe"
SETUP_EXE = f"{APP_NAME}-Setup-{APP_VERSION}.exe"
RELEASE_README = "README.txt"


class BuildError(RuntimeError):
    pass


def _env_with_variant(variant: str) -> dict[str, str]:
    env = os.environ.copy()
    env["CHRONOS_BUILD_VARIANT"] = variant
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def check_versions() -> str:
    """Fail fast if the version was bumped in only one packaging input."""
    version = APP_VERSION
    numeric = tuple(int(part) for part in version.split("."))
    if len(numeric) != 3:
        raise BuildError(f"APP_VERSION must be MAJOR.MINOR.PATCH, got {version!r}")

    version_info = (PACKAGING / "version_info.txt").read_text(encoding="utf-8")
    for expected in (f"filevers={numeric + (0,)}", f"prodvers={numeric + (0,)}",
                     f"'FileVersion', '{version}'", f"'ProductVersion', '{version}'"):
        if expected not in version_info:
            raise BuildError(f"packaging/version_info.txt is missing {expected}")

    installer = (ROOT / "installer" / "CHRONOS.iss").read_text(encoding="utf-8")
    define = re.search(r'#define MyAppVersion "([^"]+)"', installer)
    if not define or define.group(1) != version:
        raise BuildError("installer/CHRONOS.iss MyAppVersion does not match services/paths.py")
    if f"VersionInfoVersion={'.'.join(str(n) for n in numeric)}.0" not in installer:
        raise BuildError("installer/CHRONOS.iss VersionInfoVersion does not match APP_VERSION")
    if f"OutputBaseFilename={APP_NAME}-Setup-{{#MyAppVersion}}" not in installer:
        raise BuildError("installer/CHRONOS.iss output filename pattern is unexpected")

    spec = (PACKAGING / "chronos.spec").read_text(encoding="utf-8")
    if "from services.paths import APP_NAME, APP_VERSION" not in spec:
        raise BuildError("packaging/chronos.spec no longer reads the shared version")
    return version


def run_logged(label: str, cmd: list[str], log_path: Path, env: dict[str, str] | None = None) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    print(f"[build] {label}: {' '.join(cmd)}", flush=True)
    proc = subprocess.run(
        cmd,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log_path.write_text(proc.stdout, encoding="utf-8")
    elapsed = time.monotonic() - started
    lines = proc.stdout.splitlines()
    if proc.returncode != 0:
        print("\n".join(lines[-60:]), file=sys.stderr)
        raise BuildError(f"{label} failed with exit code {proc.returncode}; see {log_path}")
    notable = [line for line in lines if re.search(r"\b(WARNING|ERROR)\b", line)]
    print(f"[build] {label}: ok in {elapsed:.1f}s, log {log_path.relative_to(ROOT)} "
          f"({len(lines)} lines, {len(notable)} warning/error lines)", flush=True)
    for line in notable[:12]:
        print("        " + line.strip()[:220])


def build_pyinstaller(variant: str) -> Path:
    dist_path = DIST / variant
    work_path = BUILD / variant
    cmd = [
        sys.executable, "-X", "utf8", "-m", "PyInstaller",
        "--noconfirm", "--clean", "--log-level=WARN",
        "--distpath", str(dist_path),
        "--workpath", str(work_path),
        str(PACKAGING / "chronos.spec"),
    ]
    run_logged(f"pyinstaller {variant}", cmd, LOGS / f"pyinstaller-{variant}.log", _env_with_variant(variant))
    if variant == "onedir":
        payload = dist_path / APP_NAME
        if not (payload / f"{APP_NAME}.exe").is_file():
            raise BuildError(f"missing onedir exe: {payload / (APP_NAME + '.exe')}")
        return payload
    exe = dist_path / f"{APP_NAME}.exe"
    if not exe.is_file():
        raise BuildError(f"missing onefile exe: {exe}")
    return exe


def verify_onedir_payload(payload: Path) -> tuple[int, int, int, int]:
    internal = payload / "_internal"
    if not internal.is_dir():
        raise BuildError(f"expected PyInstaller 6 _internal directory in {payload}")
    icons = list((internal / "assets" / "icons").glob("*"))
    sounds = list((internal / "assets" / "sounds").glob("*.wav"))
    maps = list((internal / "assets" / "maps").glob("*.geojson"))
    if (len(icons), len(sounds), len(maps)) != (EXPECTED_ICONS, EXPECTED_SOUNDS, EXPECTED_MAPS):
        raise BuildError(
            "unexpected bundled assets: "
            f"{len(icons)} icons, {len(sounds)} sounds, {len(maps)} maps"
        )
    tz_root = internal / "tzdata" / "zoneinfo"
    if not (tz_root / "Europe" / "London").is_file() or not (tz_root / "Asia" / "Tokyo").is_file():
        raise BuildError("tzdata zoneinfo database is missing from the bundle")
    qt_plugins = list(internal.rglob("platforms/qwindows.dll"))
    if not qt_plugins:
        raise BuildError("Qt windows platform plugin (qwindows.dll) is missing")
    files = sum(1 for p in payload.rglob("*") if p.is_file())
    return len(icons), len(sounds), len(maps), files


def make_portable_zip(payload: Path, zip_path: Path) -> None:
    if zip_path.exists():
        zip_path.unlink()
    started = time.monotonic()
    files = sorted(p for p in payload.rglob("*") if p.is_file())
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
        for path in files:
            arcname = f"{APP_NAME}/{path.relative_to(payload).as_posix()}"
            archive.write(path, arcname)
    print(f"[build] portable zip: {len(files)} files in {time.monotonic() - started:.1f}s, "
          f"{zip_path.stat().st_size:,} bytes", flush=True)


def find_iscc() -> Path:
    candidates: list[Path] = []
    override = os.environ.get("CHRONOS_ISCC") or os.environ.get("ISCC")
    if override:
        candidates.append(Path(override))
    found = shutil.which("ISCC")
    if found:
        candidates.append(Path(found))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Programs" / "Inno Setup 6" / "ISCC.exe")
    candidates += [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise BuildError("Inno Setup 6 (ISCC.exe) not found; set CHRONOS_ISCC to its full path")


def build_installer() -> None:
    iscc = find_iscc()
    run_logged(
        "inno setup",
        [str(iscc), "/Qp", str(ROOT / "installer" / "CHRONOS.iss")],
        LOGS / "inno-setup.log",
    )
    setup = RELEASE / SETUP_EXE
    if not setup.is_file() or setup.stat().st_size < 1_000_000:
        raise BuildError(f"installer was not produced correctly: {setup}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums() -> list[tuple[str, int, str]]:
    entries: list[tuple[str, int, str]] = []
    for path in sorted(RELEASE.iterdir()):
        if not path.is_file() or path.name == "SHA256SUMS.txt":
            continue
        entries.append((path.name, path.stat().st_size, sha256_file(path)))
    release_lines = [f"{digest}  {name}" for name, _size, digest in entries]
    (RELEASE / "SHA256SUMS.txt").write_text("\n".join(release_lines) + "\n", encoding="ascii", newline="\n")
    root_lines = [f"{digest}  release/{name}" for name, _size, digest in entries]
    (ROOT / "SHA256SUMS.txt").write_text("\n".join(root_lines) + "\n", encoding="ascii", newline="\n")
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep-release", action="store_true", help="do not wipe release/ first (checksums are still regenerated)")
    parser.add_argument("--skip-installer", action="store_true", help="skip Inno Setup for a faster packaging iteration")
    parser.add_argument("--zip-only", action="store_true", help="reuse packaging/dist and only zip/copy/install/hash")
    args = parser.parse_args(argv)

    if not getattr(sys, "frozen", False) and sys.version_info < (3, 11):
        raise BuildError("build with the project's Python 3.11+ virtual environment")

    version = check_versions()
    print(f"[build] {APP_NAME} {version} (Python {sys.version.split()[0]})", flush=True)

    if not args.zip_only:
        # A full rebuild always starts from clean build/dist folders. release/
        # is kept until the new artifacts are ready when --keep-release is set.
        for folder in (BUILD, DIST):
            if folder.exists():
                shutil.rmtree(folder)
        BUILD.mkdir(parents=True, exist_ok=True)
        LOGS.mkdir(parents=True, exist_ok=True)

        onedir_payload = build_pyinstaller("onedir")
        icons, sounds, maps, files = verify_onedir_payload(onedir_payload)
        print(f"[build] onedir payload verified: {icons} icons, {sounds} wav sounds, "
              f"{maps} map, {files} files total", flush=True)
        onefile_exe = build_pyinstaller("onefile")
    else:
        onedir_payload = DIST / "onedir" / APP_NAME
        onefile_exe = DIST / "onefile" / f"{APP_NAME}.exe"
        if not (onedir_payload / f"{APP_NAME}.exe").is_file() or not onefile_exe.is_file():
            raise BuildError("--zip-only requires existing builds under packaging/dist")

    if not args.keep_release and not args.zip_only and RELEASE.exists():
        shutil.rmtree(RELEASE)
    RELEASE.mkdir(parents=True, exist_ok=True)

    # Stage release copies from the freshly built payloads.
    make_portable_zip(onedir_payload, RELEASE / PORTABLE_ZIP)
    shutil.copy2(onefile_exe, RELEASE / ONEFILE_EXE)
    shutil.copy2(ROOT / "installer" / "README.txt", RELEASE / RELEASE_README)

    if not args.skip_installer:
        build_installer()

    entries = write_checksums()
    print("\n[build] release artifacts:")
    for name, size, digest in entries:
        print(f"  {name:52s} {size:>12,d} bytes  {digest}")
    print(f"  checksums: {(RELEASE / 'SHA256SUMS.txt').relative_to(ROOT)} and {Path('SHA256SUMS.txt')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BuildError as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
