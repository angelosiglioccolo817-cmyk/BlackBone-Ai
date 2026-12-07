# BlackBone Cover AI
Cover vocali con l'intelligenza artificiale, tutto in locale sul tuo PC.

## Cosa fa

- Genera cover vocali usando modelli AI (RVC, Seed-VC, Demucs per separazione voce/strumentale)
- Server FastAPI locale con interfaccia desktop nativa (WebView2)
- Sistema licenze (Standard, Studio, Pro) con livelli di accesso differenti
- Esportazione in WAV, MP3, FLAC in base al livello di licenza

## Requisiti

- Windows 10 o 11
- Python 3.10 (python.org)
- Circa 10 GB di spazio libero
- Connessione internet per l'installazione iniziale (PyTorch e dipendenze)

## File nella release

| File | Descrizione |
|------|-------------|
| BlackBoneCoverAI-Installer.exe | Installer .exe  |
| BlackBoneCoverAI-Source.zip | Codice sorgente completo, nessun exe, nessun problema antivirus |

## Supporto

Per chiavi di licenza, problemi o supporto: apri una Issue su questo repository.

---
Sviluppato da BlackBone AI tutto in locale, niente cloud.

# BlackBone Video AI

Applicazione desktop locale per la generazione video tramite l'API Python documentata di WanGP.

## Architettura

- **Backend**: Flask (Python 3.10+ di sistema) con interfaccia desktop PyWebView
- **Frontend**: HTML/CSS/JavaScript ospitato in finestra dedicata
- **Adapter WanGP**: `wan_adapter.py` eseguito come subprocesso con l'ambiente Python dedicato di WanGP (es. `Wan2GP/env_venv/`, contenente PyTorch e `shared/api.py`)
- **Comunicazione**: subprocesso locale tramite file JSON, non via rete HTTP

## Caratteristiche

- Interfaccia Genera video, Coda, Modelli e Impostazioni
- Coda lavori con rilevamento video completati e deduplicazione
- Text-to-Video, Image-to-Video, Video-to-Video, Continua video
- Rilevamento automatico e manuale di installazioni WanGP (inclusi percorsi Pinokio)
- Verifica PyTorch/CUDA nell'ambiente Python di WanGP
- Download modelli dal catalogo WanGP tramite downloader ufficiale
- Gestione avanzata di output, lavori concorrenti, risoluzione, FPS, seed
- Salvataggio automatico delle impostazioni backend su `config.json`
- Preferenze UI salvate in `localStorage` del browser

## Requisiti

- Python 3.10+ installato da python.org (alias Microsoft Store non supportati)
- Runtime Microsoft Edge WebView2 (Windows)
- Per WanGP: un'installazione WanGP con `shared/api.py` e un ambiente Python dedicato contenente PyTorch/CUDA

## Avvio rapido

```powershell
# 1. Installa le dipendenze dell'interfaccia
python -m pip install -r requirements.txt

# 2. Avvia l'app
python desktop_app.py
```
## Configurazione WanGP

Prima di tutto crea un **.venv** nella cartella di **Wan2GP**, se non ci sta già, facendo:

```powershell
# 1. cd nella cartella di wan2gp es.
cd /d D:\Wan2GP 
# oppure
cd C:\Wan2GP 

# 2. Crea il venv
scripts\install.bat
```

1. Apri **Impostazioni**
2. Indica la cartella contenente `wgp.py` o `gradio_server.py` (es. `C:\Percorso\Wan2GP`)
3. Clicca **Verifica installazione** o **Rileva WanGP automaticamente**
4. In **Modelli**, clicca **Verifica e rileva modelli**

L'adapter cerca automaticamente l'ambiente Python dentro la cartella WanGP (`.venv`, `venv`, `env_venv`, ecc.) prima di fare fallback a Python di sistema.

## Riferimento API WanGP

L'adapter usa `shared.api` (documentato su [WanGP API docs](https://github.com/deepbeepmeep/WanGP/blob/main/docs/API.md)) con `init(...)`, `get_default_settings(...)` e `submit_task(...)`.

## Note

- WanGP carica modello e pesi in VRAM: un solo lavoro alla volta con motore `wan2gp`
- BlackBone non scarica né installa automaticamente componenti ML/PyTorch
- Non esporre il server Flask su Internet senza autenticazione

# BlackBone Live

