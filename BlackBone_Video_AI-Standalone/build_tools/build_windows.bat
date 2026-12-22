@echo off
setlocal
cd /d "%~dp0.."
echo ==============================================
echo   BlackBone Video AI - Build Windows
echo ==============================================
where py >nul 2>nul
if errorlevel 1 (
  echo ERRORE: Python 3.11 non trovato. Sul PC di build installa Python 3.11.
  pause
  exit /b 1
)
if not exist .build-venv\Scripts\python.exe (
  py -3.11 -m venv .build-venv
  if errorlevel 1 goto :error
)
.build-venv\Scripts\python.exe -m pip install -r requirements-build.txt
if errorlevel 1 goto :error
python build_tools\verify_package.py
if errorlevel 1 goto :error
.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --clean "BlackBone Video AI.spec"
if errorlevel 1 goto :error
if not exist "dist\BlackBone Video AI.exe" goto :error

set "ISCC="
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC (
  for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do (
    set "ISCC=%%I"
    goto :compile_installer
  )
)
:compile_installer
if not defined ISCC (
  echo ERRORE: Inno Setup 6 non trovato. Installalo e rilancia questo file.
  goto :error
)
"%ISCC%" "build_tools\installer.iss"
if errorlevel 1 goto :error
if not exist "release\BlackBoneVideoAI-Installer.exe" goto :error

echo.
echo Build e installer completati:
echo   dist\BlackBone Video AI.exe
echo   release\BlackBoneVideoAI-Installer.exe
pause
exit /b 0
:error
echo.
echo BUILD O INSTALLER FALLITO. Leggi gli errori qui sopra.
pause
exit /b 1
