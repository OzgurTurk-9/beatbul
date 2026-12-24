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
'Kurulum tamam.'
