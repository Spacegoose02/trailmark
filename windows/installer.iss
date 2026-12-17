; Trailmark Windows installer (Inno Setup 6.3+ or 7). Built by .github/workflows/windows-exe.yml:
;   iscc /DAppVersion=0.4.1 installer.iss     (after PyInstaller has built dist\Trailmark\)
; Installs for the current user into %LOCALAPPDATA%\Programs\Trailmark with no admin rights. The first page
; offers "Install for all users" instead, which goes to Program Files and asks for admin.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{8F1C3E2A-5B7D-4E9A-9C21-7A3D5E6F1B42}
AppName=Trailmark
AppVersion={#AppVersion}
AppVerName=Trailmark {#AppVersion}
AppPublisher=Trailmark
AppPublisherURL=https://github.com/Spacegoose02/trailmark
AppSupportURL=https://github.com/Spacegoose02/trailmark/blob/main/docs/troubleshooting.md
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\Trailmark
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=dist
OutputBaseFilename=TrailmarkSetup
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Trailmark.exe
UninstallDisplayName=Trailmark
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "startup"; Description: "Start Trailmark when I sign in to Windows"; GroupDescription: "Extras:"
Name: "desktopicon"; Description: "Add a desktop shortcut"; GroupDescription: "Extras:"; Flags: unchecked

[InstallDelete]
; Clear the previous version's libraries so an update never mixes old and new files.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "dist\Trailmark\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Trailmark"; Filename: "{app}\Trailmark.exe"; Comment: "Record a task as a step-by-step guide"
Name: "{autodesktop}\Trailmark"; Filename: "{app}\Trailmark.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Trailmark"; \
  ValueData: """{app}\Trailmark.exe"""; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\Trailmark.exe"; Description: "Start Trailmark now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/im Trailmark.exe /f"; Flags: runhidden; RunOnceId: "StopTrailmark"
; Settings and sign-in (%APPDATA%\Trailmark) are kept, so reinstalling doesn't sign you out.
