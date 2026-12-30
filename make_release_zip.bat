@echo off
setlocal
cd /d "%~dp0"
title Reference Board Finder - Build Release Zip

echo.
echo Reference Board Finder - release packager
echo =========================================
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\make_release_zip.ps1"
if errorlevel 1 (
  echo.
  echo [ERROR] Release zip build failed.
  echo.
  pause
  exit /b 1
)

pause
