# Sets up everything in %LOCALAPPDATA%\BeatIndirici, then starts the app.
# ASCII only: Windows PowerShell 5.1 misreads UTF-8 files that have no BOM.
param([switch]$SadeceKur)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Join-Path $env:LOCALAPPDATA 'BeatIndirici'
$uv = Join-Path $root 'uv.exe'
$python = Join-Path $root 'venv\Scripts\python.exe'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'python'
$env:UV_CACHE_DIR = Join-Path $root 'cache'
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force $root | Out-Null

if (-not (Test-Path $uv)) {
    Write-Host 'Ilk kurulum yapiliyor, birkac dakika surebilir...'
    $name = 'uv-x86_64-pc-windows-msvc.zip'
    $base = 'https://github.com/astral-sh/uv/releases/latest/download'
    $zip = Join-Path $root $name
    Invoke-WebRequest -UseBasicParsing "$base/$name" -OutFile $zip
    Invoke-WebRequest -UseBasicParsing "$base/$name.sha256" -OutFile "$zip.sha256"
    $expected = ((Get-Content "$zip.sha256" -Raw).Trim() -split '\s+')[0]
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) {
        Remove-Item $zip
        throw 'Indirilen kurulum dosyasi dogrulanamadi. Tekrar dene.'
    }
    Expand-Archive $zip $root -Force
    Remove-Item $zip, "$zip.sha256"
}

# uv reaches Python through a folder junction. Windows refuses to follow it in some programs, such as
# those started by an installer (error 448), so build the environment from the real folder instead.
function Find-Python {
    Get-ChildItem (Join-Path $root 'python') -Directory -Filter 'cpython-3.13.*' -ErrorAction SilentlyContinue |
        ForEach-Object { Join-Path $_.FullName 'python.exe' } | Where-Object { Test-Path $_ } | Select-Object -Last 1
}
$config = Join-Path $root 'venv\pyvenv.cfg'
$ready = (Test-Path $python) -and (Test-Path $config) -and
    ((Get-Content $config -Raw) -match '(?m)^home\s*=.*\\cpython-3\.13\.\d+-')
if (-not $ready) {
    Write-Host 'Python hazirlaniyor...'
    if (-not (Find-Python)) { & $uv python install --quiet --no-bin 3.13 }
    $base = Find-Python
    if (-not $base) { throw 'Python kurulamadi. Internet baglantini kontrol edip tekrar dene.' }
    $venv = Join-Path $root 'venv'
    if (Test-Path $venv) {
        try { Remove-Item $venv -Recurse -Force }
        catch { throw 'Eski kurulum kullaniliyor. FL Studio ve Beat Indirici kapaliyken tekrar dene.' }
    }
    & $base -m venv --without-pip $venv
    if ($LASTEXITCODE) { throw 'Python ortami olusturulamadi.' }
}

# YouTube changes often, so look for a newer yt-dlp at every start.
Write-Host 'Guncellemeler kontrol ediliyor...'
& $uv pip install --quiet --upgrade --python $python -r (Join-Path $PSScriptRoot 'requirements.txt')
if ($LASTEXITCODE) {
    & $python -c 'import imageio_ffmpeg, numpy, webview, yt_dlp'
    if ($LASTEXITCODE) { throw 'Gerekli parcalar kurulamadi. Nedeni yukarida yaziyor.' }
    Write-Host 'Guncelleme yapilamadi, mevcut surumle devam ediliyor.'
}

# The FL Studio plugin starts the app from this fixed place.
$app = Join-Path $root 'uygulama'
New-Item -ItemType Directory -Force (Join-Path $app 'ui') | Out-Null
Copy-Item (Join-Path $PSScriptRoot '*.py') $app -Force
Copy-Item (Join-Path $PSScriptRoot 'ui\*') (Join-Path $app 'ui') -Force
if ($SadeceKur) { exit 0 }

# pythonw has no console, so this window can close while the app stays open.
$pythonw = Join-Path $root 'venv\Scripts\pythonw.exe'
Start-Process $pythonw -ArgumentList ('"' + (Join-Path $app 'uygulama.py') + '"')
