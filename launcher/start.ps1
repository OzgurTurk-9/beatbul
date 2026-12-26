# Sets up everything in %LOCALAPPDATA%\Beatbul, then starts the app.
# -InstallOnly installs without starting. -Update runs hidden while the app is open: it looks for newer
# parts and leaves them ready, and the next start switches to them.
# -Upgraded is given to the new version of this script after an upgrade, so that it does not look for another one.
# -Releases is where the latest version of Beatbul is looked up; ci/test-upgrade.ps1 points it to its own server.
# ASCII only: Windows PowerShell 5.1 misreads UTF-8 files that have no BOM.
param([switch]$InstallOnly, [switch]$Update, [switch]$Upgraded,
    [string]$Releases = 'https://api.github.com/repos/OzgurTurk-9/beatbul/releases/latest')
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Join-Path $env:LOCALAPPDATA 'Beatbul'
$uv = Join-Path $root 'uv.exe'
$python = Join-Path $root 'venv\Scripts\python.exe'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'python'
$env:UV_CACHE_DIR = Join-Path $root 'cache'
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force $root | Out-Null

$source = Join-Path (Split-Path $PSScriptRoot) 'app'
$list = Join-Path $source 'requirements.txt'
$marker = Join-Path $root 'installed.txt'     # hash of the list that is fully installed
$pins = Join-Path $root 'installed-versions.txt'  # exact versions from the last update
$next = Join-Path $root 'update.txt'       # exact versions, downloaded and waiting for the next start
$hash = (Get-FileHash $list -Algorithm SHA256).Hash

