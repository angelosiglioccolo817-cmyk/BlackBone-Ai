@echo off
cd /d %~dp0
title BlackBone Live - Translator setup

if not exist venv\Scripts\python.exe (echo Run setup.bat first. & pause & exit /b 1)

echo.
echo The voice engine (XTTS v2) is released under the Coqui Public Model License:
echo free for personal / non-commercial use only.
echo.
if /i "%~1"=="auto" goto lic_ok
echo Close this window if you do not agree.
pause
:lic_ok

rem ---- use the same PyTorch build (CUDA / CPU) as the main app
set "TV="
for /f "delims=" %%v in ('venv\Scripts\python.exe -c "import torch;print(torch.__version__)" 2^>nul') do set "TV=%%v"
set "TVER=2.5.1"
set "TTAG=cpu"
if defined TV (
  for /f "tokens=1,2 delims=+" %%a in ("%TV%") do (
    set "TVER=%%a"
    if not "%%b"=="" set "TTAG=%%b"
  )
)
echo PyTorch for the translator: %TVER% (%TTAG%)

if not exist venv_tr py -3.10 -m venv venv_tr || (echo Python 3.10 not found & pause & exit /b 1)
call venv_tr\Scripts\activate
python -m pip install --upgrade pip wheel

pip install torch==%TVER% torchaudio==%TVER% --index-url https://download.pytorch.org/whl/%TTAG%
if errorlevel 1 (echo PyTorch did not install & pause & exit /b 1)

pip install faster-whisper argostranslate coqui-tts transformers sentencepiece fastapi uvicorn soundfile scipy
if errorlevel 1 (echo Install failed. Copy the lines above and send them. & pause & exit /b 1)

rem ---- download the models now, so the first start is instant (not fatal if it fails: the app retries)
if not "%~2"=="" set "BB_WHISPER=%~2"
if "%BB_WHISPER%"=="" set "BB_WHISPER=medium"
if exist tr_prefetch.py (
  echo.
  echo Downloading the translator models ^(about 4-5 GB, this can take a while^)...
  python tr_prefetch.py
)

echo.
echo DONE. Open BlackBone Live and go to the Translate tab.
if /i not "%~1"=="auto" pause
exit /b 0
