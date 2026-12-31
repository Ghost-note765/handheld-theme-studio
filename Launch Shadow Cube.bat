@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "PORT=%HTS_PORT%"
if "%PORT%"=="" set "PORT=18420"
set "URL=http://127.0.0.1:%PORT%"

:: Find Python 3
where py >nul 2>nul
if %errorlevel%==0 (
  set "PY=py -3"
) else (
  where python >nul 2>nul
  if %errorlevel%==0 (
    set "PY=python"
  ) else (
    echo [ERROR] Python 3 not found. Run scripts\setup_windows.ps1 first.
    pause
    exit /b 1
  )
)

:: Check Pillow & NumPy
%PY% -c "import PIL, numpy" >nul 2>nul
if not %errorlevel%==0 (
  echo Installing Python dependencies (pillow, numpy)...
  %PY% -m pip install -r requirements.txt
)

if not exist "workspace" mkdir "workspace"

:: Start localhost server if not already listening
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri '%URL%/api/status' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
if not %errorlevel%==0 (
  start "" /B %PY% -m studio serve --port %PORT% > "workspace\server.log" 2>&1
  for /L %%i in (1,1,25) do (
    powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing -Uri '%URL%/api/status' -TimeoutSec 1 | Out-Null; exit 0 } catch { exit 1 }"
    if !errorlevel!==0 goto :opened
    timeout /t 1 /nobreak >nul
  )
)

:opened
start "" "%URL%"
endlocal
