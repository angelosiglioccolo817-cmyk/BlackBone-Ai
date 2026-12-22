@echo off
cd /d "%~dp0"
call .venv\Scripts\activate.bat 2>nul || (call start.bat & exit /b)
pip install -q pyinstaller
pyinstaller --noconfirm --windowed --name BlackBoneAgents --add-data "ui;ui" --add-data "agents;agents" app.py
echo Done: dist\BlackBoneAgents\BlackBoneAgents.exe
pause
