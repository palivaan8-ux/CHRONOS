CHRONOS 1.0.0 - Temporal Observatory
====================================

A native PySide6 Windows desktop clock suite: Time Portal, World Clock,
Alarms, Timers, Stopwatch, Focus, Capsules, Weather, Ambient, Studio,
Assistant and Settings.

Requirements
------------
Windows 10 or 11, 64-bit. No Python installation is needed for the packaged
app, and no administrator rights are required for the per-user installer.

Choose a build
--------------
* CHRONOS-Setup-1.0.0.exe
    Per-user installer. Installs to %LOCALAPPDATA%\Programs\CHRONOS, adds a
    Start Menu shortcut and an uninstaller (Desktop shortcut is optional).
* CHRONOS-1.0.0-portable-windows-x64.zip
    Portable one-dir build. Extract it and run CHRONOS\CHRONOS.exe. Nothing
    is written to the registry or Start Menu; delete the folder to remove it.
* CHRONOS-1.0.0-onefile-windows-x64.exe
    Portable single executable. It unpacks its bundled runtime to a private
    temporary folder on each launch, so startup is slower than the one-dir
    build. Rename the downloaded file to CHRONOS.exe if you prefer.

Your data
---------
CHRONOS keeps its runtime state on this PC at:
    %LOCALAPPDATA%\CHRONOS\state.json
Set CHRONOS_DATA_DIR to use a different folder. No account or network
connection is required for normal use. Optional weather sync contacts
Open-Meteo only after you press its sync button. The assistant is a
deterministic, private on-device intent engine, not a cloud LLM. Time
Capsules are time-locked local plaintext, not encrypted. Alarms, timers and
focus chimes ring only while CHRONOS is open. Uninstalling preserves your
local profile and capsules on purpose.

Unsigned build
--------------
This release is not code-signed. Windows SmartScreen or similar prompts may
warn about an unknown publisher; verify the SHA-256 checksums in
SHA256SUMS.txt before running a downloaded copy.

Version check
-------------
    CHRONOS.exe --version
prints:
    CHRONOS 1.0.0

License
-------
MIT License. See LICENSE in the project sources or the installation folder.
