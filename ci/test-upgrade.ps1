# Does an older installed version find the latest release when it starts, install it and open?
# A local server stands in for GitHub and offers the new setup.
param([string]$Setup)
$ErrorActionPreference = 'Stop'
$folder = "$env:ProgramFiles\Beatbul"
$link = "$env:PUBLIC\Desktop\Beatbul.lnk"
$version = (Get-Content "$folder\VERSION" -Raw).Trim()
$site = Join-Path $env:RUNNER_TEMP 'releases'
$url = 'http://127.0.0.1:8765'
New-Item -ItemType Directory -Force $site | Out-Null
Copy-Item $Setup $site

function Publish([string]$Digest) {
    @{ tag_name = "v$version"; assets = @(@{ name = "Beatbul-Setup-$version.exe"; digest = "sha256:$Digest"
        browser_download_url = "$url/$(Split-Path $Setup -Leaf)" }) } | ConvertTo-Json -Depth 4 | Set-Content "$site\latest.json" -Encoding ASCII
}
function Get-App { Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*main.py*' } }
function Open-App([string]$From = "$url/latest.json") {
    $p = Start-Process powershell -PassThru -NoNewWindow -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$folder\launcher\start.ps1`" -Releases $From"
    $null = $p.Handle  # otherwise the exit code is lost
    $p.WaitForExit()
    if ($p.ExitCode) { throw "The launcher failed: $($p.ExitCode)" }
    if (-not (Get-App)) { throw 'The app did not open.' }
}
function Close-App {
    Get-App | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    foreach ($i in 1..90) {
        Start-Sleep 1
        if (-not (Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" | Where-Object { $_.CommandLine -like '*-Update*' })) { return }
    }
    throw 'The background update did not finish.'
}
function Set-Old { Set-Content "$folder\VERSION" '0.0.1'; Set-Content "$folder\launcher\start.bat" 'old' }
function Assert-Version([string]$Expected, [string]$When) {
    $now = (Get-Content "$folder\VERSION" -Raw).Trim()
    if ($now -ne $Expected) { throw "${When}: version $now instead of $Expected" }
    "${When}: OK"
}

$server = Start-Process python -PassThru -WindowStyle Hidden -ArgumentList "-m http.server 8765 --bind 127.0.0.1 --directory `"$site`""
try {
    Start-Sleep 3
    Set-Old
    Open-App 'http://127.0.0.1:1/latest.json'
    Assert-Version '0.0.1' 'Opens without a connection'
    Publish (Get-FileHash $Setup -Algorithm SHA256).Hash
    Open-App
    Assert-Version '0.0.1' 'Waits while a window is open'
    Close-App
    Publish ('0' * 64)
    Open-App
    Assert-Version '0.0.1' 'Refuses a damaged download'
    Close-App
    Remove-Item $link
    Publish (Get-FileHash $Setup -Algorithm SHA256).Hash
    Open-App
    Assert-Version $version 'Upgrades'
    if ((Get-Content "$folder\launcher\start.bat" -Raw) -notmatch 'start\.ps1') { throw 'The files were not replaced.' }
    if (Test-Path $link) { throw 'The upgrade made a desktop shortcut that was not there.' }
    if (-not (Test-Path "$env:CommonProgramFiles\VST3\Beatbul.vst3\Contents\x86_64-win\Beatbul.vst3")) { throw 'The plugin is gone.' }
    if (Test-Path "$env:LOCALAPPDATA\Beatbul\Beatbul-Setup.exe") { throw 'The downloaded setup was left behind.' }
    Close-App
}
finally { Stop-Process -Id $server.Id -Force }
'Upgrade OK.'
