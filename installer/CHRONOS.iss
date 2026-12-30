; CHRONOS - Temporal Observatory
; Inno Setup 6 installer script (per-user install, no administrator rights).
;
; Build the onedir payload first (scripts/build_release.py does both steps):
;   ISCC.exe installer\CHRONOS.iss
; Output: release\CHRONOS-Setup-1.0.0.exe
;
; Keep the version defines in sync with services\paths.py,
; packaging\chronos.spec and packaging\version_info.txt.

#define MyAppName "CHRONOS"
#define MyAppVersion "1.0.0"
#define MyAppTagline "Temporal Observatory"
#define MyAppExeName "CHRONOS.exe"
#define MyAppPublisher "CHRONOS"
#define MyAppSourceDir "..\packaging\dist\onedir\CHRONOS"
#define MyAppIcon "..\assets\icons\chronos.ico"
#define MyAppLicense "..\LICENSE"
#define MyAppReadme "README.txt"

[Setup]
; A permanent AppId keeps upgrades and uninstall entries consistent even if
; display names change. This GUID is unique to CHRONOS.
AppId={{F9BA09B6-2949-408D-BC92-7846C0BABDC5}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion} - {#MyAppTagline}
AppPublisher={#MyAppPublisher}
AppCopyright=Copyright (C) 2026 CHRONOS contributors
VersionInfoVersion=1.0.0.0
VersionInfoTextVersion=1.0.0
VersionInfoProductVersion=1.0.0.0
VersionInfoProductTextVersion=1.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} {#MyAppVersion} - {#MyAppTagline} Setup
VersionInfoOriginalFileName=CHRONOS-Setup-1.0.0.exe
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
; Per-user install into %LOCALAPPDATA%\Programs\CHRONOS: no UAC prompt and
; no administrator rights are required. Automation uses the same mode.
PrivilegesRequired=lowest
OutputDir=..\release
OutputBaseFilename=CHRONOS-Setup-{#MyAppVersion}
SetupIconFile={#MyAppIcon}
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName} {#MyAppVersion} - {#MyAppTagline}
LicenseFile={#MyAppLicense}
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
AllowNoIcons=yes
ChangesEnvironment=no
SetupLogging=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#MyAppSourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#MyAppLicense}"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#MyAppReadme}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; Comment: "{#MyAppName} - {#MyAppTagline}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\{#MyAppExeName}"; Comment: "{#MyAppName} - {#MyAppTagline}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

; The local profile in %LOCALAPPDATA%\CHRONOS (state.json, capsules) is user
; data and is deliberately preserved when CHRONOS is uninstalled.
