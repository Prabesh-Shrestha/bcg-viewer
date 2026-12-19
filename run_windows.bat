@echo off
rem First run sets up a private Python environment in .venv, later runs just start.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Setting up ^(first run only^)...
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo Python 3 was not found. Install it from https://www.python.org/downloads/ ^(tick "Add python.exe to PATH"^) and run this again.
        pause
        exit /b 1
    )
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -e .
)
".venv\Scripts\python.exe" -m bcg_viewer %*
if errorlevel 1 pause
