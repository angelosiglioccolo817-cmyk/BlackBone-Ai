@echo off
cd /d %~dp0
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0crea_collegamento.ps1"
if not "%1"=="auto" pause