**BlackBone Live** is a real-time voice conversion desktop application powered by RVC (Retrieval-based Voice Conversion) technology.

Designed for live streaming, content creation, voice modulation, and real-time audio processing, it allows users to transform microphone input into different voice profiles with high fidelity and low latency.

Built with Python, FastAPI, PyTorch, and PyWebView, BlackBone Live combines advanced voice conversion algorithms with a modern desktop interface and flexible audio routing.

## Features

### Real-Time Voice Conversion
- Live microphone input processing.
- Real-time voice transformation using RVC.
- Optimized audio processing blocks.
- Crossfade techniques for smooth audio transitions.
- Low-latency conversion pipeline.

### Noise & Music Suppression
- DeepFilterNet3 integration for noise reduction.
- Demucs integration for audio source separation.
- Vocal isolation from background music.
- Cleaner microphone input for voice conversion.

### Music Playback & Ducking
- Built-in background music playback.
- Real-time audio mixing.
- Automatic music ducking when speaking.
- Adjustable background music levels.

### Voice Customization
- Real-time pitch adjustment.
- Semitone-based pitch control.
- Formant adjustment.
- Index rate configuration.
- Customizable voice conversion parameters.

### Audio Device Management
- Select physical microphone devices.
- Configure audio output devices.
- Support for virtual audio cables.
- VB-Cable compatibility.
- Audio routing for OBS Studio and Discord.

### RVC Model Manager
- Import custom RVC models.
- Drag-and-drop model loading.
- Support for `.pth` model files.
- Support for `.index` index files.
- Manage voice conversion models directly through the interface.

### Preset System
- Save custom voice configurations.
- Quickly switch between presets.
- Store pitch and formant settings.
- Save noise-reduction preferences.
- Restore previously configured audio settings.

## Tech Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| API Server | Uvicorn |
| AI Framework | PyTorch |
| Audio Processing | Torchaudio |
| Voice Conversion | RVC |
| Noise Reduction | DeepFilterNet3 |
| Source Separation | Demucs |
| Audio Input/Output | Sounddevice |
| Frontend | HTML5, CSS3, JavaScript |
| Desktop Interface | PyWebView |

## Installation

### Windows

1. Download the latest release.
2. Extract the application files if necessary.
3. Run the provided installer or setup script.
4. Install the required dependencies.
5. Configure your microphone and output devices.
6. Import your RVC voice models.
7. Launch BlackBone Live.

## Voice Models

BlackBone Live uses RVC-compatible voice models.

Supported model files:

- `.pth` — RVC voice conversion model.
- `.index` — Retrieval index used during voice conversion.

Models can be imported directly through the application's Model Manager using drag and drop.

## Audio Configuration

For external applications such as OBS Studio and Discord, BlackBone Live supports virtual audio routing.

A virtual audio cable such as VB-Cable can be used to route the converted audio into other applications.

## Requirements

- Windows
- Compatible Python environment
- Supported microphone and audio output device
- Sufficient RAM and storage
- Compatible GPU recommended for accelerated inference
- RVC voice models

## Project Goals

BlackBone Live aims to make real-time voice conversion accessible through a standalone desktop application, combining high-quality voice transformation, advanced audio processing, flexible device management, and an intuitive interface.

The goal is to provide an all-in-one environment for real-time voice modulation without depending on external cloud-based voice conversion services.

## License

See the repository's LICENSE file for licensing information.

# BlackBone Studio

**BlackBone Studio** is a local AI-powered audio analysis and music production suite designed to provide powerful tools for audio processing, stem separation, MIDI transcription, and music production.

Built with Python, FastAPI, and modern web technologies, it combines advanced AI models with an intuitive desktop interface, allowing users to analyze and process audio files entirely on their local machine.

BlackBone Studio focuses on performance, precision, and accessibility, providing an integrated environment for AI-assisted music production without requiring cloud-based processing.

## Features

### Advanced Stem Separation
- Separate audio files into individual stems.
- Isolate vocals, drums, bass, and other instruments.
- AI-powered audio source separation.
- Process audio files locally.
- High-quality stem extraction for music analysis and production.

### AI Note Transcription
- Convert polyphonic audio into MIDI.
- Automatic musical note detection.
- Melody and pitch tracking.
- Basic Pitch integration using ONNX.
- Torchcrepe integration for precise pitch and melody analysis.
- Extract musical information from audio recordings.

