@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=%~dp0..\OpenJarvis\.venv\Scripts\python.exe"

if exist "%PYTHON%" (
    "%PYTHON%" -m unittest discover -s tests -v
    exit /b %errorlevel%
)

where py >nul 2>nul
if errorlevel 1 (
    echo Python 3.11 or newer was not found. Run install.bat.
    exit /b 1
)
py -3.11 -m unittest discover -s tests -v
exit /b %errorlevel%
