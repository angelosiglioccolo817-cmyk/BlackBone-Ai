@echo off
chcp 65001 >nul
cd /d "%~dp0"
title BlackBone Studio - server di analisi

set "VPY=%~dp0.venv-studio\Scripts\python.exe"

rem Rilevo automaticamente una scheda NVIDIA
set "HASGPU=0"
where nvidia-smi >nul 2>nul && set "HASGPU=1"

rem Serve Python 3.11 o 3.12 (con 3.13+ PyTorch e Demucs non si installano)
set "PYV="
for %%V in (3.12 3.11) do (
  if not defined PYV (
    py -%%V -c "import sys" >nul 2>nul && set "PYV=%%V"
  )
)
if not defined PYV (
  echo.
  echo Non trovo Python 3.12 ^(o 3.11^) su questo PC.
  echo Installa Python 3.12 da https://www.python.org/downloads/ ^(spunta "Add python.exe to PATH"^)
  echo e poi riapri questo file. Puoi tenere installato anche l'altro Python.
  echo.
  start "" https://www.python.org/downloads/
  pause
  exit /b 1
)

rem Se l'ambiente e stato creato con un Python sbagliato lo rifaccio da zero
if exist "%VPY%" (
  "%VPY%" -c "import sys; sys.exit(0 if sys.version_info[:2] in ((3,11),(3,12)) else 1)" 2>nul
  if errorlevel 1 (
    echo Ambiente vecchio con Python non compatibile: lo ricreo...
    rmdir /s /q "%~dp0.venv-studio"
  )
)

if not exist "%VPY%" (
  echo Creo l'ambiente di Studio con Python %PYV% ^(solo la prima volta^)...
  py -%PYV% -m venv "%~dp0.venv-studio"
  if not exist "%VPY%" (
    echo Creazione ambiente non riuscita.
    pause
    exit /b 1
  )
)

"%VPY%" -c "import demucs, librosa, fastapi, uvicorn, multipart, soundfile" 2>nul
if errorlevel 1 (
  echo Installo le librerie di Studio ^(circa 2 GB, solo la prima volta^)...
  "%VPY%" -m pip install --upgrade pip
  if "%HASGPU%"=="1" (
    "%VPY%" -m pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
  ) else (
    "%VPY%" -m pip install torch==2.7.1 torchaudio==2.7.1
  )
  "%VPY%" -m pip install demucs librosa soundfile fastapi uvicorn python-multipart
  "%VPY%" -c "import demucs, librosa, fastapi, uvicorn, multipart, soundfile" 2>nul
  if errorlevel 1 (
    echo.
    echo Installazione non riuscita: copia l'errore qui sopra e mandamelo.
    pause
    exit /b 1
  )
)

rem Scheda NVIDIA presente ma PyTorch senza GPU: passo alla versione CUDA 12.8 (supporta anche le RTX serie 50)
if "%HASGPU%"=="1" (
  "%VPY%" -c "import sys, torch; sys.exit(0 if torch.cuda.is_available() else 1)" 2>nul
  if errorlevel 1 (
    echo Attivo la GPU: installo PyTorch con CUDA 12.8 ^(circa 3 GB, una volta sola^)...
    "%VPY%" -m pip install --force-reinstall --no-deps torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
    "%VPY%" -c "import sys, torch; sys.exit(0 if torch.cuda.is_available() else 1)" 2>nul
    if errorlevel 1 (
      echo.
      echo ATTENZIONE: la GPU non risulta ancora utilizzabile. Aggiorna i driver NVIDIA e riavvia il PC.
      echo Studio funziona lo stesso ma usera la CPU ^(lento^).
      echo.
      pause
    )
  )
)

rem Rilevatore di note preciso (torchcrepe): se manca lo installo, se non riesce Studio usa pYIN
"%VPY%" -c "import torchcrepe" 2>nul
if errorlevel 1 (
  echo Installo il rilevatore di note torchcrepe...
  "%VPY%" -m pip install torchcrepe
)

rem Trascrittore di note polifonico (Basic Pitch, versione ONNX): se non si installa, Studio usa gli accordi a tre note
"%VPY%" -c "import basic_pitch, onnxruntime" 2>nul
if errorlevel 1 (
  echo Installo il trascrittore di note Basic Pitch...
  "%VPY%" -m pip install onnxruntime pretty_midi mir_eval resampy scipy
  "%VPY%" -m pip install --no-deps basic-pitch
)

set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"

rem Il server usa una porta sua (47821...) e apre da solo il browser: non tocca BlackBone AI
"%VPY%" studio_server.py
pause
