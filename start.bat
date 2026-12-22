@echo off
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title Blackbone Vocals
color 0B

:: Se ELECTRON_RUN_AS_NODE e' impostato, Electron parte in modalita' Node e app/ipcMain risultano undefined
set "ELECTRON_RUN_AS_NODE="

echo.
echo  ============================================
echo   BLACKBONE VOCALS - venv + avvio
echo  ============================================
echo.

set "PATH=%PATH%;%ProgramFiles%\nodejs;%ProgramFiles(x86)%\nodejs;%LOCALAPPDATA%\Programs\node"
set "VENV=%~dp0.venv"
set "VPY=%VENV%\Scripts\python.exe"

where node >nul 2>&1
if errorlevel 1 (
  echo [ERRORE] Node.js mancante - https://nodejs.org/
  start "" "https://nodejs.org/"
  pause
  exit /b 1
)
echo [OK] Node.js

if not exist "node_modules\electron\package.json" (
  echo [*] npm install...
  call npm install
  if errorlevel 1 (
    echo [ERRORE] npm install fallito
    pause
    exit /b 1
  )
) else (
  echo [OK] npm
)

:: ---- Python base (meglio 3.11 / 3.10 / 3.12: su 3.13+ molte librerie non si installano) ----
set "BASEPY="
where py >nul 2>&1 && (
  py -3.11 -c "import sys" 2>nul && set "BASEPY=py -3.11"
  if not defined BASEPY py -3.10 -c "import sys" 2>nul && set "BASEPY=py -3.10"
  if not defined BASEPY py -3.12 -c "import sys" 2>nul && set "BASEPY=py -3.12"
  if not defined BASEPY py -3 -c "import sys" 2>nul && set "BASEPY=py -3"
)
if not defined BASEPY where python >nul 2>&1 && set "BASEPY=python"
if not defined BASEPY (
  echo [ERRORE] Python non trovato - installa Python 3.11 da https://www.python.org/downloads/
  pause
  exit /b 1
)
echo [OK] Base: %BASEPY%

:: ---- se il venv esiste ma e' Python 3.13+, ricrealo con una versione supportata ----
if exist "%VPY%" (
  set "PYMIN="
  for /f "tokens=2 delims=." %%m in ('"%VPY%" --version 2^>^&1') do if not defined PYMIN set "PYMIN=%%m"
  if defined PYMIN if !PYMIN! GEQ 13 (
    set "ALT="
    where py >nul 2>&1 && (
      py -3.11 -c "import sys" 2>nul && set "ALT=3.11"
      if not defined ALT py -3.10 -c "import sys" 2>nul && set "ALT=3.10"
      if not defined ALT py -3.12 -c "import sys" 2>nul && set "ALT=3.12"
    )
    if defined ALT (
      echo [*] Il venv usa Python 3.!PYMIN!: lo ricreo con Python !ALT! - ci vuole qualche minuto
      rmdir /s /q "%VENV%"
    ) else (
      echo [AVVISO] Il venv usa Python 3.!PYMIN! e non trovo 3.10-3.12. Installa Python 3.11 e rilancia.
    )
  )
)

if not exist "%VPY%" (
  echo [*] Creo .venv ...
  %BASEPY% -m venv "%VENV%"
  if errorlevel 1 (
    echo [ERRORE] venv fallito
    pause
    exit /b 1
  )
)
if not exist "%VPY%" (
  echo [ERRORE] python venv non trovato
  pause
  exit /b 1
)
echo [OK] venv:
"%VPY%" --version

:: ---- pip ----
echo [*] pip...
"%VPY%" -m pip install --upgrade pip wheel "setuptools<82" >nul 2>&1

:: ---- PyTorch: rileva GPU (RTX 50xx = cu128) e reinstalla se la build non va ----
echo [1/4] PyTorch + CUDA...
"%VPY%" "%~dp0python\ensure_torch.py"
"%VPY%" -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())" 2>nul

:: ---- Whisper / Demucs ----
echo [2/4] Demucs + Whisper...
"%VPY%" -m pip install -U demucs soundfile numpy openai-whisper
"%VPY%" -c "import whisper; whisper.load_model('base'); print('whisper-ok')" 2>nul

:: ---- Motore neurale: librerie ----
echo [3/4] Librerie motore neurale...
"%VPY%" -m pip install -U einops six pyyaml tqdm scipy numba "librosa>=0.9,<0.11" soundfile
"%VPY%" -m pip install -U "numpy>=1.24,<2.3"
"%VPY%" -c "import pyworld" 2>nul || "%VPY%" -m pip install pyworld
"%VPY%" -c "import pyworld; print('pyworld OK')" 2>nul || echo [AVVISO] pyworld non installato: il render funziona, ma senza il timbro "stile Miku" sul neurale
"%VPY%" -c "import librosa, einops, six, yaml, scipy; print('librerie neurale OK')" 2>nul || echo [AVVISO] qualche libreria manca: esegui fix_neural.bat

:: ---- Motore RVC (pannello Voci RVC): contentvec + indice facoltativo ----
echo [*] Motore RVC...
"%VPY%" -c "import transformers" 2>nul || "%VPY%" -m pip install -U transformers
"%VPY%" -c "import faiss" 2>nul || "%VPY%" -m pip install -U faiss-cpu
"%VPY%" -c "import transformers; print('transformers OK')" 2>nul || echo [AVVISO] transformers non installato: il pannello Voci RVC non potra' analizzare la voce
"%VPY%" -c "import faiss; print('faiss OK')" 2>nul || echo [AVVISO] faiss non installato: gli indici .index saranno ignorati (facoltativo)

:: ---- Allenamento voci DiffSinger: librerie (facoltative, solo se mancano) ----
echo [*] Librerie allenamento DiffSinger...
"%VPY%" -c "import h5py" 2>nul || "%VPY%" -m pip install -U h5py pytorch-lightning praat-parselmouth pycwt scikit-learn textgrid g2pM pypinyin click
"%VPY%" -c "import h5py, pytorch_lightning, parselmouth, pycwt, sklearn, textgrid, g2pM, pypinyin; print('training OK')" 2>nul || echo [AVVISO] librerie di allenamento incomplete: il pannello DiffSinger lo segnala

:: ---- Motore neurale: codice DiffSinger originale + modelli (scarica solo cio' che manca) ----
echo [4/4] Motore neurale: codice + modelli (la prima volta ~1,4 GB)...
"%VPY%" "%~dp0python\ds_setup.py"
if errorlevel 1 echo [AVVISO] Preparazione modelli incompleta: rilancia start.bat con internet attivo

:: ---- Voci aggiuntive nell'interfaccia ----
"%VPY%" "%~dp0python\patch_ui.py"

set "BB_PYTHON=%VPY%"
setx BB_PYTHON "%VPY%" >nul 2>&1
if exist "%~dp0.bb_ckpt" (
  set /p BB_DIFFSINGER_CKPT=<"%~dp0.bb_ckpt"
  echo [OK] BB_DIFFSINGER_CKPT=!BB_DIFFSINGER_CKPT!
)

echo.
echo [OK] Setup finito. Avvio app...
echo.

:: ---- AVVIO SEMPRE ----
call npm start
set "EC=!ERRORLEVEL!"
if not "!EC!"=="0" (
  echo.
  echo [ERRORE] L'app e uscita con codice !EC!
  echo Prova:  npm start
  pause
)
exit /b !EC!
