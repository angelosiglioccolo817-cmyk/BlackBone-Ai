@echo off
title BlackBone Stream - Setup
color 0B
cls

echo.
echo   ========================================
echo        BlackBone Stream - Installer
echo   ========================================
echo.

:: Check Node.js
where node >nul 2>&1
if errorlevel 1 (
  echo   Node.js is not installed.
  echo   Download it from: https://nodejs.org
  echo.
  echo   Press any key to open the download page...
  pause >nul
  start https://nodejs.org
  exit /b 1
)

echo   Installing... please wait.
echo.

:: Install dependencies quietly
call npm install --silent --no-fund --no-audit >nul 2>&1
if errorlevel 1 (
  echo   Something went wrong during install.
  echo   Try opening a terminal here and run: npm install
  echo.
  pause
  exit /b 1
)

:: Create desktop shortcut
set "SHORTCUT=%USERPROFILE%\Desktop\BlackBone Stream.lnk"
set "TARGET=%~dp0launch.bat"
set "ICON=%~dp0build\icon.ico"

powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%SHORTCUT%'); $s.TargetPath = '%TARGET%'; $s.WorkingDirectory = '%~dp0'; $s.IconLocation = '%ICON%'; $s.Description = 'BlackBone Stream'; $s.Save()" >nul 2>&1

echo   Done.
echo.
echo   A shortcut was created on your Desktop.
echo   Double-click "BlackBone Stream" to start.
echo.
echo   Press any key to close...
pause >nul
