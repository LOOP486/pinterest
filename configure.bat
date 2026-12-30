@echo off
setlocal
cd /d "%~dp0"
title Reference Board Finder - Configure

echo.
echo Reference Board Finder - configuration
echo ======================================
echo.

set "PYCMD="
where py >nul 2>&1
if not errorlevel 1 (
  py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
  if not errorlevel 1 set "PYCMD=py -3"
)

if not defined PYCMD (
  where python >nul 2>&1
  if not errorlevel 1 (
    for /f "delims=" %%P in ('where python') do (
      echo %%P | findstr /i "LibreOffice WindowsApps" >nul
      if errorlevel 1 (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
        if not errorlevel 1 if not defined PYCMD set "PYCMD=python"
      )
    )
  )
)

if not defined PYCMD (
  echo [ERROR] No usable Python 3.10+ found on PATH.
  echo.
  echo Install Python from:
  echo   https://www.python.org/downloads/
  echo.
  echo During install, check "Add python.exe to PATH".
  echo Then run configure.bat again.
  echo.
  pause
  exit /b 1
)

echo Python launcher OK: %PYCMD%
echo.

set "VENV_PY=%~dp0.venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
  echo Creating .venv for configuration checks...
  %PYCMD% -m venv "%~dp0.venv"
  if errorlevel 1 (
    echo.
    echo [ERROR] Failed to create .venv.
    echo.
    pause
    exit /b 1
  )
)

if not exist "%VENV_PY%" (
  echo.
  echo [ERROR] .venv Python not found: %VENV_PY%
  echo.
  pause
  exit /b 1
)

echo Installing dependencies from requirements.txt...
"%VENV_PY%" -m pip install -r "%~dp0requirements.txt"
if errorlevel 1 (
  echo.
  echo [ERROR] Failed to install dependencies from requirements.txt.
  echo.
  pause
  exit /b 1
)
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\configure_env.ps1" -PythonCommand "%VENV_PY%"
if errorlevel 1 (
  echo.
  echo [ERROR] Configuration failed.
  echo.
  pause
  exit /b 1
)

pause
