@echo off
cd /d %~dp0
title BlackBone Live - Setup
set "AUTO_MODE=0"
if /I "%~1"=="auto" set "AUTO_MODE=1"

where py >nul 2>nul || (echo Python 3.10 is required: https://www.python.org/downloads/release/python-31011/ & pause & exit /b 1)
if not exist venv\Scripts\python.exe (
    py -3.10 -m venv venv || (echo Python 3.10 not found & pause & exit /b 1)
)
call venv\Scripts\activate
python -m pip install "pip<24.1" "setuptools<70" wheel

rem ===== Rilevamento GPU (PowerShell CIM + Registro di Sistema) =====
set "GPU="
set "ISNV="
set "MAJOR="
if exist gpu_names.txt del gpu_names.txt

powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_VideoController | ForEach-Object { if ($_.Name) { $_.Name } }" >> gpu_names.txt 2>nul
for /f "tokens=2,*" %%a in ('reg query "HKLM\SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}" /s /v DriverDesc 2^>nul ^| findstr /i "DriverDesc"') do echo %%b >> gpu_names.txt

echo.
echo Graphics cards found:
if exist gpu_names.txt (
    type gpu_names.txt
) else (
    echo   none
)

findstr /i /r "nvidia geforce quadro rtx gtx" gpu_names.txt >nul 2>nul && set "ISNV=1"
if not defined ISNV goto notnv

rem --- NVIDIA: controllo generazione scheda ---
for /f "tokens=1 delims=." %%m in ('nvidia-smi --query-gpu^=compute_cap --format^=csv^,noheader 2^>nul ^| findstr /r "^[0-9][0-9]*\.[0-9]"') do set "MAJOR=%%m"
if not defined MAJOR goto byname
set "GPU=cu118"
if %MAJOR% GEQ 6 set "GPU=cu121"
if %MAJOR% GEQ 8 set "GPU=cu124"
if %MAJOR% GEQ 10 set "GPU=cu128"
goto gpudone

:byname
findstr /i /r /c:"RTX 50[0-9][0-9]" /c:"RTX PRO" gpu_names.txt >nul 2>nul && set "GPU=cu128"
if defined GPU goto gpudone
findstr /i /r /c:"RTX [34]0[0-9][0-9]" /c:"RTX A[0-9]" /c:"RTX [0-9]000" /c:"A100" /c:"L40" /c:"H100" gpu_names.txt >nul 2>nul && set "GPU=cu124"
if defined GPU goto gpudone
findstr /i /r /c:"RTX 20[0-9][0-9]" /c:"GTX 16" /c:"GTX 10" /c:"TITAN" /c:"Quadro" /c:"Tesla" gpu_names.txt >nul 2>nul && set "GPU=cu121"
if defined GPU goto gpudone
findstr /i /r /c:"GTX [5-9][0-9][0-9]" gpu_names.txt >nul 2>nul && set "GPU=cu118"
if not defined GPU set "GPU=cu124"
goto gpudone

:notnv
findstr /i /r "amd radeon intel arc iris" gpu_names.txt >nul 2>nul && set "GPU=dml"

:gpudone
if defined GPU goto torch
if "%AUTO_MODE%"=="1" (
    set "GPU=cpu"
    goto torch
)
echo.
echo Could not tell which graphics card you have. Choose:
echo   1 = NVIDIA RTX 50 series
echo   2 = NVIDIA RTX 30 / 40 series
echo   3 = NVIDIA GTX 10 / 16 or RTX 20
echo   4 = AMD or Intel
echo   5 = no dedicated card, CPU only
choice /c 12345 /n /m "Your choice: "
if errorlevel 5 (set "GPU=cpu" & goto torch)
if errorlevel 4 (set "GPU=dml" & goto torch)
if errorlevel 3 (set "GPU=cu121" & goto torch)
if errorlevel 2 (set "GPU=cu124" & goto torch)
set "GPU=cu128"

:torch
if exist gpu_names.txt del gpu_names.txt
echo.
echo PyTorch build chosen: %GPU%
echo.

if "%GPU%"=="cu128" (
    python -m pip install torch==2.7.1 torchaudio==2.7.1 --index-url https://download.pytorch.org/whl/cu128
    echo {"mode": "cuda"} > compute.json
)
if "%GPU%"=="cu124" (
    python -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
    echo {"mode": "cuda"} > compute.json
)
if "%GPU%"=="cu121" (
    python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu121
    echo {"mode": "cuda"} > compute.json
)
if "%GPU%"=="cu118" (
    python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cu118
    echo {"mode": "cuda"} > compute.json
)
if "%GPU%"=="dml" (
    python -m pip install torch==2.4.1 torchaudio==2.4.1 --index-url https://download.pytorch.org/whl/cpu
    python -m pip install torch-directml
    echo {"mode": "dml"} > compute.json
)
if "%GPU%"=="cpu" (
    python -m pip install torch==2.5.1 torchaudio==2.5.1 --index-url https://download.pytorch.org/whl/cpu
    echo {"mode": "cpu"} > compute.json
)

python -c "import torch; print('PyTorch OK:', torch.__version__)"
if errorlevel 1 (
  echo.
  echo [ERRORE] PyTorch did not install. Check your internet connection and run setup.bat again.
  pause
  exit /b 1
)

rem ===== Motore RVC: usa quello incluso dall'installer, fallback su clone completo =====
if exist rvc\infer\lib\rtrvc.py goto rvcok
where git >nul 2>nul || (echo Git is required because rvc folder is missing: https://git-scm.com/download/win & pause & exit /b 1)
if exist rvc\infer\rtrvc.py rmdir /S /Q rvc\infer
if exist rvc_tmp rmdir /S /Q rvc_tmp
git clone https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI rvc_tmp
for /f %%h in ('git -C rvc_tmp rev-list -n 1 --before^=2025-01-01 HEAD') do git -C rvc_tmp checkout -q %%h
if exist rvc_tmp\.git rmdir /S /Q rvc_tmp\.git
xcopy /E /I /Y /Q rvc_tmp rvc >nul
if exist rvc_tmp rmdir /S /Q rvc_tmp

:rvcok
echo.
echo Installing core audio and server packages...
python -m pip install numpy==1.23.5 scipy soundfile sounddevice librosa==0.10.2 numba==0.56.4
python -m pip install fastapi uvicorn python-multipart pywebview psutil pycaw lameenc python-dotenv einops av ffmpeg-python onnxruntime
python -m pip install praat-parselmouth pyworld faiss-cpu==1.7.4 transformers==4.44.2 huggingface-hub==0.24.7
python -m pip install torchcrepe --no-deps
python -m pip install fairseq==0.12.2 --no-deps --no-build-isolation
python -m pip install omegaconf==2.0.6 hydra-core==1.0.7 antlr4-python3-runtime==4.8 bitarray cython sacrebleu
python -m pip install pypresence demucs
python -m pip install winsdk proc-tap

python -c "import sounddevice, fastapi, transformers, fairseq; print('Core packages OK')"
if errorlevel 1 (
  echo.
  echo [ERRORE] Core packages did not install properly.
  pause
  exit /b 1
)

rem ===== Modelli base =====
if not exist rvc\assets\hubert mkdir rvc\assets\hubert
if not exist rvc\assets\rmvpe mkdir rvc\assets\rmvpe
if not exist assets\hubert mkdir assets\hubert
if not exist assets\rmvpe mkdir assets\rmvpe

if not exist rvc\assets\hubert\hubert_base.pt curl -L -o rvc\assets\hubert\hubert_base.pt https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/hubert_base.pt
if not exist rvc\assets\rmvpe\rmvpe.pt curl -L -o rvc\assets\rmvpe\rmvpe.pt https://huggingface.co/lj1995/VoiceConversionWebUI/resolve/main/rmvpe.pt
if not exist assets\hubert\hubert_base.pt copy /Y rvc\assets\hubert\hubert_base.pt assets\hubert\hubert_base.pt >nul
if not exist assets\rmvpe\rmvpe.pt copy /Y rvc\assets\rmvpe\rmvpe.pt assets\rmvpe\rmvpe.pt >nul

if not exist models mkdir models
echo.
if exist update.bat (
    if "%AUTO_MODE%"=="1" (
        call update.bat auto
    ) else (
        call update.bat
    )
)
echo DONE.
if "%AUTO_MODE%"=="0" pause
