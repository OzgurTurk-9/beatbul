@echo off
chcp 65001 >nul
net session >nul 2>&1
if errorlevel 1 (
    powershell -NoProfile -Command "Start-Process -Verb RunAs -FilePath '%~f0'"
    exit /b
)
set "HEDEF=%CommonProgramFiles%\VST3\Beat Indirici.vst3"
robocopy "%~dp0Beat Indirici.vst3" "%HEDEF%" /MIR /NJH /NJS /NDL /NFL >nul
if errorlevel 8 (
    echo Eklenti kopyalanamadi. FL Studio'yu kapatip tekrar dene.
) else (
    echo Eklenti kuruldu: %HEDEF%
    echo FL Studio: Options, Manage plugins, Find installed plugins.
)
pause
