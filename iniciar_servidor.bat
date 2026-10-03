@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo No se encontro el entorno virtual. Creando .venv...
    where py >nul 2>nul
    if not errorlevel 1 (
        py -3 -m venv .venv
    ) else (
        where python >nul 2>nul
        if errorlevel 1 (
            echo Error: no se encontro Python. Instala Python 3 y vuelve a intentarlo.
            pause
            exit /b 1
        )
        python -m venv .venv
    )
    if errorlevel 1 (
        echo Error: no se pudo crear el entorno virtual.
        pause
        exit /b 1
    )

    echo Instalando dependencias del proyecto...
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Error: no se pudieron instalar las dependencias.
        pause
        exit /b 1
    )
)

echo Aplicando migraciones...
".venv\Scripts\python.exe" manage.py migrate
if errorlevel 1 (
    echo Error: no se pudieron aplicar las migraciones.
    pause
    exit /b 1
)

rem Idempotente: se puede ejecutar cada vez que se abre el proyecto.
echo Cargando datos iniciales...
".venv\Scripts\python.exe" manage.py cargar_datos_iniciales

echo.
echo Para entrar al admin, creá un superusuario con:
echo    .venv\Scripts\python.exe manage.py createsuperuser
echo.

echo Iniciando el servidor Django...
".venv\Scripts\python.exe" manage.py runserver
endlocal
