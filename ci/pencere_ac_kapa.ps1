# Eklenti penceresi kapanip acilinca sayfa yeniden yuklenmemeli ve kapaliyken acik kalmali.
param([string]$Exe, [string]$Vst)
$ErrorActionPreference = 'Stop'
$app = "$env:LOCALAPPDATA\BeatIndirici\uygulama"
$log = "$env:RUNNER_TEMP\pencere.txt"
$env:DENEME_IZ = "$env:RUNNER_TEMP\istek.txt"
Remove-Item $log, $env:DENEME_IZ -ErrorAction SilentlyContinue
Copy-Item "$app\sunucu.py" "$env:RUNNER_TEMP\sunucu.py"
try {
    # Gelen istekleri zamaniyla yazan gecici sunucu
    @'
import os, time
import server
from sunucu_asil import main
ask = server.Handler.do_GET
def do_GET(self):
    with open(os.environ["DENEME_IZ"], "a") as f: f.write(f"{int(time.time() * 1000)} {self.path}\n")
    ask(self)
server.Handler.do_GET = do_GET
main()
'@ | Set-Content "$app\sunucu.py" -Encoding ascii
    Copy-Item "$env:RUNNER_TEMP\sunucu.py" "$app\sunucu_asil.py"
    $p = Start-Process $Exe -ArgumentList "`"$Vst`" `"$log`"" -PassThru
    if (-not $p.WaitForExit(120000)) { $p.Kill(); throw 'Deneme programi takildi.' }
} finally {
    Copy-Item "$env:RUNNER_TEMP\sunucu.py" "$app\sunucu.py" -Force
    Remove-Item "$app\sunucu_asil.py" -ErrorAction SilentlyContinue
}
$notes = Get-Content $log
$asks = Get-Content $env:DENEME_IZ
$notes
$loads = @($asks | Where-Object { $_ -match ' /$' }).Count
"Sayfa yukleme sayisi: $loads, istek: $($asks.Count)"
if ($notes[-1] -notmatch 'bitti') { throw 'Deneme programi yarida kaldi.' }
if ($loads -ne 1) { throw 'Sayfa yeniden yuklendi.' }
$shots = @($notes | Where-Object { $_ -match 'renk (\d+)' } | ForEach-Object { [int]($_ -replace '.*renk ', '') })
if ($shots.Count -ne 3 -or ($shots | Measure-Object -Minimum).Minimum -lt 20) { throw 'Sayfa pencerede gorunmuyor.' }
$last = [long](($notes | Where-Object { $_ -match 'acildi' })[-1] -split ' ')[0]
if (-not ($asks | Where-Object { [long]($_ -split ' ')[0] -gt $last })) { throw 'Sayfa ucuncu acilista calismiyor.' }
