@echo off
title Beatbul
rem One line, because an upgrade can replace this file while it runs.
(powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" || pause) & exit /b
