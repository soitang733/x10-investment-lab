@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-x10.ps1" -Live -Background
if errorlevel 1 (
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8870"
