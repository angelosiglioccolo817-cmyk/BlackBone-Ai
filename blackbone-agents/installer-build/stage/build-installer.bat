@echo off
rem Opens the installer builder window (version, notes, checks, clean copy, PyInstaller).
cd /d "%~dp0"
where python >nul 2>nul || (echo Python 3.10+ is required: https://www.python.org/downloads/ & pause & exit /b 1)
if not exist .venv (python -m venv .venv)
call .venv\Scripts\activate.bat
pip install -q -r requirements.txt pyinstaller || (echo pip failed & pause & exit /b 1)
python build_installer.py
