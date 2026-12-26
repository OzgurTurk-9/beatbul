# Does the app open right away, and is an update staged in the background and applied at the next start?
$ErrorActionPreference = 'Stop'
$root = "$env:LOCALAPPDATA\Beatbul"
$start = "$env:ProgramFiles\Beatbul\launcher\start.ps1"
$python = "$root\venv\Scripts\python.exe"
$env:UV_CACHE_DIR = "$root\cache"

function Get-App { Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*main.py*' } }
function Open-App([switch]$InstallOnly) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $more = if ($InstallOnly) { '-InstallOnly' } else { '' }
    $p = Start-Process powershell -PassThru -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$start`" $more"
    $p.WaitForExit()
    if ($p.ExitCode) { throw "The launcher failed: $($p.ExitCode)" }
    $seconds = [math]::Round($clock.Elapsed.TotalSeconds, 1)
    if (-not $InstallOnly -and -not (Get-App)) { throw 'The app did not open.' }
    $seconds
}
function Close-App {
    Get-App | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 2
}
function Wait-Update {
    foreach ($i in 1..90) {
        Start-Sleep 1
        $busy = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*-Update*' }
        if (-not $busy) { return }
    }
    throw 'The background update did not finish.'
}

"Waiting for the update: $(Open-App -InstallOnly) s"
# An outdated package, which the update has to replace.
& "$root\uv.exe" pip install --quiet --python $python 'certifi<2026'
$old = & $python -c 'import certifi; print(certifi.__version__)'
"Without waiting: $(Open-App) s"
Wait-Update
if (-not (Test-Path "$root\update.txt")) { throw 'No update was staged.' }
if ((& $python -c 'import certifi; print(certifi.__version__)') -ne $old) { throw 'The packages of the running app were changed.' }
"Second window while the app is open: $(Open-App) s"
if ((& $python -c 'import certifi; print(certifi.__version__)') -ne $old) { throw 'The packages of the running app were changed.' }
Wait-Update
Close-App
"Applying the staged update: $(Open-App) s"
$new = & $python -c 'import certifi, webview, numpy, yt_dlp, imageio_ffmpeg, keysh; print(certifi.__version__)'
"certifi $old -> $new"
if ($new -eq $old -or -not (Test-Path "$root\installed-versions.txt")) { throw 'The update was not applied.' }
Wait-Update
if (Test-Path "$root\update.txt") { throw 'An update was staged although nothing is newer.' }
Close-App
'Startup OK.'
