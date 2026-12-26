# Can the installed app save to the Music folder while Windows' "Controlled folder access" is on?
$ErrorActionPreference = 'Stop'
$base = (Select-String "$env:LOCALAPPDATA\Beatbul\venv\pyvenv.cfg" -Pattern '^home\s*=\s*(.+)$').Matches[0].Groups[1].Value.Trim()
$app = Join-Path $base 'pythonw.exe'
$allowed = @((Get-MpPreference).ControlledFolderAccessAllowedApplications)
if ($allowed -notcontains $app) { throw "Not an allowed app: $app. The list: $allowed" }

$music = [Environment]::GetFolderPath('MyMusic')
New-Item -ItemType Directory -Force $music | Out-Null
$script = Join-Path $env:RUNNER_TEMP 'save.py'
Set-Content $script "import pathlib, sys; f = pathlib.Path(sys.argv[1]); f.mkdir(); (f / 'beat.wav').write_bytes(b'x')" -Encoding ASCII
function Save-With([string]$Program, [string]$Name) {
    Start-Process $Program -Wait -ArgumentList "`"$script`" `"$music\$Name`""
    Test-Path "$music\$Name\beat.wav"
}
$status = Get-MpComputerStatus
"Defender: $($status.AMRunningMode), real-time protection: $($status.RealTimeProtectionEnabled)"
# A copy that is not on the list shows whether this machine really blocks anything.
$other = Join-Path $env:RUNNER_TEMP 'other-python'
Copy-Item $base $other -Recurse
try {
    Set-MpPreference -EnableControlledFolderAccess Enabled
    Start-Sleep 10
    "Controlled folder access: $((Get-MpPreference).EnableControlledFolderAccess)"
    "A program that is not allowed can save: $(Save-With "$other\pythonw.exe" 'other')"
    if (-not (Save-With "$env:LOCALAPPDATA\Beatbul\venv\Scripts\pythonw.exe" 'beatbul')) { throw 'Beatbul cannot save to the Music folder.' }
}
finally {
    Set-MpPreference -EnableControlledFolderAccess Disabled
    Remove-Item "$music\other", "$music\beatbul", $other -Recurse -Force -ErrorAction SilentlyContinue
}
'Allowed OK.'
