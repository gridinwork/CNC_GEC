@echo off
rem CNC Technolab - launches the app using its own virtual environment.
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo [CNC Technolab] Virtual environment not found. Run install.bat first.
    pause
    exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" -m app.main
