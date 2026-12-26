$ErrorActionPreference = 'Stop'
Start-Process "$env:ProgramFiles\Beatbul\unins000.exe" -Wait -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES'
Start-Sleep 5
if (Test-Path "$env:CommonProgramFiles\VST3\Beatbul.vst3") { throw 'The plugin was not removed.' }
if (-not (Test-Path "$env:LOCALAPPDATA\Beatbul\settings.json")) { throw 'The settings should stay.' }
$left = @((Get-MpPreference).ControlledFolderAccessAllowedApplications) -like '*\Beatbul\*'
if ($left) { throw "Still an allowed app: $left" }
'Uninstall OK.'