### SoundFonts & MIDI Rendering
- Integrated SoundFont support.
- High-quality MIDI playback.
- Instrument rendering using SoundFonts.
- Convert MIDI information into rendered audio.
- Support for different instrument sounds.

### Smart Environment Setup
- Automatic NVIDIA GPU detection.
- CUDA 12.8 support.
- Compatibility with NVIDIA RTX 50-series GPUs.
- Automatic Python environment configuration.
- Dedicated isolated environment using `.venv-studio`.
- Python 3.11 / 3.12 support.
- Automatic dependency installation.

### Modern Desktop Interface
- Modern and responsive web-based interface.
- Local FastAPI backend.
- Integrated desktop experience.
- Fast and efficient audio processing workflows.
- Runs locally without requiring cloud-based processing.

## Tech Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML5, CSS3, JavaScript |
| AI Note Transcription | Basic Pitch, ONNX |
| Pitch Tracking | Torchcrepe |
| Stem Separation | AI-based audio separation |
| GPU Acceleration | NVIDIA CUDA 12.8 |
| Environment | Python 3.11 / 3.12 |
| Desktop Workflow | Windows CMD scripts |

## Installation

### Windows

1. Download `BlackBoneStudio-Installer.exe` from the latest GitHub release.
2. Run the installer.
3. Choose your preferred destination folder.
4. Open the installed application directory.
5. Launch `Avvia Studio.cmd` or use the Desktop shortcut.
6. Wait for the automatic environment configuration and dependency installation.
7. Once setup is complete, BlackBone Studio will start automatically.

### Automatic Setup

BlackBone Studio automatically configures its dedicated Python environment.

The setup process includes:
- Python environment creation.
- Dependency installation.
- NVIDIA GPU detection.
- CUDA configuration when supported.
- Required AI component setup.

No manual Python environment configuration should be necessary.

## Requirements

- Windows
- Python 3.11 or 3.12 supported by the installer.
- Sufficient RAM for audio processing.
- Available disk space for dependencies and AI models.
- NVIDIA GPU recommended for accelerated processing.
- CUDA-compatible NVIDIA drivers for GPU acceleration.

## Project Goals

BlackBone Studio aims to bring advanced AI-powered audio analysis and music production tools into one integrated desktop application.

By combining stem separation, automatic note transcription, pitch tracking, and MIDI rendering, the project provides a flexible local environment for musicians, producers, and audio enthusiasts.

The ultimate goal is to make complex audio processing workflows easier, faster, and more accessible through AI.

## License

See the repository's LICENSE file for licensing information.

# BlackBone Assistant

**BlackBone Assistant** is a local desktop AI assistant designed to provide a complete AI chat experience with text and voice interaction, powered by locally hosted language models.

Built with **PyWebView** and **FastAPI**, it supports multiple inference engines, including bundled `llama.cpp` and external Ollama installations, allowing users to run AI models directly on their own machines.

The application focuses on privacy, customization, performance, and giving users full control over their local AI environment.

## Features

### Local AI Engine
- Run AI models locally using bundled llama.cpp.
- Connect to existing Ollama installations.
- Automatically detect installed Ollama models.
- Optional first-run engine and model downloads.
- GPU acceleration and configurable GPU offloading.

### Chat & Voice
- Interactive AI chat interface.
- Text-based conversations.
- Voice input and spoken AI responses.
- Live voice interaction with wake-word activation.
- Save and revisit conversations.

### Live Mode
- Wake-word activation using "Hey BlackBone".
- Real-time voice interaction.
- Stop voice interaction using "BlackBone Stop".
- Integrated conversation handling.

### Self-Editing Assistant
- Built-in capabilities for modifying and improving application code.
- Assistant-driven development workflows.

### Desktop Experience
- Modern web-based interface powered by PyWebView.
- FastAPI backend.
- Local application architecture.
- Windows installation with automatic Python virtual environment setup.

### Performance
- Configurable GPU offloading.
- Optimized local inference.
- Resource usage monitoring.
- Designed to minimize unnecessary CPU, RAM, and GPU consumption.

## Tech Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | HTML5, CSS3, JavaScript |
| Desktop Interface | PyWebView |
| AI Inference | llama.cpp, Ollama |
| Local Models | GGUF and Ollama models |
| Voice Processing | Local speech and audio processing |
| Installation | Python Virtual Environment |

