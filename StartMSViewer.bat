@echo off
rem ============================================================
rem  MS Viewer launcher
rem  Double-click this file to start.
rem  Priority: MSViewer.exe (this folder) > dist\MSViewer.exe > Python source
rem ============================================================
cd /d "%~dp0"

set "EXE=%~dp0MSViewer.exe"
if not exist "%EXE%" set "EXE=%~dp0dist\MSViewer.exe"

if exist "%EXE%" (
    start "" "%EXE%"
    exit /b 0
)

rem ---- fallback: run from Python source ----
rem Do NOT hardcode a personal Python path here. Auto-detect in this order:
rem   1) PY / PYW already set in the environment
rem   2) "py" launcher (the official installer registers it)
rem   3) "python" on PATH, skipping the Microsoft Store stub in WindowsApps
rem      -- that stub exists but exits immediately, so it must be filtered out.
set "PYW="
set "PY="

if defined PYTHON_EXE  set "PY=%PYTHON_EXE%"
if defined PYTHONW_EXE set "PYW=%PYTHONW_EXE%"

if not defined PY (
    where py >nul 2>nul
    if not errorlevel 1 (
        for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"
    )
)

if not defined PY (
    where python >nul 2>nul
    if not errorlevel 1 (
        for /f "delims=" %%i in ('where python') do (
            echo %%i | find /i "WindowsApps" >nul || if not defined PY set "PY=%%i"
        )
    )
)

if defined PY if not defined PYW (
    for %%a in ("%PY%") do set "PYDIR=%%~dpa"
    if exist "%PYDIR%pythonw.exe" set "PYW=%PYDIR%pythonw.exe"
)

if not exist "%~dp0msviewer_app.py" (
    echo [ERROR] msviewer_app.py not found in %~dp0
    pause
    exit /b 1
)

if not defined PY (
    echo [ERROR] No Python found.
    echo.
    echo   Either put MSViewer.exe in this folder ^(the normal way^),
    echo   or install Python 3.10+ from https://www.python.org/downloads/
    echo   and tick "Add python.exe to PATH" during setup.
    pause
    exit /b 1
)

if not exist "%PYW%" set "PYW=%PY%"

echo.
echo Launching ...
start "" "%PYW%" "%~dp0msviewer_app.py"
exit /b 0
