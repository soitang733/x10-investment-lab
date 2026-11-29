@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-x10.ps1" -Background
if errorlevel 1 pause
