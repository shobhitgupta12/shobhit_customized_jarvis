@echo off
setlocal
cd /d "%~dp0"
set "BASE_PYTHON=%~dp0..\OpenJarvis\.venv\Scripts\python.exe"
set "RUNTIME_PYTHON=%~dp0voice\piper-runtime\Scripts\python.exe"
set "MODEL_DIR=%~dp0voice\models"

if not exist "%BASE_PYTHON%" (
    where py >nul 2>nul
    if errorlevel 1 (
        echo Python 3.11 or newer is required. Install Python and try again.
        exit /b 1
    )
    py -3.11 -m venv "%~dp0voice\piper-runtime"
) else (
    "%BASE_PYTHON%" -m venv "%~dp0voice\piper-runtime"
)
if errorlevel 1 exit /b 1

"%RUNTIME_PYTHON%" -m pip install --disable-pip-version-check --no-input "piper-tts==1.9.1"
if errorlevel 1 exit /b 1

if not exist "%MODEL_DIR%" mkdir "%MODEL_DIR%"
"%RUNTIME_PYTHON%" -m piper_tts.download_voices en_US-hifi_tts_92-medium --data-dir "%MODEL_DIR%"
if errorlevel 1 exit /b 1

powershell.exe -NoProfile -NonInteractive -Command "$ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -Uri 'https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/hifi_tts_92/medium/MODEL_CARD' -OutFile '%MODEL_DIR%\en_US-hifi_tts_92-medium.MODEL_CARD'"
if errorlevel 1 exit /b 1

echo Piper Neural voice installed locally. Restart JARVIS to use it.
exit /b 0
