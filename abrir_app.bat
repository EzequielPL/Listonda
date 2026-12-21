@echo off
rem Abre la interfaz grafica usando el entorno virtual del proyecto
cd /d "%~dp0"
set "VENV=.venv"
rem Instalaciones anteriores al cambio de nombre
if not exist ".venv\Scripts\pythonw.exe" if exist "Spoty_to_you-rl\Scripts\pythonw.exe" set "VENV=Spoty_to_you-rl"
if not exist "%VENV%\Scripts\pythonw.exe" (
    chcp 65001 >nul
    echo No se encontro el entorno virtual ".venv".
    echo Primero ejecuta instalar.bat ^(doble clic^) y vuelve a abrir la app.
    echo.
    pause
    exit /b 1
)
start "" "%VENV%\Scripts\pythonw.exe" -m listonda.gui
