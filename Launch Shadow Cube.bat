@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "APP_DIR=%~dp0"
if "%APP_DIR:~-1%"=="\" set "APP_DIR=%APP_DIR:~0,-1%"

set "PORT=%HTS_PORT%"
if "%PORT%"=="" set "PORT=18420"
set "URL=http://127.0.0.1:%PORT%"

:: Prioritize bundled bin\ and python\ over host environment
if exist "%APP_DIR%\bin" set "PATH=%APP_DIR%\bin;%PATH%"
if exist "%APP_DIR%\python" set "PATH=%APP_DIR%\python;%PATH%"
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"

:: 1. Prefer bundled embedded Python (standalone zero-config package)
if exist "%APP_DIR%\python\pythonw.exe" (
  if exist "%APP_DIR%\scripts\launch_windows.py" (
    start "" "%APP_DIR%\python\pythonw.exe" "%APP_DIR%\scripts\launch_windows.py"
    exit /b 0
  )
)

if exist "%APP_DIR%\python\python.exe" (
  if exist "%APP_DIR%\scripts\launch_windows.py" (
    "%APP_DIR%\python\python.exe" "%APP_DIR%\scripts\launch_windows.py"
    exit /b %errorlevel%
  )
)

:: 2. Fallback to system Python 3 (source checkout / light portable bundle)
set "PY_CMD="
where py >nul 2>nul
if %errorlevel%==0 (
  set "PY_CMD=py -3"
) else (
  where python >nul 2>nul
  if %errorlevel%==0 (
    set "PY_CMD=python"
  ) else (
    echo [ERROR] Python 3 not found. Use the Windows standalone package or run scripts\setup_windows.ps1 first.
    pause
    exit /b 1
  )
)

%PY_CMD% -c "import PIL, numpy" >nul 2>nul
if not %errorlevel%==0 (
  echo Installing Python dependencies ^(pillow, numpy^)...
  %PY_CMD% -m pip install -r requirements.txt
)

if exist "%APP_DIR%\scripts\launch_windows.py" (
  %PY_CMD% "%APP_DIR%\scripts\launch_windows.py"
  exit /b %errorlevel%
)

if not exist "workspace" mkdir "workspace"
start "" /B %PY_CMD% -m studio serve --port %PORT% > "workspace\server.log" 2>&1
timeout /t 2 /nobreak >nul
start "" "%URL%"
endlocal
