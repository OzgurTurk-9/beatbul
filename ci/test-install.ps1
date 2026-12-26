# Installs the last version that was called Beat Indirici, then the new setup over it.
param([string]$Setup, [string]$OldSetup)
$ErrorActionPreference = 'Stop'
$root = "$env:LOCALAPPDATA\Beatbul"
$old = "$env:LOCALAPPDATA\BeatIndirici"
$plugins = "$env:CommonProgramFiles\VST3"

function Install([string]$File) {
    $p = Start-Process $File -Wait -PassThru -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=install.log'
    if ($p.ExitCode) { Get-Content install.log -Tail 40; throw "Setup failed: $($p.ExitCode)" }
}
function Test-Packages {
    & "$root\venv\Scripts\python.exe" -c 'import webview, numpy, yt_dlp, imageio_ffmpeg, keysh'
    if ($LASTEXITCODE) { throw 'Python packages are missing.' }
}
function Test-Home {
    $line = Select-String -Path "$root\venv\pyvenv.cfg" -Pattern '^home\s*=\s*(.+)$'
    $dir = Get-Item $line.Matches[0].Groups[1].Value
    if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Python runs from a junction: $dir" }
}

Remove-Item -Recurse -Force $root, $old -ErrorAction SilentlyContinue
Install $OldSetup
if (-not (Test-Path "$plugins\Beat Indirici.vst3")) { throw 'The old version was not installed.' }
Set-Content "$old\ayarlar.json" '{"folder": "C:\\Beats here", "detect": false}'
Set-Content "$old\kanallar.json" '{"channels": {}}'
Set-Content "$old\indirilenler.jsonl" '{}'
New-Item -ItemType Directory "$old\youtube-oturum" | Out-Null
Set-Content "$old\youtube-oturum\x" 'x'

Install $Setup
foreach ($f in "$root\app\headless.py", "$root\app\ui\index.html", "$root\venv\Scripts\pythonw.exe",
        "$plugins\Beatbul.vst3\Contents\x86_64-win\Beatbul.vst3", "$env:ProgramFiles\Beatbul\launcher\start.bat",
        "$root\channels.json", "$root\downloads.jsonl", "$root\youtube-session\x",
        "$env:ProgramData\Microsoft\Windows\Start Menu\Programs\Beatbul.lnk") {
    if (-not (Test-Path $f)) { Get-Content install.log -Tail 40; throw "Missing: $f" }
}
if ((Get-Content "$root\settings.json" -Raw) -notmatch 'Beats here') { throw 'The old settings were lost.' }
$left = @($old, "$plugins\Beat Indirici.vst3", "$env:ProgramFiles\Beat Indirici") | Where-Object { Test-Path $_ }
$left += @(Get-ChildItem "$env:ProgramData\Microsoft\Windows\Start Menu\Programs", "$env:PUBLIC\Desktop" -Filter 'Beat *.lnk').FullName
if (Test-Path $old) { Get-ChildItem $old -Force -Recurse | Select-Object -First 20 -ExpandProperty FullName }
if ($left) { throw "Left over from the old version: $left" }
$entries = @(Get-ItemProperty 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*' | Where-Object { $_.DisplayName -like 'Beat*' })
if ($entries.Count -ne 1) { throw "Entries in Installed apps: $($entries.DisplayName)" }
Test-Packages
Test-Home
& "$PSScriptRoot\test-allowed.ps1"
Add-Type -AssemblyName System.Drawing
(New-Object Drawing.Icon "$root\app\ui\beatbul.ico").Dispose()  # the window cannot open with an icon that .NET cannot read
& "$root\venv\Scripts\python.exe" -X utf8 "$PSScriptRoot\try_similar.py"
if ($LASTEXITCODE) { throw 'The sound of a beat could not be described.' }

# An environment that runs from a junction (version 0.5.0 made these) has to be rebuilt.
$env:UV_PYTHON_INSTALL_DIR = "$root\python"
Remove-Item -Recurse -Force "$root\venv"
& "$root\uv.exe" venv --quiet --python 3.13 --managed-python "$root\venv"
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:ProgramFiles\Beatbul\launcher\start.ps1" -InstallOnly
if ($LASTEXITCODE) { throw 'The old environment was not rebuilt.' }
Test-Home
Test-Packages
'Install OK.'
