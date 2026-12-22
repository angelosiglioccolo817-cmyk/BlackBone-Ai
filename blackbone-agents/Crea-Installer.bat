@echo off
rem ONE CLICK: builds installer\BlackBoneAgents-Setup-<version>.exe with no questions (version is read from app.py).
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv (python -m venv .venv)
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt pyinstaller || (echo pip failed & pause & exit /b 1)
python build_installer.py --nogui
if errorlevel 1 (echo. & echo BUILD FAILED - copy the text above and send it to me & pause & exit /b 1)
echo. & echo DONE - the installer is in the "installer" folder
explorer installer
pause
