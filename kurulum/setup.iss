; Uygulamayı ve FL Studio eklentisini birlikte kurar.
; Derleme: ISCC /DSurum=0.5.0 /DVst="...\Beat Indirici.vst3" kurulum\setup.iss
[Setup]
AppId={{6E0C5B0B-6E0F-4B7E-9C2B-2B6A5B1D7F41}
AppName=Beat İndirici
AppVersion={#Surum}
AppPublisher=Özgür
DefaultDirName={autopf}\Beat Indirici
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\cikti
OutputBaseFilename=BeatIndirici-Setup-{#Surum}
SetupIconFile=beat.ico
UninstallDisplayIcon={app}\beat.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "tr"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "vst"; Description: "FL Studio eklentisini kur (VST3)"
Name: "masaustu"; Description: "Masaüstüne kısayol koy"

[InstallDelete]
Type: filesandordirs; Name: "{commoncf64}\VST3\Beat Indirici.vst3"; Tasks: vst

[Files]
Source: "..\*.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\ui\*"; DestDir: "{app}\ui"; Flags: ignoreversion
Source: "..\Baslat.bat"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\baslat.ps1"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "beat.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Vst}\*"; DestDir: "{commoncf64}\VST3\Beat Indirici.vst3"; Flags: ignoreversion recursesubdirs; Tasks: vst

[Icons]
Name: "{autoprograms}\Beat İndirici"; Filename: "{app}\Baslat.bat"; IconFilename: "{app}\beat.ico"
Name: "{autodesktop}\Beat İndirici"; Filename: "{app}\Baslat.bat"; IconFilename: "{app}\beat.ico"; Tasks: masaustu

[Run]
Filename: "{app}\Baslat.bat"; Description: "Beat İndirici'yi aç"; Flags: runasoriginaluser postinstall nowait skipifsilent shellexec

[InstallDelete]
Type: files; Name: "{app}\dinle.py"
Type: files; Name: "{app}\senkron.py"
Type: files; Name: "{localappdata}\BeatIndirici\uygulama\senkron.py"

[UninstallDelete]
; Ayarlar ve takip edilen kanallar kalır.
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\venv"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\python"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\cache"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\uygulama"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\eklenti-tarayici"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\youtube-oturum"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\ses-onbellek"
Type: filesandordirs; Name: "{localappdata}\BeatIndirici\hazirlik"
Type: files; Name: "{localappdata}\BeatIndirici\kurulu*.txt"
Type: files; Name: "{localappdata}\BeatIndirici\guncel*"

[Code]
{ Parçalar yönetici hesabına değil, kurulumu başlatan kullanıcıya iner. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  WizardForm.StatusLabel.Caption := 'Gerekli parçalar indiriliyor, birkaç dakika sürebilir...';
  if not ExecAsOriginalUser('powershell.exe', '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\baslat.ps1') + '" -SadeceKur',
      '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    SuppressibleMsgBox('Dosyalar kuruldu ama gerekli parçalar hazırlanamadı. İnternetin açık, FL Studio kapalıyken Başlat menüsünden ' +
      'Beat İndirici''yi aç; hatanın nedeni orada yazar.', mbError, MB_OK, IDOK);
end;
