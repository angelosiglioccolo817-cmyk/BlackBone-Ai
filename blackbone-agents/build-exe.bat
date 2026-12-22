@echo off
rem Builds dist\BlackBoneAgents\BlackBoneAgents.exe (no installer). For the installer use build-installer.bat
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv (python -m venv .venv)
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt pyinstaller || (echo pip failed & pause & exit /b 1)
if exist build rmdir /s /q build
if exist dist\BlackBoneAgents rmdir /s /q dist\BlackBoneAgents
pyinstaller --noconfirm --clean --windowed --name BlackBoneAgents --icon assets\icon.ico --add-data "ui;ui" --add-data "agents;agents" --add-data "assets;assets" app.py || (echo PyInstaller failed & pause & exit /b 1)
echo Done: dist\BlackBoneAgents\BlackBoneAgents.exe
if "%~1"=="nopause" exit /b 0
pause