## Installation

### Windows

1. Download the latest release.
2. Extract the application files if necessary.
3. Run the provided Windows installer or setup script.
4. Allow the application to create its Python virtual environment.
5. Install or configure your preferred AI engine.
6. Download a model or select an already installed Ollama model.
7. Launch BlackBone Assistant.

## AI Models

BlackBone Assistant supports two inference options:

- **llama.cpp:** Run compatible local GGUF models.
- **Ollama:** Connect to an existing Ollama installation and use its available models.

Model availability and performance depend on your hardware and configuration.

## Requirements

- Windows
- Python environment (automatically configured by the installer)
- Compatible AI model
- Sufficient RAM and storage for the selected model
- Compatible GPU for optional GPU acceleration

## Project Goals

BlackBone Assistant aims to provide a customizable local AI environment without relying on mandatory cloud-based AI services.

The goal is to combine local inference, voice interaction, application customization, and a modern desktop experience into one application.

## License

See the repository's LICENSE file for licensing information.

# BlackBone Glass

**BlackBone Glass** is a lightweight Windows customization and system optimization utility designed to bring modern glassmorphism aesthetics, advanced transparency effects, and powerful system tweaks into a single desktop application.

Built with **Tauri and Rust**, it combines a modern dark-glass interface with deep Windows customization capabilities, allowing users to personalize their desktop, optimize system performance, manage processes, and access essential diagnostic tools.

BlackBone Glass aims to provide an all-in-one Windows management experience with a strong focus on visual customization, performance, privacy, and ease of use.

## Features

### Window & Taskbar Translucency

Transform the appearance of Windows with customizable transparency and glass effects.

- Apply Normal, Transparent, Blur, and Acrylic taskbar styles.
- Customize tint colors, transparency intensity, and auto-hide behavior.
- Adjust window opacity for File Explorer and other open applications.
- Apply Mica and Acrylic visual materials.
- Configure per-application transparency rules.
- Create and save custom glass presets.
- Instantly toggle glass effects using `Ctrl + Alt + G`.
- Automatically pause effects when fullscreen games or presentations are detected.

### System Customization

Over 100 reversible Windows tweaks organized into an integrated personalization interface.

- Customize Taskbar behavior and appearance.
- Modify File Explorer layout and functionality.
- Clean up and personalize the Start Menu.
- Configure Windows Search highlights.
- Adjust Windows visual themes and interface settings.
- Search and filter available tweaks.
- Display administrator permission and reboot requirements.
- Restore individual settings or return the system to its initial configuration.

### Performance, Privacy & Optimization

Optimize Windows through configurable system profiles and maintenance tools.

- One-click optimization profiles:
  - Gaming
  - Privacy
  - Responsiveness
- Power plan configuration.
- Background service management.
- Telemetry and privacy adjustments.
- Security-related system configuration.
- Temporary file cleanup.
- Windows Update cache cleanup.
- SSD TRIM management.
- Reserved Storage management.

### System Monitoring

Monitor system resource usage through an integrated real-time dashboard.

- CPU usage monitoring.
- GPU usage monitoring.
- RAM consumption tracking.
- Disk activity monitoring.
- Top-memory process monitoring.
- Startup application management.
- Process management interface.

### Built-in Tools & Diagnostics

Access essential Windows utilities directly from one application.

- Over 50 built-in Windows shortcuts.
- System diagnostic tests.
- System File Checker (SFC).
- DISM system image repair.
- Disk checking utilities.
- Network reset tools.
- Windows application updates through `winget`.
- One-click access to common system maintenance operations.

### Background Operation & Automation

Designed to run efficiently without interrupting everyday desktop usage.

- Minimize to the Windows system tray.
- Optional automatic startup with Windows.
- Background operation.
- Single-prompt administrator elevation setup.
- Automated installation through `Installa.bat`.
- GitHub Actions workflow for building standalone Windows installers.

## Tech Stack

| Component | Technology |
|---|---|
| Desktop Framework | Tauri |
| Backend | Rust |
| Frontend | Web Technologies |
| Operating System | Windows |
| System Customization | Windows APIs |
| System Monitoring | Windows System Interfaces |
| Application Updates | winget |
| Installer | Windows Batch Scripts |
| Build Automation | GitHub Actions |

## Installation

### Windows

