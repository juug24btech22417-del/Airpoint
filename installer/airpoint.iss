; Airpoint installer (Inno Setup 6)
; Compile with:  iscc installer\airpoint.iss
; Expects a PyInstaller one-folder build in ..\dist\Airpoint

#define AppName "Airpoint"
#define AppVersion "1.0.0"
#define AppPublisher "Airpoint Contributors"
#define AppExeName "Airpoint.exe"

[Setup]
AppId={{8E2C7C1B-2F1E-4E9A-9C77-A1RPOINT0001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist\installer
OutputBaseFilename=Airpoint-{#AppVersion}-setup
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
; No admin rights are needed to run Airpoint; installing per-user avoids UAC.
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
UninstallDisplayIcon={app}\{#AppExeName}
LicenseFile=..\LICENSE

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Launch Airpoint at login"; GroupDescription: "Startup:"; Flags: unchecked

[Files]
Source: "..\dist\Airpoint\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Ship models inside the installer so first launch needs no network:
Source: "..\models\*.task"; DestDir: "{localappdata}\Airpoint\models"; Flags: onlyifdoesntexist skipifsourcedoesntexist
Source: "..\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs skipifsourcedoesntexist
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
    ValueName: "Airpoint"; ValueData: """{app}\{#AppExeName}"" --minimized"; \
    Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Start Airpoint"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Remove compiled Python/Qt caches but keep user settings and models by default.
Type: filesandordirs; Name: "{app}\_internal\__pycache__"

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\Airpoint');
    if MsgBox('Also delete your Airpoint settings, calibration and profile data?' + #13#10 +
              DataDir, mbConfirmation, MB_YESNO) = IDYES then
      DelTree(DataDir, True, True, True);
  end;
end;
