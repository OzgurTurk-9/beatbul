# Closing and reopening the plugin window must not reload the page. While the window is closed, the page has to fall asleep
# if nothing plays, and stay awake if something does.
param([string]$Exe, [string]$Plugin)
$ErrorActionPreference = 'Stop'
$app = "$env:LOCALAPPDATA\Beatbul\app"
$log = "$env:RUNNER_TEMP\window.txt"
$env:TEST_TRACE = "$env:RUNNER_TEMP\requests.txt"

function Test-Window([switch]$Playing) {
    Remove-Item $log, $env:TEST_TRACE -ErrorAction SilentlyContinue
    $env:TEST_TONE = if ($Playing) { '1' } else { '' }
    $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = if ($Playing) { '--autoplay-policy=no-user-gesture-required' } else { '' }
    $p = Start-Process $Exe -ArgumentList "`"$Plugin`" `"$log`"" -PassThru
    $null = $p.Handle
    Start-Sleep 15
    $server = Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" | Where-Object { $_.CommandLine -like '*headless.py*' }
    $priorities = @($server | ForEach-Object { (Get-Process -Id $_.ProcessId).PriorityClass })
    "Server priority: $priorities"
    if ($priorities -notcontains 'BelowNormal') { throw 'The server does not give way to FL Studio.' }
    if (-not $p.WaitForExit(150000)) { $p.Kill(); throw 'The test program hangs.' }

    $notes = Get-Content $log
    $asks = Get-Content $env:TEST_TRACE
    $notes
    $loads = @($asks | Where-Object { $_ -match ' /$' }).Count
    "Page loads: $loads, requests: $($asks.Count)"
    if ($notes[-1] -notmatch 'finished') { throw 'The test program stopped early.' }
    if ($loads -ne 1) { throw 'The page was loaded again.' }
    $shots = @($notes | Where-Object { $_ -match 'colours (\d+)' } | ForEach-Object { [int]($_ -replace '.*colours ', '') })
    if ($shots.Count -ne 3 -or ($shots | Measure-Object -Minimum).Minimum -lt 20) { throw 'The page is not visible in the window.' }
    $times = @($asks | ForEach-Object { [long]($_ -split ' ')[0] })
    $opened = @($notes | Where-Object { $_ -match 'opened' } | ForEach-Object { [long]($_ -split ' ')[0] })
    if (-not ($times | Where-Object { $_ -gt $opened[2] })) { throw 'The page does not work the third time it is opened.' }

    # The page asks for the downloads every few seconds while it is awake.
    $closed = [long](($notes | Where-Object { $_ -match 'closed' })[0] -split ' ')[0]
    $late = @($times | Where-Object { $_ -gt $closed + 27000 -and $_ -lt $opened[1] }).Count
    $woken = @($times | Where-Object { $_ -gt $opened[1] -and $_ -lt $opened[1] + 6400 }).Count
    "Requests while closed for long: $late, after reopening: $woken"
    if ($Playing -and $late -lt 2) { throw 'The page fell asleep while it was playing.' }
    if (-not $Playing -and $late) { throw 'The page did not fall asleep.' }
    if (-not $woken) { throw 'The page did not wake up.' }
}

Copy-Item "$app\headless.py" "$env:RUNNER_TEMP\headless.py"
try {
    # A temporary server that logs each request with its time, and a page that can play a tone
    @'
import os, time
import server
from headless_original import main
ask = server.Handler.do_GET
def do_GET(self):
    with open(os.environ["TEST_TRACE"], "a") as f: f.write(f"{int(time.time() * 1000)} {self.path}\n")
    ask(self)
server.Handler.do_GET = do_GET
if os.environ.get("TEST_TONE"):
    server.STATIC["/app.js"] = ("app-tone.js", "text/javascript")
main()
'@ | Set-Content "$app\headless.py" -Encoding ascii
    Copy-Item "$env:RUNNER_TEMP\headless.py" "$app\headless_original.py"
    Copy-Item "$app\ui\app.js" "$app\ui\app-tone.js"
    Add-Content "$app\ui\app-tone.js" 'const testContext = new AudioContext(), testTone = testContext.createOscillator(); testTone.connect(testContext.destination); testTone.start();'
    'Nothing playing'
    Test-Window
    Start-Sleep 5  # lets the browser close, because it is shared by all windows and keeps its settings
    'Playing'
    Test-Window -Playing
} finally {
    Copy-Item "$env:RUNNER_TEMP\headless.py" "$app\headless.py" -Force
    Remove-Item "$app\headless_original.py", "$app\ui\app-tone.js" -ErrorAction SilentlyContinue
    Remove-Item Env:TEST_TONE, Env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS -ErrorAction SilentlyContinue
}
