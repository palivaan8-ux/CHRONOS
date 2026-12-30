# CHRONOS v1.0.0 — Temporal Observatory

**A native Python + PySide6 Windows desktop clock suite: twelve connected modules for time, rhythm, atmosphere, memory and focus.**

CHRONOS is built entirely with native Qt widgets, Qt Style Sheets (QSS) and `QPainter` vector illustrations. There is no HTML, CSS, JavaScript, Electron or embedded web view in the application. Midnight and Porcelain themes, hand-painted Holo clock faces, a live daylight world map, ambient scenes and an observatory-style Time Portal are all drawn directly by Qt.

> **Status:** v1.0.0 source release plus Windows x64 builds. The executables are **not code-signed** and are not published to any store. No ratings, reviews, downloads or engagement figures are claimed.

---

## Highlights

- **Twelve complete modules** reachable from one fast sidebar / keyboard-driven shell.
- **Midnight, Porcelain and Follow Windows** appearance modes; switching recolours the live window rather than restarting it.
- **Local-first state** in a human-readable JSON profile with atomic writes and corrupt-file quarantine.
- **Honest boundaries** disclosed in the UI and here: foreground-only ringing, plaintext time capsules, deterministic on-device assistant, user-triggered weather sync, unsigned binaries.
- **Reproducible quality evidence**: 103 automated tests, 24 retained native screenshots, packaged-executable smoke harnesses and recorded SHA-256 hashes.

---

## The twelve modules

| # | Module | What it does |
|---|--------|--------------|
| 01 | **Time Portal** | The observatory home. Live clock, greeting, date and time zone, quick actions, and at-a-glance summaries that jump straight into Alarms, Timers, Focus, Weather, World Clock, Capsules or Studio. |
| 02 | **World Clock** | A watchlist of up to 12 cities chosen from a built-in offline atlas of 177 cities with IANA time zones. A custom-painted Natural Earth map shows city pins and live daylight; cards show local time and day context. **Time Lens** previews the world at another offset without changing the real clock. Dense clusters get collision-aware labels with leader lines. |
| 03 | **Alarms** | One-time or repeating weekday alarms with custom labels, sound choice, enable/disable, edit, delete and snooze. A full-screen alert overlay lets you snooze or dismiss. **Alarms ring only while CHRONOS is open and awake.** |
| 04 | **Timers** | Multiple concurrent countdown timers with progress, pause/resume, restart, dismiss, edit and delete. First launch seeds 1, 3, 5 and 10 minute presets. Finishing timers raise an alert and can be restarted; running timers reload idle after a restart. |
| 05 | **Stopwatch** | High-resolution elapsed timing with laps, best/worst lap highlighting and keyboard control. Lives in memory for the current session. |
| 06 | **Smart Focus** | Deep-work countdown from **30 to 240 minutes** with an intention line. On completion it automatically starts a short or long recovery break (or the next focus period when breaks are skipped). **Skip breaks** is explicit and off by default; saving defaults affects future periods and automatic breaks, never the active countdown. Optional focus chime and Soft rain / Brown noise ambience; a seven-day focus chart and local session history. |
| 07 | **Time Capsules** | Write a letter to your future self, choose an unlock moment and seal it. Sealed capsules count down; a capsule can only be unsealed once its unlock moment arrives, and the message is shown in full when opened. **Time Capsules are time-locked local plaintext, not encrypted.** |
| 08 | **Weather Clock** | A manual **Atmosphere Studio** first: stage condition, temperature, location and readings, then apply them as your own weather scene. Optional **Open-Meteo sync** runs only when you press the sync action, using the city you chose. Failed or malformed live responses are rejected atomically so the previous atmosphere stays intact. Temperature units convert every reading and persist. |
| 09 | **Ambient Clock** | Six painted scenes with a live clock, optional Soft rain or Brown noise sound, a breathing pacer and a sleep timer. Ambient audio and sleep-timer expiry respect an active Focus sesion's own ambience choice instead of overwriting it. |
| 10 | **Clock Studio** | A custom QPainter **Holo clock** atelier with five faces (Orbital, Aurum, Celestial, Minimal, Roman), curated palettes, typography, glow and display options. Save up to 12 named presets, apply, overwrite or delete them, and restore defaults without losing saved presets. |
| 11 | **Intelligence (Assistant)** | A **deterministic, private on-device intent engine — not a cloud LLM.** It maps supported plain-language requests to real local actions: set/cancel alarms, add/start timers, start Focus, query or change weather, add a World Clock city, and more. Conversation history persists locally; invalid requests return the service's guidance. |
| 12 | **Settings** | Appearance cards for Midnight / Porcelain / Follow Windows, Focus defaults and Skip breaks staging, plain-language transparency notices, storage path and profile tools, clipboard/folder actions, and version/disclosure details including the unsigned build notice. |

