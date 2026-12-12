@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0desktop\bin\JARVIS.exe" (
    start "" "%~dp0desktop\bin\JARVIS.exe"
    exit /b 0
)
set "PYTHON=%~dp0..\OpenJarvis\.venv\Scripts\python.exe"

if exist "%PYTHON%" (
    start "JARVIS Local Assistant" /min "%PYTHON%" "%~dp0jarvis.py"
    exit /b 0
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3.11 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul
    if not errorlevel 1 (
        start "JARVIS Local Assistant" /min py -3.11 "%~dp0jarvis.py"
        exit /b 0
    )
)

echo Python 3.11 or newer was not found. Run install.bat for details.
pause
exit /b 1
