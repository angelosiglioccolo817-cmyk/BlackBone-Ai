@echo off
setlocal
cd /d "%~dp0"

rem Rimuove PYTHONHOME/PYTHONPATH che possono puntare a un venv rotto (es. D:\Wan2GP\env_venv)
rem e causare "ModuleNotFoundError: No module named 'encodings'".
set "PYTHONHOME="
set "PYTHONPATH="

set "SYS_PY="

rem Cerca Python 3.10+ già installato sul PC (esclude WindowsApps, Miniconda/Conda/Anaconda)
rem Prima prova Python.org (prioritaria), poi fallback a qualsiasi Python 3.10+
rem Verifica che l'eseguibile funzioni davvero (import encodings) prima di sceglierlo.
for %%P in (python.exe python3.exe python) do (
    if not defined SYS_PY (
        for /f "delims=" %%E in ('where %%P 2^>nul') do (
            echo %%E | findstr /i "WindowsApps\\Miniconda\\Anaconda\\Conda" >nul
            if errorlevel 1 (
                "%%E" -c "import sys, encodings; sys.exit(0 if sys.version_info >= (3,10) else 1)" 2>nul
                if not errorlevel 1 set "SYS_PY=%%E"
            )
        )
    )
)

rem Fallback: accetta anche Miniconda/Conda se non c'è altro Python 3.10+
if not defined SYS_PY (
    for %%P in (python.exe python3.exe python) do (
        if not defined SYS_PY (
            for /f "delims=" %%E in ('where %%P 2^>nul') do (
                echo %%E | findstr /i "WindowsApps" >nul
                if errorlevel 1 (
                    "%%E" -c "import sys, encodings; sys.exit(0 if sys.version_info >= (3,10) else 1)" 2>nul
                    if not errorlevel 1 set "SYS_PY=%%E"
                )
            )
        )
    )
)

if not defined SYS_PY (
    echo [ERRORE] Non trovo Python 3.10 o successivo installato sul PC.
    echo.
    echo Installa Python da https://www.python.org/downloads/
    echo Durante l'installazione abilita "Aggiungi Python a PATH".
    pause
    exit /b 1
)

echo [BlackBone] Python di sistema trovato: %SYS_PY%

rem Verifica le dipendenze dell'interfaccia (Flask, PyWebView)
"%SYS_PY%" -c "import flask, webview, pypresence" >nul 2>nul
if errorlevel 1 (
    echo [BlackBone] Installazione dipendenze dell'interfaccia…
    "%SYS_PY%" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERRORE] Impossibile installare le dipendenze dell'interfaccia.
        pause
        exit /b 1
    )
)

"%SYS_PY%" desktop_app.py
exit /b %errorlevel%
