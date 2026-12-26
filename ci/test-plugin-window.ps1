# Closing and reopening the plugin window must not reload the page, and the page has to survive while it is closed.
param([string]$Exe, [string]$Plugin)
$ErrorActionPreference = 'Stop'
$app = "$env:LOCALAPPDATA\Beatbul\app"
$log = "$env:RUNNER_TEMP\window.txt"
$env:TEST_TRACE = "$env:RUNNER_TEMP\requests.txt"
Remove-Item $log, $env:TEST_TRACE -ErrorAction SilentlyContinue
Copy-Item "$app\headless.py" "$env:RUNNER_TEMP\headless.py"
try {
    # A temporary server that logs each request with its time
    @'
import os, time
import server
from headless_original import main
ask = server.Handler.do_GET
def do_GET(self):
    with open(os.environ["TEST_TRACE"], "a") as f: f.write(f"{int(time.time() * 1000)} {self.path}\n")
    ask(self)
server.Handler.do_GET = do_GET
main()
'@ | Set-Content "$app\headless.py" -Encoding ascii
    Copy-Item "$env:RUNNER_TEMP\headless.py" "$app\headless_original.py"
    $p = Start-Process $Exe -ArgumentList "`"$Plugin`" `"$log`"" -PassThru
    if (-not $p.WaitForExit(120000)) { $p.Kill(); throw 'The test program hangs.' }
} finally {
    Copy-Item "$env:RUNNER_TEMP\headless.py" "$app\headless.py" -Force
    Remove-Item "$app\headless_original.py" -ErrorAction SilentlyContinue
}
$notes = Get-Content $log
$asks = Get-Content $env:TEST_TRACE
$notes
$loads = @($asks | Where-Object { $_ -match ' /$' }).Count
"Page loads: $loads, requests: $($asks.Count)"
if ($notes[-1] -notmatch 'finished') { throw 'The test program stopped early.' }
if ($loads -ne 1) { throw 'The page was loaded again.' }
$shots = @($notes | Where-Object { $_ -match 'colours (\d+)' } | ForEach-Object { [int]($_ -replace '.*colours ', '') })
if ($shots.Count -ne 3 -or ($shots | Measure-Object -Minimum).Minimum -lt 20) { throw 'The page is not visible in the window.' }
$last = [long](($notes | Where-Object { $_ -match 'opened' })[-1] -split ' ')[0]
if (-not ($asks | Where-Object { [long]($_ -split ' ')[0] -gt $last })) { throw 'The page does not work the third time it is opened.' }
