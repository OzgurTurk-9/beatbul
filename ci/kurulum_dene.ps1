param([string]$Setup)
$ErrorActionPreference = 'Stop'
$root = "$env:LOCALAPPDATA\BeatIndirici"
$vst = "$env:CommonProgramFiles\VST3\Beat Indirici.vst3"
Remove-Item -Recurse -Force $root -ErrorAction SilentlyContinue
$p = Start-Process $Setup -Wait -PassThru -ArgumentList '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /LOG=kurulum.log'
if ($p.ExitCode) { Get-Content kurulum.log -Tail 40; throw "Kurulum hata verdi: $($p.ExitCode)" }
foreach ($f in "$root\uygulama\sunucu.py", "$root\uygulama\ui\index.html", "$root\venv\Scripts\pythonw.exe",
        "$vst\Contents\x86_64-win\Beat Indirici.vst3", "$env:ProgramFiles\Beat Indirici\Baslat.bat") {
    if (-not (Test-Path $f)) { Get-Content kurulum.log -Tail 40; throw "Eksik: $f" }
}
& "$root\venv\Scripts\python.exe" -c 'import webview, numpy, yt_dlp, imageio_ffmpeg, keysh'
if ($LASTEXITCODE) { throw 'Python parcalari eksik.' }
function Test-Home {
    $line = Select-String -Path "$root\venv\pyvenv.cfg" -Pattern '^home\s*=\s*(.+)$'
    $dir = Get-Item $line.Matches[0].Groups[1].Value
    if ($dir.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw "Python bir baglanti noktasindan calisiyor: $dir" }
}
Test-Home
# 0.5.0 ve oncesinin kurdugu ortam yenilenmeli.
$env:UV_PYTHON_INSTALL_DIR = "$root\python"
Remove-Item -Recurse -Force "$root\venv"
& "$root\uv.exe" venv --quiet --python 3.13 --managed-python "$root\venv"
try { Test-Home; $old = $false } catch { $old = $true }
"Eski ortam baglanti noktasi kullaniyor: $old"
powershell -NoProfile -ExecutionPolicy Bypass -File "$env:ProgramFiles\Beat Indirici\baslat.ps1" -SadeceKur
if ($LASTEXITCODE) { throw 'Eski kurulum yenilenemedi.' }
Test-Home
& "$root\venv\Scripts\python.exe" -c 'import webview, numpy, yt_dlp, imageio_ffmpeg, keysh'
if ($LASTEXITCODE) { throw 'Yenilenen ortam eksik.' }
'Kurulum tamam.'
