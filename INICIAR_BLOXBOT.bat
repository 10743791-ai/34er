@echo off
setlocal
cd /d "%~dp0"
title Iniciar BloxBot

where py >nul 2>nul
if errorlevel 1 goto no_python

py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 goto bad_python

py -3 -c "import tkinter; tkinter.Tcl().eval('info patchlevel')" >nul 2>&1
if errorlevel 1 goto bad_tk

echo.
echo ========================================
echo          INICIANDO BLOXBOT
echo ========================================
echo.
echo Se abrira la ventana de BloxBot.
echo El servicio local se administra automaticamente.
echo Cierra la ventana de BloxBot para terminar.
echo.
py -3 "%~dp0iniciar_bloxbot.py"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" (
    echo.
    echo BloxBot no pudo iniciarse o se cerro con un error.
    echo Revisa el mensaje anterior y el registro de errores:
    echo %%TEMP%%\bloxbot-service.log
    pause
)
exit /b %RESULT%

:no_python
echo No se encontro el lanzador de Python "py".
echo Instala Python 3.10 o superior desde:
echo https://www.python.org/downloads/windows/
echo Despues vuelve a ejecutar este archivo.
pause
exit /b 1

:bad_python
echo No se encontro Python 3.10 o posterior en el lanzador "py".
echo Instala Python 3.10 o superior desde:
echo https://www.python.org/downloads/windows/
echo Durante la instalacion, habilita el Python Launcher y anade Python al PATH.
pause
exit /b 1

:bad_tk
py -3 "%~dp0iniciar_bloxbot.py"
echo Python no puede iniciar Tcl/Tk (Tkinter), necesario para la ventana.
echo Repara o modifica Python e instala Tcl/Tk e IDLE.
echo Abre el instalador de Python, selecciona Modify y marca Tcl/Tk e IDLE.
echo https://www.python.org/downloads/windows/
pause
exit /b 1