### Keyboard and desktop integration

- `Ctrl+1` … `Ctrl+9` jump to the first nine modules; `Ctrl+Shift+S` opens Clock Studio, `Ctrl+Shift+I` opens Intelligence, `Ctrl+,` opens Settings.
- Frameless window with native hit-testing for drag, resize, snap and caption buttons; Windows taskbar identity `CHRONOS.TemporalObservatory.Desktop.1`.
- Reduced-motion environment support (`CHRONOS_REDUCED_MOTION=1`) used by screenshots and tests.

---

## Screenshots

All retained images are **1440 × 900 opaque grabs of the real native `MainWindow`** rendered with Qt's `windows` platform plugin. They are captured by `scripts/capture_screenshots.py` in isolated temporary profiles with dummy audio, reduced motion and deterministic staged content. No screenshot comes from a mock-up or a browser.

**Time Portal — Midnight and Porcelain**

![Time Portal in Midnight](docs/screenshots/dark/01_time_portal.png)
![Time Portal in Porcelain](docs/screenshots/light/01_time_portal.png)

| Page | Midnight | Porcelain |
|------|----------|-----------|
| 01 Time Portal | [PNG](docs/screenshots/dark/01_time_portal.png) | [PNG](docs/screenshots/light/01_time_portal.png) |
| 02 World Clock | [PNG](docs/screenshots/dark/02_world_clock.png) | [PNG](docs/screenshots/light/02_world_clock.png) |
| 03 Alarm System | [PNG](docs/screenshots/dark/03_alarm_system.png) | [PNG](docs/screenshots/light/03_alarm_system.png) |
| 04 Timers | [PNG](docs/screenshots/dark/04_timers.png) | [PNG](docs/screenshots/light/04_timers.png) |
| 05 Stopwatch | [PNG](docs/screenshots/dark/05_stopwatch.png) | [PNG](docs/screenshots/light/05_stopwatch.png) |
| 06 Focus Sessions | [PNG](docs/screenshots/dark/06_focus_sessions.png) | [PNG](docs/screenshots/light/06_focus_sessions.png) |
| 07 Time Capsule | [PNG](docs/screenshots/dark/07_time_capsule.png) | [PNG](docs/screenshots/light/07_time_capsule.png) |
| 08 Weather Clock | [PNG](docs/screenshots/dark/08_weather_clock.png) | [PNG](docs/screenshots/light/08_weather_clock.png) |
| 09 Ambient Clock | [PNG](docs/screenshots/dark/09_ambient_clock.png) | [PNG](docs/screenshots/light/09_ambient_clock.png) |
| 10 Clock Studio | [PNG](docs/screenshots/dark/10_clock_studio.png) | [PNG](docs/screenshots/light/10_clock_studio.png) |
| 11 Intelligence | [PNG](docs/screenshots/dark/11_intelligence.png) | [PNG](docs/screenshots/light/11_intelligence.png) |
| 12 Settings | [PNG](docs/screenshots/dark/12_settings.png) | [PNG](docs/screenshots/light/12_settings.png) |

The Settings screenshots deliberately show the throw-away capture profile path and an `ISOLATED PROFILE` indicator; that is isolation evidence, not the profile used by an installed copy.

---

## Privacy, data and honest limitations

### Where your data lives

CHRONOS stores runtime state in:

```text
%LOCALAPPDATA%\CHRONOS\state.json
```

Set the `CHRONOS_DATA_DIR` environment variable to relocate the whole profile (used by tests, captures and smoke runs). The legacy `WINDOWSCLOCK_DATA_DIR` is intentionally ignored, so CHRONOS and WindowsClock never share state.