1. Download the latest release from GitHub.
2. Run the standalone Windows installer.
3. Follow the installation instructions.
4. Launch BlackBone Glass.
5. Grant administrator permissions when requested to enable system-level customization features.

### Building from Source

BlackBone Glass includes an automated installation and build workflow.

1. Clone the repository.
2. Open the project directory.
3. Run `Installa.bat`.
4. Allow the required dependencies and build tools to be configured.
5. Build the Windows application using the provided workflow.

The GitHub Actions workflow can also be used to generate a standalone Windows `.exe` installer.

## Requirements

- Windows 10 or Windows 11.
- Administrator permissions for certain system modifications.
- Compatible graphics hardware for supported visual effects.
- Sufficient disk space for installation and build dependencies.

Some customization and optimization features may vary depending on the Windows version and system configuration.

## Safety & Reversibility

BlackBone Glass is designed with reversible system customization in mind.

- Individual tweaks can be restored.
- Original system settings can be backed up and recovered.
- Administrative permissions are requested when necessary.
- Reboot requirements are indicated where applicable.

System-level modifications may affect Windows behavior. Review individual changes before applying them.

## Project Goals

BlackBone Glass aims to combine Windows visual customization, system optimization, privacy controls, and diagnostic utilities into one lightweight desktop application.

Instead of relying on multiple separate utilities, users can manage their desktop appearance and essential system settings through a unified interface.

The goal is to make Windows more customizable, visually appealing, and easier to manage without sacrificing control over the underlying system.

## License

See the repository's LICENSE file for licensing information.

# BlackBone Vocaloid

**BlackBone Vocaloid** is a next-generation AI singing synthesizer and vocal production suite built for the BlackBone ecosystem. It combines traditional UTAU sample-based voicebanks with modern neural singing synthesis, providing a complete local workflow for song analysis, lyric transcription, voicebank management, and expressive vocal generation.

Designed for producers, cover artists, and voicebank creators, BlackBone Vocaloid transforms songs into editable musical data and uses custom voicebanks and AI models to generate natural-sounding singing performances.

## Features

### Automated Song Import & Analysis
- Import vocal tracks or complete songs for automatic musical analysis.
- Extract pitch contours, note timing, and vocal phrasing.
- Convert detected melodies into editable musical data.
- Automatically transcribe sung lyrics using integrated Whisper ASR.
- Support for Whisper Small, Medium, and Large-v3 models.
- Dedicated language selection, including English and Italian, for more accurate lyric recognition and phonetic alignment.

### UTAU & SVPK Voicebank Support
- Import complete UTAU voicebanks and `.svpk` archives.
- Advanced `oto.ini` parsing with support for multi-word aliases.
- Preserve multiple `.wav` samples and vocal variations across pitch ranges.
- Automatically resolve nested folders and voicebank structures inside ZIP packages.
- Intelligent Grapheme-to-Phoneme (G2P) adaptation based on the active voicebank's native language.

### Hybrid Neural Singing Synthesis
- DiffSinger integration for neural singing generation.
- RVC-based timbre inference for voice conversion.
- Support for expressive vocal rendering using custom voicebanks.
- Controls for vibrato, pitch transitions, and vocal tone.
- Combine sample-based voicebank data with modern neural synthesis techniques.

### Studio Workflow
- Fully local workflow without requiring external cloud services.
- Simple startup through `start.bat`.
- Switch between available Whisper ASR models.
- Preview phonetic labels and pronunciation mappings.
- Audition imported voicebanks.
- Edit and iterate on vocal arrangements through an integrated studio interface.

## Technology Stack

| Component | Technology |
|---|---|
| Speech Recognition | Whisper ASR |
| Singing Synthesis | DiffSinger |
| Voice Conversion | RVC |
| Voicebanks | UTAU, SVPK |
| Phonetic Processing | G2P, oto.ini |
| Audio Processing | Python-based audio pipeline |
| Runtime | Local inference |
| Launcher | Windows Batch (`start.bat`) |

## Installation

1. Download or clone the BlackBone Vocaloid project.
2. Extract the project files.
3. Run `start.bat`.
4. Allow the application to initialize its required components and models.
5. Import a song or voicebank and start creating.

## Requirements

- Windows PC.
- Python environment compatible with the project's dependencies.
- Sufficient storage for voicebanks and AI models.
- Recommended NVIDIA GPU for accelerated neural inference.
- Internet connection may be required for initial model downloads.
