@echo off
rem CNC Technolab - installs everything (Python venv + libraries) inside this folder only.
setlocal
cd /d "%~dp0"

set PYLAUNCH=py -3
where py >nul 2>nul
if errorlevel 1 (
    set PYLAUNCH=python
)

if not exist ".venv" (
    echo [CNC Technolab] Creating virtual environment in .venv ...
    %PYLAUNCH% -m venv ".venv"
    if errorlevel 1 (
        echo [CNC Technolab] Failed to create the virtual environment. Is Python installed?
        pause
        exit /b 1
    )
)

echo [CNC Technolab] Installing dependencies (PySide6, pyserial) ...
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r "requirements.txt"
if errorlevel 1 (
    echo [CNC Technolab] Dependency installation failed.
    pause
    exit /b 1
)

echo.
echo [CNC Technolab] Done. Use start.bat to launch the program.
pause