- `state.json` is pretty-printed UTF-8 JSON written atomically via a temporary file and `os.replace`.
- If the file is corrupt or not a JSON object, CHRONOS quarantines it as `state.json.corrupt-<timestamp>` and starts from defaults instead of crashing. A failed save is reported in the UI rather than raising.
- The profile contains no encryption keys and is not a secure vault.

### Network use

- Normal use is offline. There is no telemetry, analytics, advertising, account system, cloud sync or update pinger.
- **Weather:** the manual Atmosphere Studio is the default. Network access happens only when you explicitly trigger Open-Meteo sync; the app then calls the Open-Meteo geocoding and forecast HTTPS endpoints for your chosen city using Python's standard-library `urllib`. No API key is embedded. If the request fails validation, the previous weather atmosphere is preserved.
- The Assistant performs no network calls and uses no language model.

### Foreground-only ringing and reminders

- **Alarms, timers and focus chimes ring only while CHRONOS is open.** There is no Windows service, Task Scheduler job, toast notifier or background daemon. Closing the app silences pending alerts; keep CHRONOS open and the machine awake if you rely on a reminder.
- Running timers reset to idle when the app restarts; the Stopwatch is session-only. Alarms, timer definitions, settings, history and saved content persist.

### Time Capsules are not encrypted

Capsules are **time-locked local plaintext**. Sealing stores the message in `state.json` and the UI withholds it until the unlock moment. Anyone with file access, a text editor or a backup can read or alter it. Do not store passwords, recovery codes, financial data or other secrets in a capsule.

### Assistant boundaries

- Labelled in the UI as a deterministic, private on-device intent engine.
- Understands a documented range of commands and suggestions; when a request is outside its rules or invalid for a service, it says so rather than inventing a result.
- It is not a general conversational model, does not generate essays or images and does not learn a user profile beyond stored local conversation history.

### Weather boundaries

- Manual weather is an atmosphere studio for how you want the clock to feel; it is not a measurement unless you choose to apply it as such.
- Live Open-Meteo data depends on internet access and a third-party service; it may be delayed, approximate or unavailable. The app never silently substitutes fabricated live readings.
- Significant Weather/Ambient/Focus/Studio schedules depend on the machine remaining awake; CHRONOS does not change Windows power settings.

### Unsigned build and distribution

- **This build is not code-signed.** `Get-AuthenticodeSignature` reports `NotSigned` for the executables and installer. Windows SmartScreen or other security prompts may warn about an unknown publisher. That is expected.
- SHA-256 hashes are provided in [`SHA256SUMS.txt`](SHA256SUMS.txt) and [`release/SHA256SUMS.txt`](release/SHA256SUMS.txt). Verify a download before running it.
- There are no invented ratings, star counts, user numbers, awards or endorsements for CHRONOS. It is not published to the Microsoft Store, winget or any package index by this project.
- Microsoft Windows Clock is a usability and design reference only; CHRONOS is an independent codebase with no Microsoft affiliation and does not modify or read WindowsClock's folder or profile.

### One-file startup trade-off

The setup and portable ZIP are the recommended downloads: they start in about a second on the build machine (the final portable ZIP smoke run showed its window in 0.99 s, and the installed app in 1.14–1.30 s). The single-file `CHRONOS-1.0.0-onefile-windows-x64.exe` unpacks its 795-entry runtime (about 151 MB on disk) to a private `%TEMP%\_MEI*` folder on every launch, so it is slower and uses extra temporary disk space while running.

On this build machine the final one-file smoke run passed and showed its window **4.07 s** after launch. An earlier iteration took about **47 s** on a cold launch while real-time antivirus scanning was inspecting the freshly written binary, so startup can vary substantially with security software and disk speed. The one-dir builds remain the better day-to-day choice.

### Platform

- Windows 10/11 x64 for the packaged builds. Built and verified on Windows 11 x64 (10.0.28000), Python 3.15.2, PySide6 6.12.1, PyInstaller 6.22.3, Inno Setup 6.7.
- Source mode is pure Python and Qt; non-Windows behavior is not a packaged target for this release.
- DPI scaling is passed through to Qt; the screenshots above were captured at 1440 × 900.

---

## Run from source

