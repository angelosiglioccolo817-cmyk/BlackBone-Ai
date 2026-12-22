# BlackBone AI Suite

A collection of **local-first Windows desktop applications** for AI audio production, voice conversion, singing synthesis, video generation, local LLM assistance, and system customization—designed to run directly on your machine without mandatory cloud processing.

---

## Suite Overview

| Application | Core Purpose | Primary Stack | Entry / Setup |
| :--- | :--- | :--- | :--- |
| [**BlackBone Cover AI**](#blackbone-cover-ai) | AI vocal cover generation & stem separation | FastAPI, WebView2, RVC, Seed-VC, Demucs | Installer `.exe` / Source `.zip` |
| [**BlackBone Video AI**](#blackbone-video-ai) | Local AI video generation via WanGP API | Flask, PyWebView, `wan_adapter.py`, PyTorch/CUDA | `python desktop_app.py` |
| [**BlackBone Live**](#blackbone-live) | Real-time microphone voice conversion | FastAPI, PyWebView, RVC, DeepFilterNet3, Demucs | Release Installer / Setup Script |
| [**BlackBone Studio**](#blackbone-studio) | Audio analysis, stem separation & MIDI transcription | FastAPI, Basic Pitch (ONNX), Torchcrepe, CUDA 12.8 | `Avvia Studio.cmd` |
| [**BlackBone Assistant**](#blackbone-assistant) | Local AI chat & voice assistant with wake-word | FastAPI, PyWebView, `llama.cpp`, Ollama | Release Installer / Setup Script |
| [**BlackBone Glass**](#blackbone-glass) | Windows glassmorphism UI & system optimization | Tauri, Rust, Windows APIs, `winget` | Standalone Installer / `Installa.bat` |
| [**BlackBone Vocaloid**](#blackbone-vocaloid) | Hybrid UTAU/SVPK & neural singing synthesizer | DiffSinger, RVC, Whisper ASR, G2P / `oto.ini` | `start.bat` |

---

## Shared Requirements

Unless noted otherwise in an individual app section below, the suite targets:

- **OS:** Windows 10 or Windows 11.
- **Runtime:** Python 3.10–3.12 installed from [python.org](https://www.python.org/) (Microsoft Store aliases are not supported) and Microsoft Edge WebView2 Runtime where required.
- **Hardware:** Sufficient RAM and free disk space for dependencies and AI models; an **NVIDIA GPU with CUDA** is strongly recommended for accelerated inference.
- **Network:** Internet connection is only needed for initial dependency and model downloads.

---

## Applications

### BlackBone Cover AI

Local AI vocal cover generator with stem separation and tiered desktop licensing.

- **Key Features:**
  - Generate vocal covers using **RVC**, **Seed-VC**, and **Demucs** (vocal/instrumental separation).
  - Local FastAPI backend with a native WebView2 desktop interface.
  - Built-in licensing tiers (**Standard**, **Studio**, **Pro**) controlling feature access and export formats (**WAV**, **MP3**, **FLAC**).
- **Specific Requirements:** Windows 10/11, Python 3.10, ~10 GB free disk space.
- **Distribution Files:**
  - `BlackBoneCoverAI-Installer.exe` — Standard Windows installer.
  - `BlackBoneCoverAI-Source.zip` — Full source code (no executable, avoids antivirus false positives).

---

### BlackBone Video AI

Desktop interface for local video generation powered by the documented **WanGP** Python API (`shared/api.py`).

- **Architecture:** Flask backend + PyWebView desktop window communicating with `wan_adapter.py` as a local subprocess via JSON files (using WanGP's isolated Python environment, e.g. `Wan2GP/env_venv/`).
- **Key Features:**
  - Supports **Text-to-Video**, **Image-to-Video**, **Video-to-Video**, and **Continue Video**.
  - Job queue with completed-video detection, deduplication, and advanced controls for output, resolution, FPS, and seed.
  - Automatic and manual detection of WanGP installations (including Pinokio paths) with PyTorch/CUDA verification.
  - Download models via the official WanGP catalog downloader; backend settings saved to `config.json` and UI preferences in `localStorage`.
- **Quick Start:**
  ```powershell
  # 1. Install UI dependencies
  python -m pip install -r requirements.txt

  # 2. Launch the app
  python desktop_app.py
  ```
- **WanGP Setup:**
  1. Ensure a virtual environment exists inside your Wan2GP directory (`cd /d D:\Wan2GP` then `scripts\install.bat`).
  2. Open **Settings**, point to the folder containing `wgp.py` or `gradio_server.py`, and click **Verify Installation** or **Auto-detect WanGP**.
  3. Open **Models** and click **Verify and detect models**.
- **Notes:** Runs one `wan2gp` job at a time in VRAM. BlackBone does not automatically install ML/PyTorch components. Do not expose the Flask server to the internet without authentication. See the [WanGP API docs](https://github.com/deepbeepmeep/WanGP/blob/main/docs/API.md) for reference.

---

### BlackBone Live

Real-time microphone voice conversion desktop application designed for streaming, content creation, and live audio routing.

- **Key Features:**
  - Low-latency live RVC voice conversion with optimized audio blocks and crossfading.
  - Noise and music suppression using **DeepFilterNet3** and **Demucs**.
  - Built-in background music playback with automatic voice-activated ducking and level controls.
  - Real-time pitch (semitone), formant, and index-rate controls with saveable presets.
  - **RVC Model Manager** with drag-and-drop support for `.pth` and `.index` files.
  - Audio device management with virtual cable support (**VB-Cable**) for **OBS Studio** and **Discord**.
- **Tech Stack:** Python, FastAPI, Uvicorn, PyTorch, Torchaudio, Sounddevice, PyWebView, HTML5/CSS3/JS.
- **Quick Start:** Download the latest release, run the installer/setup script, configure your microphone and output devices (or VB-Cable), import your `.pth`/`.index` models, and launch BlackBone Live.

---

### BlackBone Studio

Local AI-powered audio analysis and music production suite for stem separation, MIDI transcription, and SoundFont rendering.

- **Key Features:**
  - Local AI stem separation (vocals, drums, bass, other instruments).
  - Polyphonic audio-to-MIDI transcription and pitch tracking via **Basic Pitch (ONNX)** and **Torchcrepe**.
  - Integrated **SoundFont** support for high-quality MIDI playback and audio rendering.
  - Smart environment setup with automatic NVIDIA GPU detection, **CUDA 12.8** support (including RTX 50-series GPUs), and isolated `.venv-studio` provisioning (Python 3.11 / 3.12).
- **Tech Stack:** Python 3.11/3.12, FastAPI, Basic Pitch (ONNX), Torchcrepe, CUDA 12.8, HTML5/CSS3/JS.
- **Quick Start:** Download and run `BlackBoneStudio-Installer.exe`, then launch `Avvia Studio.cmd` (or the desktop shortcut). The first run automatically configures the isolated Python environment and dependencies.

---

### BlackBone Assistant

Local desktop AI assistant supporting text chat, voice interaction, wake-word activation, and self-editing workflows.

- **Key Features:**
  - Dual inference engine support: bundled **`llama.cpp`** (GGUF models) and external **Ollama** installations with automatic model detection.
  - Text and voice chat with saved conversation history and configurable GPU offloading.
  - **Live Mode:** Wake-word activation (`"Hey BlackBone"`) and voice stop command (`"BlackBone Stop"`).
  - Built-in self-editing capabilities for assistant-driven code modification and workflows.
  - Integrated CPU, RAM, and GPU resource usage monitoring.
- **Tech Stack:** Python, FastAPI, PyWebView, `llama.cpp`, Ollama, HTML5/CSS3/JS.
- **Quick Start:** Download the latest release, run the installer/setup script (which sets up the Python virtual environment), select or download a GGUF/Ollama model, and launch BlackBone Assistant.

---

### BlackBone Glass

Lightweight Windows customization, translucency, optimization, and diagnostics utility built with **Tauri and Rust**.

- **Key Features:**
  - **Window & Taskbar Translucency:** Normal, Transparent, Blur, and Acrylic taskbar styles; Mica/Acrylic window materials; per-app opacity rules; presets; `Ctrl + Alt + G` toggle; automatic pause in fullscreen games/presentations.
  - **System Customization:** 100+ reversible Windows tweaks (Taskbar, File Explorer, Start Menu, Search, themes) with search/filter, permission/reboot indicators, and backup/restore.
  - **Optimization & Privacy:** One-click profiles (**Gaming**, **Privacy**, **Responsiveness**), power plans, background services, telemetry controls, temp/Update cache cleanup, SSD TRIM, and Reserved Storage management.
  - **Monitoring & Diagnostics:** Real-time CPU/GPU/RAM/Disk dashboard, top-memory processes, startup manager, 50+ Windows shortcuts, SFC, DISM, disk check, network reset, and `winget` app updates.
  - **Automation:** System tray minimization, optional autostart, single-prompt admin elevation, and GitHub Actions build workflow.
- **Specific Requirements:** Windows 10/11, administrator privileges for system-level tweaks.
- **Quick Start:** Run the standalone Windows installer from the latest release, or clone the repo and run `Installa.bat` to configure dependencies and build from source.
- **Safety Note:** Tweaks are designed to be reversible, but always review system-level changes before applying them.

---

### BlackBone Vocaloid

Hybrid AI singing synthesizer combining traditional UTAU/SVPK voicebanks with neural singing synthesis.

- **Key Features:**
  - **Song Import & Analysis:** Extracts pitch contours, note timing, and phrasing; transcribes lyrics with **Whisper ASR** (`Small`, `Medium`, `Large-v3`) with dedicated language selection (including English and Italian).
  - **UTAU & SVPK Support:** Parses `oto.ini` (including multi-word aliases), preserves multi-pitch `.wav` samples, resolves nested ZIP structures, and adapts G2P phonetics to the voicebank's native language.
  - **Hybrid Neural Synthesis:** Combines **DiffSinger** generation with **RVC** timbre inference, plus controls for vibrato, pitch transitions, and vocal tone.
  - **Local Studio Workflow:** Preview phonetic labels, audition voicebanks, switch Whisper models, and iterate on arrangements offline.
- **Tech Stack:** Whisper ASR, DiffSinger, RVC, UTAU/SVPK, G2P, `oto.ini`, Python audio pipeline.
- **Quick Start:** Download or clone the project, extract the files, and run `start.bat` to initialize components and models.

---

## Support & License

- **Issues & License Keys:** For bugs, feature requests, or license keys (where applicable), open an issue in this repository.
- **License:** See each module's or the repository's `LICENSE` file for licensing details.

*Developed by BlackBone AI — local-first, no mandatory cloud.*
