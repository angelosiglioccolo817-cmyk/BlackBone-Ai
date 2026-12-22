@echo off
cd /d %~dp0
call venv\Scripts\activate
pip install faiss-cpu==1.7.4
pip install deepfilternet --no-deps
pip install pywebview
pip install pypresence winsdk
pip install proc-tap psutil pycaw comtypes
pip install demucs --no-deps
pip install julius einops pyyaml tqdm lameenc
pip install loguru appdirs packaging deepfilterlib requests av python-multipart
rem Best separation model (Roformer/MDX). Optional: if it fails the app uses Maximum instead.
pip install audio-separator --no-deps
pip install onnx ml_collections rotary-embedding-torch beartype pydub resampy pillow protobuf absl-py six contextlib2 --no-deps
rem Safety: keep numpy on the version faiss/fairseq need, whatever was installed above.
pip install numpy==1.23.5 --force-reinstall --no-deps
echo.
call create_shortcut.bat auto
echo Update finished. Open BlackBone Live from the Desktop shortcut.
if /i not "%1"=="auto" pause
