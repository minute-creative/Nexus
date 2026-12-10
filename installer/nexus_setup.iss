; Nexus Inno Setup Script
; Run: iscc nexus_setup.iss
; Requires: Inno Setup 6.x  https://jrsoftware.org/isinfo.php
; The PyInstaller bundle must be built first: pyinstaller nexus.spec

#define AppName      "Nexus"
#define AppVersion   "1.0.0"
#define AppPublisher "Minute Creative"
#define AppURL       "https://github.com/minute-creative/Nexus"
#define AppExeName   "Nexus.exe"
#define DistDir      "..\dist\Nexus"

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
AllowNoIcons=yes
; Compress well
Compression=lzma2/ultra64
SolidCompression=yes
; UAC: request user-level install by default (no admin needed)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=Nexus-{#AppVersion}-Setup
SetupIconFile=..\ui\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExeName}
WizardStyle=modern
DisableProgramGroupPage=yes
; Show license
LicenseFile=..\LICENSE

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon";   Description: "Create a &desktop icon";      GroupDescription: "Additional icons:"; Flags: unchecked
Name: "startupicon";   Description: "Start Nexus with &Windows";   GroupDescription: "Windows startup:"; Flags: unchecked
Name: "fileassoc";     Description: "Associate &.gguf model files with Nexus"; GroupDescription: "File associations:"; Flags: checkedonce

[Files]
; PyInstaller one-folder bundle
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}";       Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}";        Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
; .gguf file association (HKCU — no admin required)
Root: HKA; Subkey: "Software\Classes\.gguf";                        ValueType: string; ValueName: ""; ValueData: "NexusGGUF"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\NexusGGUF";                    ValueType: string; ValueName: ""; ValueData: "GGUF Model File"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\NexusGGUF\DefaultIcon";        ValueType: string; ValueName: ""; ValueData: "{app}\{#AppExeName},0"; Tasks: fileassoc
Root: HKA; Subkey: "Software\Classes\NexusGGUF\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExeName}"" --load-model ""%1"""; Tasks: fileassoc

; Start with Windows
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Nexus"; ValueData: """{app}\{#AppExeName}"" --minimized"; Tasks: startupicon

[Run]
; Launch after install
Filename: "{app}\{#AppExeName}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
; Clean up startup registry entry on uninstall
Filename: "reg.exe"; Parameters: "delete ""HKCU\Software\Microsoft\Windows\CurrentVersion\Run"" /v Nexus /f"; Flags: runhidden; RunOnceId: "RemoveStartup"
