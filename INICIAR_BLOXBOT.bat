@echo off
setlocal
cd /d "%~dp0"

where py >nul 2>nul
if errorlevel 1 (
    echo Python was not found.
    echo Install Python 3.10 or newer from https://www.python.org/downloads/windows/
    echo Then run this file again.
    pause
    exit /b 1
)

py -3 "%~dp0iniciar_bloxbot.py"
if errorlevel 1 (
    echo.
    echo BloxBot could not be started. Read the message above.
    pause
)

endlocal
