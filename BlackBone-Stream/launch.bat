@echo off
cd /d "%~dp0"
if not exist "node_modules\" (
  echo First run - installing components...
  call npm install --silent --no-fund --no-audit >nul 2>&1
)
start "" /B npx electron . >nul 2>&1
