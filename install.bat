@echo off
setlocal
cd /d "%~dp0"
set "PYTHON=%~dp0..\OpenJarvis\.venv\Scripts\python.exe"

if exist "%PYTHON%" (
    "%PYTHON%" -c "import sys; print('Using existing OpenJarvis Python', sys.version.split()[0])"
    if errorlevel 1 exit /b 1
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        echo Python 3.11 or newer is required. Install Python from https://www.python.org/downloads/windows/
        exit /b 1
    )
    py -3.11 -c "import sys; print('Using Python', sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
    if errorlevel 1 exit /b 1
)

where ollama >nul 2>nul
if errorlevel 1 (
    echo Ollama was not found. Install Ollama and keep it bound to 127.0.0.1:11434.
) else (
    echo Installed Ollama models:
    ollama list
)

echo JARVIS uses only the Python standard library and reuses the existing environment.
echo No Python packages or AI models were downloaded or changed.
echo Run start.bat to launch the local interface.
exit /b 0
