$ErrorActionPreference = 'Stop'
$p = Start-Process "$env:ProgramFiles\Beat Indirici\unins000.exe" -Wait -PassThru -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES'
Start-Sleep 5
if (Test-Path "$env:CommonProgramFiles\VST3\Beat Indirici.vst3") { throw 'Eklenti kaldirilmadi.' }
'Kaldirma tamam.'
