@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Installazione BlackBone Emulation
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js non e' installato. Si apre la pagina di download: installa la versione LTS e rilancia questo file.
  start https://nodejs.org/it/download
  pause
  exit /b
)
echo Installo i componenti, ci vuole qualche minuto...
call npm install
if errorlevel 1 ( echo Errore durante l'installazione. & pause & exit /b )
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0crea-icona.ps1"
echo.
echo Fatto! Sul desktop trovi l'icona "BlackBone Emulation".
start "" "%~dp0node_modules\electron\dist\electron.exe" "%~dp0."
timeout /t 4 >nul