if ($Update) {
    # Never touches the running app's own files.
    try { $lock = [IO.File]::Open((Join-Path $root 'update.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
    catch { exit 0 }  # another one is already looking
    $found = Join-Path $root 'update.tmp'
    $trial = Join-Path $root 'update-trial'
    try {
        & $uv pip compile --quiet --upgrade --no-header --no-annotate --python $python -o $found $list | Out-Null
        if ($LASTEXITCODE) { exit 1 }
        $new = Get-Content $found -Raw
        if ((Test-Path $pins) -and (Get-Content $pins -Raw) -eq $new) { Remove-Item $next -ErrorAction SilentlyContinue; exit 0 }
        if ((Test-Path $next) -and (Get-Content $next -Raw) -eq $new) { exit 0 }
        & $uv pip install --quiet --python $python --target $trial -r $found
        if ($LASTEXITCODE) { exit 1 }
        Move-Item $found $next -Force
    }
    finally {
        Remove-Item $found, $trial -Recurse -Force -ErrorAction SilentlyContinue
        $lock.Close()
    }
    exit 0
}

# Is a window or plugin of Beatbul open? Its files cannot be replaced then.
function Test-Open {
    $venvs = (Join-Path $root 'venv') + '\*'
    [bool](Get-CimInstance Win32_Process -Filter "Name='pythonw.exe' OR Name='python.exe'" |
        Where-Object { $_.ExecutablePath -like $venvs })
}
function Test-PluginLoaded {
    foreach ($process in Get-Process) {
        $modules = try { @($process.Modules.ModuleName) -ne $null } catch { @() }
        if ($modules -contains 'Beatbul.vst3') { return $true }
        # FL Studio run as administrator does not show what it has loaded.
        if (-not $modules -and $process.Name -match '^FL(64)?$') { return $true }
    }
    $false
}

# Installs the latest release over this one. Returns whether it did; whatever goes wrong, the current version still opens.
function Install-Latest {
    $folder = Split-Path $PSScriptRoot
    $setup = Join-Path $root 'Beatbul-Setup.exe'
    $lock = $null
    try {
        $release = Invoke-RestMethod -UseBasicParsing $Releases -TimeoutSec 5
        $version = $release.tag_name -replace '^v'
        if ([version]$version -le [version](Get-Content (Join-Path $folder 'VERSION') -Raw).Trim()) { return $false }
        if ((Test-Open) -or (Test-PluginLoaded)) {
            Write-Host "Beatbul $version will be installed when Beatbul is opened with FL Studio closed."
            return $false
        }
        $lock = [IO.File]::Open((Join-Path $root 'update.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
        Write-Host "Updating Beatbul to $version..."
        $asset = $release.assets | Where-Object { $_.name -eq "Beatbul-Setup-$version.exe" }
        Invoke-WebRequest -UseBasicParsing $asset.browser_download_url -OutFile $setup -TimeoutSec 60
        if ("sha256:$((Get-FileHash $setup -Algorithm SHA256).Hash)" -ne $asset.digest) { throw 'The download is damaged.' }
        # Keep what was chosen at the first installation.
        $tasks = @()
        if (Test-Path (Join-Path $env:CommonProgramFiles 'VST3\Beatbul.vst3')) { $tasks += 'plugin' }
        if (Test-Path (Join-Path ([Environment]::GetFolderPath('CommonDesktopDirectory')) 'Beatbul.lnk')) { $tasks += 'desktop' }
        # Without NOCLOSEAPPLICATIONS a silent setup could close FL Studio.
        $process = Start-Process $setup -PassThru -ArgumentList (
            "/SILENT /SUPPRESSMSGBOXES /NORESTART /NOCLOSEAPPLICATIONS /TASKS=`"$($tasks -join ',')`"")
        $process.WaitForExit()
        if ($process.ExitCode) { throw "The setup was cancelled or failed ($($process.ExitCode))." }
        return $true
    }
    catch {
        Write-Host "Could not update Beatbul: $_"
        return $false
    }
    finally {
        if ($lock) { $lock.Close() }
        Remove-Item $setup -Force -ErrorAction SilentlyContinue
    }
}

# Only an installed copy is upgraded, not a clone of the repository.
if (-not $InstallOnly -and -not $Upgraded -and (Test-Path (Join-Path (Split-Path $PSScriptRoot) 'unins000.exe')) -and (Install-Latest)) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File $PSCommandPath -Upgraded
    exit $LASTEXITCODE
}

# Before 1.0.0 the app was called Beat Indirici. Bring its settings along once, then clear what is left of it.
$old = Join-Path $env:LOCALAPPDATA 'BeatIndirici'
if (Test-Path $old) {
    $moves = @{ 'ayarlar.json' = 'settings.json'; 'indirilenler.jsonl' = 'downloads.jsonl'; 'kanallar.json' = 'channels.json'
                'youtube-oturum' = 'youtube-session'; 'cache' = 'cache' }
    foreach ($name in $moves.Keys) {
        $from = Join-Path $old $name
        $to = Join-Path $root $moves[$name]
        if ((Test-Path $from) -and -not (Test-Path $to)) { Move-Item $from $to -ErrorAction SilentlyContinue }
    }
    $rebuilt = 'uv.exe', 'uvw.exe', 'uvx.exe', 'python', 'venv', 'cache', 'uygulama', 'eklenti-tarayici', 'ses-onbellek', 'hazirlik', 'bolumler.json',
        'kurulu.txt', 'kurulu-surumler.txt', 'guncel.txt', 'guncel.tmp', 'guncelle.lock'
    foreach ($name in $rebuilt) {
        $from = Join-Path $old $name
        # Remove-Item stumbles over the folder junctions that uv makes; rd removes them without following them.
        if (Test-Path $from -PathType Container) { cmd /c rd /s /q "$from" } else { Remove-Item $from -Force -ErrorAction SilentlyContinue }
    }
    if (-not (Get-ChildItem $old -Force)) { Remove-Item $old -Force -ErrorAction SilentlyContinue }
}

if (-not (Test-Path $uv)) {
    Write-Host 'Setting up for the first time. This can take a few minutes...'
    $name = 'uv-x86_64-pc-windows-msvc.zip'
    $base = 'https://github.com/astral-sh/uv/releases/latest/download'
    $zip = Join-Path $root $name
    Invoke-WebRequest -UseBasicParsing "$base/$name" -OutFile $zip
    Invoke-WebRequest -UseBasicParsing "$base/$name.sha256" -OutFile "$zip.sha256"
    $expected = ((Get-Content "$zip.sha256" -Raw).Trim() -split '\s+')[0]
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $expected) {
        Remove-Item $zip
        throw 'The downloaded file could not be verified. Try again.'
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
    Write-Host 'Preparing Python...'
    if (-not (Find-Python)) { & $uv python install --quiet --no-bin 3.13 }
    $base = Find-Python
    if (-not $base) { throw 'Python could not be installed. Check your internet connection and try again.' }
    $venv = Join-Path $root 'venv'
    if (Test-Path $venv) {
        try { Remove-Item $venv -Recurse -Force }
        catch { throw 'The current installation is in use. Close FL Studio and Beatbul, then try again.' }
    }
    & $base -m venv --without-pip $venv
    if ($LASTEXITCODE) { throw 'The Python environment could not be created.' }
}

$installed = $ready -and (Test-Path $marker) -and "$(Get-Content $marker)".Trim() -eq $hash
if ($installed -and -not $InstallOnly -and (Test-Path $next)) {
    # Files in use cannot be replaced, so wait for a start with no other window or plugin open.
    if (-not (Test-Open)) {
        Remove-Item $marker
        & $uv pip install --quiet --offline --python $python -r $next
        $installed = $LASTEXITCODE -eq 0
        if ($installed) {
            Move-Item $next $pins -Force
            Set-Content $marker $hash -Encoding ASCII
        } else { Remove-Item $next }
    }
}
if (-not $installed -or $InstallOnly) {
    Write-Host 'Installing the required packages...'
    Remove-Item $marker, $next, $pins -ErrorAction SilentlyContinue
    & $uv pip install --quiet --upgrade --python $python -r $list
    if ($LASTEXITCODE) {
        & $python -c 'import imageio_ffmpeg, numpy, webview, yt_dlp'
        if ($LASTEXITCODE) { throw 'The required packages could not be installed. See the reason above.' }
        Write-Host 'Could not update. Continuing with the current version.'
    } else { Set-Content $marker $hash -Encoding ASCII }
}

# The FL Studio plugin starts the app from this fixed place.
$app = Join-Path $root 'app'
New-Item -ItemType Directory -Force (Join-Path $app 'ui') | Out-Null
Copy-Item (Join-Path $source '*.py') $app -Force
Copy-Item (Join-Path $source '*.npz') $app -Force
Copy-Item (Join-Path $source 'ui\*') (Join-Path $app 'ui') -Force
if ($InstallOnly) { exit 0 }

# pythonw has no console, so this window can close while the app stays open.
$pythonw = Join-Path $root 'venv\Scripts\pythonw.exe'
Start-Process $pythonw -ArgumentList ('"' + (Join-Path $app 'main.py') + '"')

# YouTube changes often, so look for a newer yt-dlp at every start, without keeping the window waiting.
Start-Process powershell -WindowStyle Hidden -ArgumentList ('-NoProfile -ExecutionPolicy Bypass -File "' + $PSCommandPath + '" -Update')
