# Uygulama hemen aciliyor mu, guncelleme arkada hazirlanip sonraki acilista yerlesiyor mu.
$ErrorActionPreference = 'Stop'
$root = "$env:LOCALAPPDATA\BeatIndirici"
$start = "$env:ProgramFiles\Beat Indirici\baslat.ps1"
$python = "$root\venv\Scripts\python.exe"
$env:UV_CACHE_DIR = "$root\cache"

function Get-App { Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*uygulama.py*' } }
function Open-App([switch]$SadeceKur) {
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $more = if ($SadeceKur) { '-SadeceKur' } else { '' }
    $p = Start-Process powershell -PassThru -WindowStyle Hidden -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$start`" $more"
    $p.WaitForExit()
    if ($p.ExitCode) { throw "Acilis hata verdi: $($p.ExitCode)" }
    $seconds = [math]::Round($clock.Elapsed.TotalSeconds, 1)
    if (-not $SadeceKur -and -not (Get-App)) { throw 'Uygulama acilmadi.' }
    $seconds
}
function Close-App {
    Get-App | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep 2
}
function Wait-Update {
    foreach ($i in 1..90) {
        Start-Sleep 1
        $busy = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*-Guncelle*' }
        if (-not $busy) { return }
    }
    throw 'Arka plandaki guncelleme bitmedi.'
}

"Guncellemeyi bekleyerek: $(Open-App -SadeceKur) sn"
# Eski bir parca: guncelleme bunu yenilemeli.
& "$root\uv.exe" pip install --quiet --python $python 'certifi<2026'
$old = & $python -c 'import certifi; print(certifi.__version__)'
"Beklemeden: $(Open-App) sn"
Wait-Update
if (-not (Test-Path "$root\guncel.txt")) { throw 'Guncelleme hazirlanmadi.' }
if ((& $python -c 'import certifi; print(certifi.__version__)') -ne $old) { throw 'Acik uygulamanin parcalari degisti.' }
"Uygulama acikken ikinci pencere: $(Open-App) sn"
if ((& $python -c 'import certifi; print(certifi.__version__)') -ne $old) { throw 'Acik uygulamanin parcalari degisti.' }
Wait-Update
Close-App
"Hazir guncellemeyi yerlestirerek: $(Open-App) sn"
$new = & $python -c 'import certifi, webview, numpy, yt_dlp, imageio_ffmpeg, keysh; print(certifi.__version__)'
"certifi $old -> $new"
if ($new -eq $old -or -not (Test-Path "$root\kurulu-surumler.txt")) { throw 'Guncelleme yerlesmedi.' }
Wait-Update
if (Test-Path "$root\guncel.txt") { throw 'Yeni surum yokken guncelleme hazirlandi.' }
Close-App
'Acilis tamam.'