Use the project virtual environment used for the release, or create your own (the build script checks Python ≥ 3.11):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe main.py
```

`requirements.txt` pins `PySide6==6.12.1` and `tzdata>=2025.2`; `requirements-build.txt` adds `pyinstaller==6.22.3` and `Pillow==13.0.0` for packaging and icon/screenshot tooling.

Useful entry points:

```powershell
python main.py --version       # CHRONOS 1.0.0
python main.py --self-check    # verify assets, Qt plugins, tzdata, map and sounds without opening a window
python main.py                 # open the desktop app
```

`--self-check` is a read-only bundle diagnostic: it constructs no `Storage` or window and never creates a profile.

---

## Tests and verification

The suite uses Python's built-in `unittest`; it never touches the network, the WindowsClock files or the real CHRONOS profile.

```powershell
python -X utf8 -m unittest tests.test_services -v   # 57 service tests
python -X utf8 -m unittest tests.test_gui -v        # 46 GUI tests (real MainWindow, isolated profile)
python -X utf8 -m compileall -q main.py services ui tests scripts
```

- **Service tests (57):** JSON storage and corruption recovery, 177-city atlas/zone math, alarms/snooze/repeat schedules, timers, stopwatch, Focus defaults/automatic breaks/skip-breaks/history, capsules and time locks, manual/live weather validation and mapping, Studio presets, Ambient settings/sleep timer, sound backend, and assistant intents.
- **GUI tests (46):** every page constructed and navigated in the real `MainWindow`; live theme recolouring; frameless window hit-testing; portal stats; World Clock search/add/remove/Lens and dense-map label collision avoidance; alarm/timer overlays; Focus flow; capsule sealing/unsealing; manual and gated live weather; Ambient/Focus coexistence; Studio preset repopulation; Assistant actions driving real services; Settings staging and disclosure checks.
- All GUI tests run with temporary `CHRONOS_DATA_DIR` profiles, fake clocks, the dummy sound backend and a gated in-process weather fetcher.

Retained logs from the final test pass and release checks are listed in [`CHRONOS_DEVELOPMENT_REPORT.txt`](CHRONOS_DEVELOPMENT_REPORT.txt).

---

## Windows builds and release artifacts

Build everything with the project environment and Inno Setup 6:

```powershell
.\.venv\Scripts\python.exe scripts\build_release.py
```

The script checks version consistency across `services/paths.py`, `packaging/version_info.txt`, `packaging/chronos.spec` and `installer/CHRONOS.iss`, then:

1. Runs PyInstaller for **onedir** and **onefile** using `packaging/chronos.spec` (windowed executable, embedded icon and PE version resource, x64).
2. Bundles the complete `assets/` tree (52 icon files, 8 WAV sounds, Natural Earth GeoJSON), `tzdata`, PySide6 / Qt plugins (platforms, imageformats, iconengines, multimedia, TLS) and all Python services/UI modules. Qt's unused example translations are filtered out; UPX is disabled to avoid AV false positives.
3. Verifies the onedir payload counts and writes the portable ZIP and single-file EXE to `release/`.
4. Compiles `installer/CHRONOS.iss` with Inno Setup 6 (set `CHRONOS_ISCC` if `ISCC.exe` is not in the standard location).
5. Writes `release/SHA256SUMS.txt` and a root `SHA256SUMS.txt` whose paths are relative to the repository root.

Build logs are kept under `packaging/build/logs/`; raw outputs under `packaging/dist/`.

### Release files

| File | Kind | Notes |
|------|------|-------|
| [`release/CHRONOS-Setup-1.0.0.exe`](release/CHRONOS-Setup-1.0.0.exe) | Inno Setup installer | Per-user install to `%LOCALAPPDATA%\Programs\CHRONOS`; no admin rights; Start Menu shortcut; optional Desktop shortcut (unchecked by default); uninstaller. **Not code-signed.** |
| [`release/CHRONOS-1.0.0-portable-windows-x64.zip`](release/CHRONOS-1.0.0-portable-windows-x64.zip) | Portable onedir | Extract and run `CHRONOS\CHRONOS.exe`. Recommended portable build. |
| [`release/CHRONOS-1.0.0-onefile-windows-x64.exe`](release/CHRONOS-1.0.0-onefile-windows-x64.exe) | Portable onefile | Single executable; unpacks to `%TEMP%\_MEI*` on every launch (slower startup; see above). |
| [`release/README.txt`](release/README.txt) | Quick start | Also installed alongside the app. |

The installer preserves `%LOCALAPPDATA%\CHRONOS` user data on uninstall on purpose. See [`CHRONOS_DEVELOPMENT_REPORT.txt`](CHRONOS_DEVELOPMENT_REPORT.txt) for exact sizes, SHA-256 digests, signature status, install/uninstall verification and smoke-test timings.

### Verify a packaged executable

```powershell
# Version and self-check (read-only, no profile created)
.\release\CHRONOS-1.0.0-onefile-windows-x64.exe --version
# or, for the extracted portable build:
.\CHRONOS\CHRONOS.exe --version

