; Installs the app and the FL Studio plugin together.
; Build: ISCC /DVersion=1.0.0 /DPlugin="...\Beatbul.vst3" installer\setup.iss
#define Data "{localappdata}\Beatbul"

[Setup]
; Unchanged since the first release, so that every version upgrades the one before it.
AppId={{6E0C5B0B-6E0F-4B7E-9C2B-2B6A5B1D7F41}
AppName=Beatbul
AppVersion={#Version}
AppPublisher=Özgür
DefaultDirName={autopf}\Beatbul
UsePreviousAppDir=no
UsePreviousTasks=no
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Beatbul-Setup-{#Version}
SetupIconFile=..\app\ui\beatbul.ico
UninstallDisplayIcon={app}\app\ui\beatbul.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "plugin"; Description: "Install the FL Studio plugin (VST3)"
Name: "desktop"; Description: "Create a desktop shortcut"

[InstallDelete]
Type: filesandordirs; Name: "{commoncf64}\VST3\Beatbul.vst3"; Tasks: plugin
; Up to 1.1.0 the icon was here. The new path also keeps Windows from showing the old icon from its cache.
Type: files; Name: "{app}\beatbul.ico"
; Before 1.0.0 the app was called Beat İndirici.
Type: filesandordirs; Name: "{commoncf64}\VST3\Beat Indirici.vst3"
Type: filesandordirs; Name: "{autopf}\Beat Indirici"
Type: files; Name: "{autoprograms}\Beat İndirici.lnk"
Type: files; Name: "{autodesktop}\Beat İndirici.lnk"

[Files]
Source: "..\app\*.py"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\app\*.npz"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\app\requirements.txt"; DestDir: "{app}\app"; Flags: ignoreversion
Source: "..\app\ui\*"; DestDir: "{app}\app\ui"; Flags: ignoreversion
Source: "..\VERSION"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\launcher\*"; DestDir: "{app}\launcher"; Flags: ignoreversion
Source: "{#Plugin}\*"; DestDir: "{commoncf64}\VST3\Beatbul.vst3"; Flags: ignoreversion recursesubdirs; Tasks: plugin

[Icons]
Name: "{autoprograms}\Beatbul"; Filename: "{app}\launcher\start.bat"; IconFilename: "{app}\app\ui\beatbul.ico"
Name: "{autodesktop}\Beatbul"; Filename: "{app}\launcher\start.bat"; IconFilename: "{app}\app\ui\beatbul.ico"; Tasks: desktop

[Run]
Filename: "{app}\launcher\start.bat"; Description: "Open Beatbul"; Flags: runasoriginaluser postinstall nowait skipifsilent shellexec

[UninstallRun]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\launcher\allow.ps1"" -Root ""{#Data}"" -Remove"; Flags: runhidden; RunOnceId: "Allow"

[UninstallDelete]
; Settings, followed channels and the download history stay.
Type: filesandordirs; Name: "{#Data}\venv"
Type: filesandordirs; Name: "{#Data}\python"
Type: filesandordirs; Name: "{#Data}\cache"
Type: filesandordirs; Name: "{#Data}\app"
Type: filesandordirs; Name: "{#Data}\audio-cache"
Type: filesandordirs; Name: "{#Data}\plugin-browser"
Type: filesandordirs; Name: "{#Data}\youtube-session"
Type: filesandordirs; Name: "{#Data}\update-trial"
Type: files; Name: "{#Data}\uv*.exe"
Type: files; Name: "{#Data}\installed*.txt"
Type: files; Name: "{#Data}\update.*"

[Code]
{ The packages belong to the user who started the setup, not to the administrator account. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  WizardForm.StatusLabel.Caption := 'Downloading the required packages. This can take a few minutes...';
  if not ExecAsOriginalUser('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\launcher\start.ps1') + '" -InstallOnly',
      '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    SuppressibleMsgBox('The files are installed, but the required packages could not be prepared. With an internet connection and FL Studio closed, ' +
      'open Beatbul from the Start menu; it shows the reason.', mbError, MB_OK, IDOK);
  { Lets Beatbul save to the Music folder. If it fails, Beatbul still works wherever Windows does not block it. }
  if not Exec('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\launcher\allow.ps1') + '" -Root "' + ExpandConstant('{#Data}') + '"',
      '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    Log('Beatbul was not added to the allowed apps of Controlled folder access.');
end;
