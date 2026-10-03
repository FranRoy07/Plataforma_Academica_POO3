@echo off
cd /d "%~dp0"

where opencode >nul 2>nul
if errorlevel 1 (
    echo Error: no se encontro el comando "opencode".
    echo Instala OpenCode o agrega su ubicacion al PATH y vuelve a intentarlo.
    pause
    exit /b 1
)

start "OpenCode - Plataforma Academica" powershell.exe -NoExit -Command "Set-Location -LiteralPath '%~dp0'; opencode"
