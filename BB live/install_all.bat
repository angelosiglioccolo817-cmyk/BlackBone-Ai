@echo off
cd /d %~dp0
title BlackBone Live - Installazione completa
rem usage: install_all.bat [base|translator] [whisper size] [run|norun]
set "MODE=%~1"
if "%MODE%"=="" set "MODE=translator"
set "WSZ=%~2"
if "%WSZ%"=="" set "WSZ=medium"

echo ============================================================
echo  BlackBone Live - installazione completa
echo  Non chiudere questa finestra: puo' richiedere 15-40 minuti.
echo ============================================================
echo.
echo ===== [1] Motore voce RVC (Python, PyTorch, modelli base) =====
cmd /c call "%~dp0setup.bat" auto
if errorlevel 1 (
  echo.
  echo Installazione base non riuscita. Leggi l'errore qui sopra.
  pause
  exit /b 1
)

if /i not "%MODE%"=="translator" goto finish

echo.
echo ===== [2] Traduttore in tempo reale (riconoscimento, traduzione, voce) =====
cmd /c call "%~dp0setup_translator.bat" auto %WSZ%
if errorlevel 1 (
  echo.
  echo Installazione del traduttore non riuscita. BlackBone Live funziona comunque;
  echo puoi riprovare piu' tardi con setup_translator.bat.
  pause
  goto launch
)

echo.
echo ===== [3] Collego il traduttore all'app =====
venv\Scripts\python.exe install_translator.py

:finish
echo.
echo ===== FATTO =====
echo BlackBone Live e' pronto. Usa il collegamento sul Desktop.
:launch
if /i "%~3"=="run" start "" wscript.exe "%~dp0BlackBoneLive.vbs"
pause
