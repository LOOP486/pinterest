@echo off
setlocal
cd /d "%~dp0"
title Reference Board Finder

set "HOST=127.0.0.1"
set "PORT_START=8000"
set "PORT_END=8020"
set "PORT="

echo.
echo Reference Board Finder
echo ======================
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
  echo Detected python may be a LibreOffice / Microsoft Store stub, or too old.
  echo.
  echo Please install standalone Python from:
  echo   https://www.python.org/downloads/
  echo.
  echo During install, check "Add python.exe to PATH".
  echo.
  pause
  exit /b 1
)

if not exist ".env" (
  echo [WARN] .env was not found.
  echo Run configure.bat to save your optional AI API key and Pinterest cookie.
  echo You can continue now: AI will use the local keyword fallback and Pinterest will be skipped if not configured.
  echo.
  choice /C YN /N /M "Continue without .env? [Y/N] "
  if errorlevel 2 (
    echo.
    echo Startup cancelled. Run configure.bat when ready.
    echo.
    pause
    exit /b 1
  )
  echo.
)

for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "function FirstFreePort { param([string]$HostName, [int]$Start, [int]$End) $ip = [System.Net.IPAddress]::Parse($HostName); for ($p = $Start; $p -le $End; $p++) { $listener = $null; try { $listener = [System.Net.Sockets.TcpListener]::new($ip, $p); $listener.Start(); $listener.Stop(); return $p } catch { if ($listener) { try { $listener.Stop() } catch {} } } }; return $null }; $port = FirstFreePort -HostName '%HOST%' -Start %PORT_START% -End %PORT_END%; if ($null -eq $port) { exit 1 }; Write-Output $port"`) do set "PORT=%%P"

if not defined PORT (
  echo [ERROR] No free port found from %PORT_START% to %PORT_END% on %HOST%.
  echo Close other Reference Board Finder windows and try again.
  echo.
  pause
  exit /b 1
)

if not "%PORT%"=="%PORT_START%" (
  echo [WARN] Port %PORT_START% is busy on %HOST%.
  echo [INFO] Selected port: %PORT%
  echo.
)

if not exist ".venv\Scripts\python.exe" (
  echo.
  echo === First run: creating venv and installing dependencies ===
  echo Using: %PYCMD%
  echo.
  %PYCMD% -m venv .venv
  if errorlevel 1 (
    echo.
    echo [ERROR] venv creation failed. See message above.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install --upgrade pip -q
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo.
    echo [ERROR] Dependency installation failed. Check your network.
    pause
    exit /b 1
  )
  echo.
  echo === Setup complete ===
  echo.
)

echo Runtime configuration:
".venv\Scripts\python.exe" -c "from app.config import reload_runtime_config_from_env; s=reload_runtime_config_from_env(); ai=s.get('ai',{}); pin=s.get('pinterest',{}); print('[startup] AI: {0} | {1}'.format(ai.get('mode','unknown'), ai.get('message',''))); print('[startup] DeepSeek: compatibility fields enabled={0} local_fallback={1} raw_only={2}'.format((s.get('deepseek') or {}).get('enabled'), (s.get('deepseek') or {}).get('local_fallback'), (s.get('deepseek') or {}).get('raw_only'))); print('[startup] Pinterest: {0} ({1})'.format(pin.get('status','unknown'), pin.get('message',''))); src=s.get('sources',{}); [print('[startup] source {0}: {1} | {2}'.format(k, (v or {}).get('status','unknown'), (v or {}).get('message',''))) for k,v in sorted(src.items())]"
if errorlevel 1 (
  echo [WARN] Could not check runtime configuration. The server will still try to start.
)
echo.

echo Starting Reference Board Finder ...
echo Browser will open http://%HOST%:%PORT% once the server is ready.
echo Close this window to stop the service.
echo.

start /b "" powershell -NoProfile -WindowStyle Hidden -Command "$u='http://%HOST%:%PORT%'; for($i=0;$i -lt 60;$i++){try{$null=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 1; Start-Process $u; break}catch{Start-Sleep -Milliseconds 500}}"

".venv\Scripts\python.exe" -m uvicorn app.main:app --host %HOST% --port %PORT%
