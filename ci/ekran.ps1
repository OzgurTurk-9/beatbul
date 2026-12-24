param([string]$Exe, [string]$Out)
$ErrorActionPreference = 'Stop'
$app = Start-Process $Exe -PassThru
Start-Sleep 25
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
[System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save($Out)
if ($app.HasExited) { throw 'Program kendiliginden kapandi.' }
$server = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*sunucu.py*' }
if (-not $server) { throw 'Eklenti sunucuyu baslatmadi.' }
$view = Get-CimInstance Win32_Process -Filter "Name='msedgewebview2.exe'" | Where-Object { $_.CommandLine -like '*eklenti-tarayici*' }
if (-not $view) { throw 'Eklenti sayfayi acmadi.' }
$app.CloseMainWindow() | Out-Null
if (-not $app.WaitForExit(10000)) { $app.Kill() }
Start-Sleep 5
$left = Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*sunucu.py*' }
if ($left) { throw 'Program kapandi ama sunucu calismaya devam ediyor.' }
