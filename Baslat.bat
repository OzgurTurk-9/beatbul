@echo off
chcp 65001 >nul
title Beat Indirici
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0baslat.ps1"
if errorlevel 1 pause
