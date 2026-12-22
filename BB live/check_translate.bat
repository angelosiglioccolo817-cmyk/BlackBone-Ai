@echo off
cd /d %~dp0
title BlackBone Live - Translate check
echo.
echo Cartella: %cd%
echo.
if exist translator.py (echo [OK] translator.py) else (echo [!!] MANCA translator.py - copia qui tutti i file)
if exist tr_worker.py (echo [OK] tr_worker.py) else (echo [!!] MANCA tr_worker.py)
if exist tr_text.py (echo [OK] tr_text.py) else (echo [!!] MANCA tr_text.py - serve al traduttore)
if exist singing.py (echo [OK] singing.py) else (echo [!!] MANCA singing.py - serve per tradurre le canzoni)
if exist song_translate.py (echo [OK] song_translate.py) else (echo [!!] MANCA song_translate.py - serve per tradurre le canzoni)
if exist install_translator.py (echo [OK] install_translator.py) else (echo [!!] MANCA install_translator.py)
findstr /c:"import translator" server.py >nul 2>nul && (echo [OK] server.py collegato) || (echo [!!] server.py NON collegato - lo sistemo ora)
findstr /c:"t-translate" index.html >nul 2>nul && (echo [OK] index.html ha Translate) || (echo [!!] index.html senza Translate - lo sistemo ora)
echo.
if exist venv\Scripts\python.exe venv\Scripts\python.exe install_translator.py
if exist venv_tr\Scripts\python.exe (
  echo Versioni installate nel motore del traduttore:
  venv_tr\Scripts\python.exe -m pip list 2>nul | findstr /b /c:"transformers " /c:"coqui-tts " /c:"torch " /c:"tokenizers "
  venv_tr\Scripts\python.exe -c "import torch; from transformers import GPT2Config; import TTS.api; print('[OK] la voce XTTS si carica senza errori')" || echo [!!] la voce XTTS non si importa: copia qui sopra l'errore e le versioni
)
if exist venv_tr\Scripts\python.exe venv_tr\Scripts\python.exe -c "import ast,tr_text;ast.parse(open('tr_worker.py',encoding='utf-8').read());print('[OK] il motore del traduttore si legge senza errori')" || echo [!!] il motore del traduttore ha un errore: copia qui sopra le ultime righe
echo.
echo Chiudo BlackBone Live se e' rimasto aperto in background...
taskkill /f /im pythonw.exe >nul 2>nul
echo Chiudo anche il vecchio motore del traduttore, se e' rimasto in memoria...
powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like '*venv_tr*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
echo Collego il collegamento sul Desktop a QUESTA cartella...
call create_shortcut.bat auto
echo.
echo Riapro BlackBone Live. La voce "Translate" e' sotto "Live".
start "" wscript.exe "%~dp0BlackBoneLive.vbs"
timeout /t 4 >nul
