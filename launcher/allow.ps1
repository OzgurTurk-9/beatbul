# Run by the setup and the uninstaller, as administrator. Windows' "Controlled folder access" keeps unknown programs from
# writing to folders such as Music, so Beatbul's own copy of Python, which saves the beats, is put on its list of allowed apps.
# -Remove takes it off the list. Does nothing where Microsoft Defender is missing or switched off.
# ASCII only: Windows PowerShell 5.1 misreads UTF-8 files that have no BOM.
param([Parameter(Mandatory)][string]$Root, [switch]$Remove)
$ErrorActionPreference = 'Stop'
$python = Join-Path $Root 'python'
try {
    # The real folder, not the junction next to it: Windows compares the path of the running program.
    $wanted = @()
    if (-not $Remove) {
        $wanted = @(Get-ChildItem $python -Directory -Filter 'cpython-3.13.*' | ForEach-Object { Join-Path $_.FullName 'pythonw.exe' } |
            Where-Object { Test-Path $_ })
    }
    $listed = @((Get-MpPreference).ControlledFolderAccessAllowedApplications | Where-Object { $_ -like "$python\*" })
    foreach ($app in $listed) { if ($wanted -notcontains $app) { Remove-MpPreference -ControlledFolderAccessAllowedApplications $app } }
    foreach ($app in $wanted) { if ($listed -notcontains $app) { Add-MpPreference -ControlledFolderAccessAllowedApplications $app } }
}
catch {
    Write-Host "The list of allowed apps was not changed: $_"
    exit 1
}