# Full isolated GUI smoke: version, self-check, real window, WM_CLOSE, clean exit
python scripts\smoke_packaged.py packaging\dist\onedir\CHRONOS\CHRONOS.exe --label onedir
python scripts\smoke_packaged.py packaging\dist\onefile\CHRONOS.exe --label onefile --startup-timeout 180

# Integrity
Get-FileHash .\release\* -Algorithm SHA256
Get-AuthenticodeSignature .\release\CHRONOS-Setup-1.0.0.exe   # NotSigned
```

`smoke_packaged.py` launches the executable with a throw-away `CHRONOS_DATA_DIR` and `CHRONOS_SOUND_BACKEND=dummy` (or `--sound-backend auto` to exercise Qt Multimedia), a working directory outside the bundle, finds the visible CHRONOS window through Win32, waits for the seeded `state.json`, closes the window with `WM_CLOSE` and checks exit code 0. It also fingerprints the real `%LOCALAPPDATA%\CHRONOS` before and after to prove isolation.

---

## Version control

CHRONOS is tracked in Git on branch `main` and published as a separate public repository at [github.com/palivaan8-ux/CHRONOS](https://github.com/palivaan8-ux/CHRONOS). The source, tests, scripts, assets, screenshots, documentation and release artifacts are all committed and pushed. Python caches and the reproducible PyInstaller work folders (`packaging/build/` and `packaging/dist/`) are excluded through `.gitignore`. The separate WindowsClock repository remains untouched.

---

## Project layout

```text
CHRONOS/
├─ main.py                         app entry, --version, --self-check
├─ services/                       pure Python domain layer (storage, time, alarms, timers, stopwatch,
│                                  focus, capsules, weather, studio, ambient, assistant, sound, paths)
├─ ui/                             native PySide6 shell, theme, widgets, icons, Holo clocks
│  └─ pages/                       twelve module pages
├─ assets/
│  ├─ icons/                       48 SVG icons + 2 PNG brand marks + 2 ICO files
│  ├─ sounds/                      8 original WAV sounds
│  └─ maps/                        Natural Earth 110m land GeoJSON
├─ tests/                          test_services.py (57), test_gui.py (46)
├─ scripts/
│  ├─ capture_screenshots.py       native staged capture harness (24 PNGs)
│  ├─ generate_app_icon.py         brand / app icon generator
│  ├─ build_release.py             PyInstaller + ZIP + Inno + SHA-256 pipeline
│  └─ smoke_packaged.py            isolated frozen-executable verifier
├─ packaging/
│  ├─ chronos.spec                 PyInstaller onedir/onefile spec
│  ├─ version_info.txt             Windows PE version resource
│  ├─ build/                       logs and intermediate work folders
│  └─ dist/                        raw CHRONOS.exe outputs
├─ installer/
│  ├─ CHRONOS.iss                  Inno Setup 6 script
│  └─ README.txt                   quick start installed/copied with release
├─ release/                        staged release artifacts + SHA256SUMS.txt
├─ docs/screenshots/{dark,light}/  24 retained screenshots
├─ README.md
├─ CHRONOS_DEVELOPMENT_REPORT.txt
├─ SHA256SUMS.txt                  hashes of release/ artifacts (paths from repo root)
├─ LICENSE                         MIT License
├─ requirements.txt
└─ requirements-build.txt
```

---

## License

MIT License — see [`LICENSE`](LICENSE). Third-party components keep their own licenses: PySide6 / Qt (LGPLv3), `tzdata` (Apache-2.0), Natural Earth land data (public domain), and PyInstaller / Pillow as build-time tools.
