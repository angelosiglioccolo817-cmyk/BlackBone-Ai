from flask import Flask, render_template, request, jsonify, send_from_directory
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from datetime import datetime
from urllib.parse import quote, urlencode, urlsplit
import urllib.request
import hashlib
import tempfile
import threading, uuid, json, os, subprocess, time, shutil, sys, re, queue, ctypes
from discord_presence import APPLICATION_ID_PATTERN, DiscordPresenceManager

if os.name == "nt":
    _orig_subprocess_run = subprocess.run
    _orig_subprocess_popen = subprocess.Popen
    def _subprocess_run(*args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        return _orig_subprocess_run(*args, **kwargs)
    def _subprocess_popen(*args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        return _orig_subprocess_popen(*args, **kwargs)
    subprocess.run = _subprocess_run
    subprocess.Popen = _subprocess_popen

if getattr(sys, "frozen", False):
    BASE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BlackBone Video AI"
    RESOURCE_BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    BASE.mkdir(parents=True, exist_ok=True)
    for _resource in (
        "wan_discovery.py",
        "wan_adapter.py",
        "model_download_runner.py",
        "standalone_runner.py",
        "requirements-standalone.txt",
    ):
        _source = RESOURCE_BASE / _resource
        if not _source.is_file():
            raise FileNotFoundError(f"Risorsa inclusa nell'app non trovata: {_source}")
        shutil.copy2(_source, BASE / _resource)
else:
    BASE = Path(__file__).resolve().parent
    RESOURCE_BASE = BASE
OUTPUTS = BASE / "outputs"
INPUTS = BASE / "inputs"
OUTPUTS.mkdir(exist_ok=True)
INPUTS.mkdir(exist_ok=True)
CONFIG_PATH = BASE / "config.json"
QUEUE_STATE_PATH = BASE / "queue_state.json"
CURRENT_VERSION = "4.00"
GITHUB_RELEASES_API = "https://api.github.com/repos/angelosiglioccolo817-cmyk/BlackBone-Ai-cover/releases"
MODEL_INVENTORY_PATH = BASE / "model_inventory.json"
STANDALONE_DATA_DIR = (
    Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BlackBone Video AI" / "Standalone"
    if os.name == "nt"
    else Path.home() / ".local" / "share" / "BlackBone Video AI" / "Standalone"
)
STANDALONE_MODEL_INVENTORY_PATH = STANDALONE_DATA_DIR / "standalone_model_inventory.json"
MODEL_DOWNLOAD_RUNNER = BASE / "model_download_runner.py"
STANDALONE_RUNNER = BASE / "standalone_runner.py"
STANDALONE_REQUIREMENTS = BASE / "requirements-standalone.txt"
STANDALONE_RUNTIME_DIR = STANDALONE_DATA_DIR / "runtime"
STANDALONE_MODELS_DIR = STANDALONE_DATA_DIR / "models"
STANDALONE_MODEL_API = "https://huggingface.co/api/models"
STANDALONE_SIZE_LOOKUP_LIMIT = 32
STANDALONE_DOWNLOAD_EXTENSIONS = {
    ".json",
    ".safetensors",
    ".model",
    ".txt",
    ".tiktoken",
    ".vocab",
    ".merges",
}
STANDALONE_PIPELINES = {
    "WanPipeline": {"text-to-video"},
    "WanImageToVideoPipeline": {"image-to-video"},
    "LTXPipeline": {"text-to-video"},
    "LTXImageToVideoPipeline": {"image-to-video"},
    "CogVideoXPipeline": {"text-to-video"},
    "CogVideoXImageToVideoPipeline": {"image-to-video"},
}
STANDALONE_RUNTIME_PYTHON = (
    STANDALONE_RUNTIME_DIR / "Scripts" / "python.exe"
    if os.name == "nt"
    else STANDALONE_RUNTIME_DIR / "bin" / "python"
)
app = Flask(
    __name__,
    template_folder=str(RESOURCE_BASE / "templates"),
    static_folder=str(RESOURCE_BASE / "static"),
)
lock = threading.Lock()
job_condition = threading.Condition(lock)
state_lock = threading.Lock()
jobs = []
completed_output_dirs = {}
cached_video_hashes = {}
model_download_lock = threading.Lock()
model_downloads = {}
standalone_setup_lock = threading.Lock()
standalone_setup = {"status": "idle", "progress": 0, "message": "Runtime non configurato"}
update_installer_lock = threading.Lock()
pending_update_installer = None
update_shutdown_callback = None
standalone_size_cache_lock = threading.Lock()
standalone_size_cache = {}
standalone_download_manifest_cache = {}

# Risoluzioni realmente accettate da WanGP (shared/resolutions.py): evita che
# l'adapter invii combinazioni che il motore deve ricostruire a runtime.
ALLOWED_RESOLUTIONS = (
    "832x480", "480x832", "832x624", "624x832", "960x544", "544x960",
    "1280x720", "720x1280", "1024x1024", "1920x1088", "1088x1920",
)
ALLOWED_FPS = (16, 24, 30)
MIN_STEPS = 1
MAX_STEPS = 100
MIN_DURATION = 1.0
MAX_DURATION = 20.0
MIN_GUIDANCE = 0.0
MAX_GUIDANCE = 20.0
MAX_SEED = 2147483647
PROBE_TIMEOUT_SECONDS = 90
PROBE_SUCCESS_TTL = 300
PROBE_FAILURE_TTL = 60
STALE_INPUT_AGE_SECONDS = 24 * 3600
probe_cache = {}


def purge_stale_inputs(max_age_seconds=STALE_INPUT_AGE_SECONDS):
    """Rimuove gli upload e i file di richiesta lasciati da sessioni/crash precedenti.

    All'avvio la coda dei lavori è vuota: nessun upload può servire un job in corso,
    quindi ogni file presente in inputs/ è un residuo e può essere rimosso.
    """
    now = time.time()
    removed = 0
    try:
        entries = list(INPUTS.iterdir())
    except OSError as exc:
        app.logger.warning("Impossibile leggere la cartella degli input: %s", exc)
        return 0
    for entry in entries:
        try:
            if not entry.is_file():
                continue
            if max_age_seconds is not None and now - entry.stat().st_mtime < max_age_seconds:
                continue
            entry.unlink()
            removed += 1
        except OSError as exc:
            app.logger.warning("Impossibile rimuovere il file temporaneo %s: %s", entry, exc)
    return removed


def _probe_video_details(path):
    """Legge dimensioni e durata reali del video tramite ffprobe, se disponibile.

    WanGP arrotonda le risoluzioni a multipli di 32 e, in image-to-video, segue il
    formato dell'immagine sorgente: la UI deve mostrare il file realmente prodotto.
    """
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        proc = subprocess.run(
            [exe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height,r_frame_rate",
             "-show_entries", "format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            return None
        payload = json.loads(proc.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    streams = payload.get("streams") or []
    if not streams:
        return None
    stream = streams[0]
    details = {"width": stream.get("width"), "height": stream.get("height")}
    rate = str(stream.get("r_frame_rate") or "")
    fps = 0
    if "/" in rate:
        numerator, _, denominator = rate.partition("/")
        try:
            fps = float(numerator) / float(denominator) if float(denominator) else 0
        except ValueError:
            fps = 0
        if fps:
            details["fps"] = round(fps, 3)
    try:
        duration = float((payload.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration > 0:
        details["duration"] = round(duration, 2)
    try:
        frames = int(stream.get("nb_frames") or 0)
    except (TypeError, ValueError):
        frames = 0
    if not frames and duration > 0 and fps:
        frames = int(round(duration * fps))
    if frames:
        details["frames"] = frames
    return details or None


def _find_queue_video(job_id):
    """Trova il file video di un lavoro già completato (in coda o salvato in outputs)."""
    wanted = str(job_id or "").strip()
    if not wanted:
        return None
    with lock:
        for job in jobs:
            if job.get("id") != wanted:
                continue
            output = job.get("output")
            if not output or job.get("status") != "completed":
                return None
            filename = Path(str(output)).name
            directory = Path(job.get("output_dir") or output_directory()).resolve()
            candidate = directory / filename
            if candidate.is_file():
                return candidate
            return None
    for saved in saved_output_jobs():
        if saved.get("id") != wanted:
            continue
        filename = Path(str(saved.get("output", ""))).name
        with state_lock:
            directory = completed_output_dirs.get(filename)
        if not directory:
            return None
        candidate = Path(directory) / filename
        if candidate.is_file():
            return candidate
    return None


def _extract_audio_guide(video_path, target_path, target_duration=None):
    """Estrae la traccia audio del video per preservare la voce del personaggio.

    La traccia viene allineata alla durata finale attesa: ritagliata se è più lunga,
    completata con silenzio se il video sorgente è più corto.
    """
    exe = shutil.which("ffmpeg")
    if not exe:
        return None
    command = [exe, "-y", "-i", str(video_path), "-vn", "-acodec", "pcm_s16le", "-ar", "48000"]
    if target_duration and float(target_duration) > 0:
        command += ["-af", "apad", "-t", f"{float(target_duration):.3f}"]
    command.append(str(target_path))
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=120,
                              encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not Path(target_path).is_file():
        return None
    return Path(target_path)


def _postprocess_video(video_path, params):
    if not params.get("apply_postprocessing"):
        return video_path
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("Il post-processing richiesto necessita di FFmpeg, ma non è installato o non è nel PATH.")

    codecs = {
        "h264": ("libx264", "mp4", "aac"),
        "h265": ("libx265", "mp4", "aac"),
        "vp9": ("libvpx-vp9", "webm", "libopus"),
    }
    codec_name = str(params.get("codec") or "h264")
    if codec_name not in codecs:
        raise RuntimeError(f"Codec di post-processing non supportato: {codec_name}.")
    video_codec, extension, audio_codec = codecs[codec_name]
    output_path = video_path.with_name(f"{video_path.stem}_processed.{extension}")
    temporary_path = output_path.with_name(f".{output_path.stem}.tmp.{extension}")
    filters = []
    if params.get("upscale") == "2x":
        filters.append("scale=iw*2:ih*2:flags=lanczos")
    if params.get("interpolation") == "2x":
        target_fps = max(1, int(params.get("fps", 24)) * 2)
        filters.append(f"minterpolate=fps={target_fps}:mi_mode=mci")

    bitrate = max(1, min(50, int(params.get("bitrate_mbps", 8))))
    quality = max(0, min(51, int(params.get("encode_quality", 23))))
    command = [
        ffmpeg, "-y", "-i", str(video_path),
        "-map", "0:v:0", "-map", "0:a?",
    ]
    if filters:
        command.extend(["-vf", ",".join(filters)])
    command.extend([
        "-c:v", video_codec, "-pix_fmt", "yuv420p", "-crf", str(quality),
        "-b:v", f"{bitrate}M", "-maxrate", f"{bitrate}M",
        "-bufsize", f"{bitrate * 2}M", "-c:a", audio_codec,
    ])
    if extension == "mp4":
        command.extend(["-movflags", "+faststart"])
    command.append(str(temporary_path))
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=3600,
            encoding="utf-8", errors="replace",
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()[-1200:]
            raise RuntimeError(f"FFmpeg non è riuscito ad applicare il post-processing: {detail}")
        if not temporary_path.is_file() or temporary_path.stat().st_size == 0:
            raise RuntimeError("FFmpeg ha terminato senza produrre un video post-processato valido.")
        temporary_path.replace(output_path)
        if video_path.resolve() != output_path.resolve():
            video_path.unlink(missing_ok=True)
        return output_path
    finally:
        temporary_path.unlink(missing_ok=True)


def _plan_source_frames(mode, duration, fps, source_details, keep_source_frames):
    """Calcola quanti frame del sorgente tenere e quanti generarne.

    WanGP compone il video finale mettendo i frame del sorgente davanti a quelli
    generati: per ottenere una durata finale precisa bisogna togliere dal calcolo
    i frame che arrivano dal video caricato.
    """
    source_frames = int((source_details or {}).get("frames") or 0)
    source_fps = float((source_details or {}).get("fps") or 0)
    source_duration = float((source_details or {}).get("duration") or 0)
    if not source_frames and source_duration and fps:
        source_frames = int(round(source_duration * fps))
    if source_fps and fps and source_fps > 0:
        # WanGP ricampiona il sorgente al frame rate richiesto.
        source_frames = int(round(source_frames / source_fps * fps))
    if not source_frames:
        return {
            "error": "Non riesco a leggere la durata del video sorgente. Usa un file MP4/WebM leggibile da ffprobe."
        }
    if mode == "video-continuation":
        kept = keep_source_frames if keep_source_frames > 0 else min(source_frames, 25)
        kept = max(1, min(kept, source_frames))
        generated = max(1, int(round(duration * fps)) + 1)
        total = kept + generated
    else:
        kept = keep_source_frames if keep_source_frames > 0 else source_frames
        kept = max(1, min(kept, source_frames))
        target_total = max(1, int(round(duration * fps)) + 1)
        generated = max(1, target_total - kept + 1)
        total = kept + generated
    return {
        "params": {
            "video_length_frames": generated,
            "keep_frames_video_source": kept,
            "source_frames": kept,
            "source_duration": round(source_duration, 2) if source_duration else round(kept / fps, 2),
            "source_total_frames": total,
            "source_total_duration": round(total / fps, 2) if fps else 0
        }
    }


def _clamp_int(value, default, minimum, maximum):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, number))


def _clamp_float(value, default, minimum, maximum):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return max(minimum, min(maximum, number))


def _normalize_resolution(payload):
    raw = str(payload.get("resolution") or "").strip().lower()
    if not raw:
        width = _clamp_int(payload.get("width"), 832, 16, 4096)
        height = _clamp_int(payload.get("height"), 480, 16, 4096)
        raw = f"{width}x{height}"
    if raw not in ALLOWED_RESOLUTIONS:
        return None
    return raw


def _model_supports_mode(model_type, mode):
    """True/False quando il catalogo è noto, None quando non è verificabile."""
    if not model_type or not MODEL_INVENTORY_PATH.exists():
        return None
    try:
        data = json.loads(MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    models = data.get("models")
    if not isinstance(models, list):
        return None
    model = next((item for item in models if isinstance(item, dict) and item.get("id") == model_type), None)
    if model is None:
        return None
    capabilities = model.get("capabilities")
    if not isinstance(capabilities, dict):
        capabilities = {}
    if mode == "character-swap":
        # Serve una foto di riferimento da seguire con un video di controllo:
        # entrambi i supporti devono essere dichiarati dal modello.
        return capabilities.get("reference_images") is True and capabilities.get("control_video") is True
    capability = {
        "text-to-video": "text_to_video",
        "image-to-video": "image_to_video",
        "video-to-video": "video_to_video",
        "video-continuation": "video_continuation",
    }.get(mode)
    if capability and isinstance(capabilities.get(capability), bool):
        return capabilities[capability]
    inputs = model.get("inputs")
    if isinstance(inputs, list) and inputs:
        return ("image" if mode == "image-to-video" else "video") in inputs
    return None


def _standalone_model_directory(model_id):
    if not isinstance(model_id, str) or not re.fullmatch(
        r"[A-Za-z0-9._-]{1,96}/[A-Za-z0-9._-]{1,96}", model_id
    ):
        raise ValueError("ID del modello Hugging Face non valido.")
    owner, repository = model_id.split("/", 1)
    return STANDALONE_MODELS_DIR / f"{owner}--{repository}"


def _standalone_model_record(model_id):
    if not STANDALONE_MODEL_INVENTORY_PATH.is_file():
        return None
    try:
        inventory = json.loads(STANDALONE_MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    models = inventory.get("models")
    if not isinstance(models, list):
        return None
    model = next(
        (model for model in models if isinstance(model, dict) and model.get("id") == model_id),
        None,
    )
    if model is not None:
        try:
            model["installed"] = _standalone_model_is_complete(
                model, _standalone_model_directory(model_id)
            )
        except (OSError, ValueError, TypeError):
            model["installed"] = False
    return model


def _model_supports_mode_for_record(model, mode):
    capability = {
        "text-to-video": "text_to_video",
        "image-to-video": "image_to_video",
        "video-to-video": "video_to_video",
        "video-continuation": "video_continuation",
        "character-swap": "reference_images",
    }.get(mode)
    capabilities = model.get("capabilities")
    return capabilities.get(capability) if capability and isinstance(capabilities, dict) else False


def _standalone_runtime_available():
    if not STANDALONE_RUNTIME_PYTHON.is_file():
        return False
    try:
        result = subprocess.run(
            [
                str(STANDALONE_RUNTIME_PYTHON),
                "-c",
                "import importlib.util,sys; mods=('torch','diffusers','transformers','accelerate','huggingface_hub','safetensors','imageio'); missing=[m for m in mods if importlib.util.find_spec(m) is None]; print(','.join(missing)); sys.exit(bool(missing))",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            encoding="utf-8",
            errors="replace",
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        app.logger.warning("Impossibile verificare il runtime Standalone: %s", exc)
        return False


def _standalone_python_candidates():
    for executable in _candidate_python_paths():
        try:
            result = subprocess.run(
                [
                    executable,
                    "-c",
                    "import sys; print('%d.%d' % sys.version_info[:2]); sys.exit(not (sys.version_info >= (3, 10) and sys.version_info < (3, 14)))",
                ],
                capture_output=True,
                text=True,
                timeout=8,
                encoding="utf-8",
                errors="replace",
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0:
            yield executable


def _run_standalone_setup():
    with standalone_setup_lock:
        standalone_setup.update(status="running", progress=2, message="Ricerca di Python 3.10–3.13…")
    try:
        base_python = next(_standalone_python_candidates(), None)
        if not STANDALONE_RUNTIME_PYTHON.is_file():
            if not base_python:
                raise RuntimeError("Installa Python 3.10, 3.11, 3.12 o 3.13 da python.org e riprova.")
            STANDALONE_RUNTIME_DIR.parent.mkdir(parents=True, exist_ok=True)
            create = subprocess.run(
                [base_python, "-m", "venv", str(STANDALONE_RUNTIME_DIR)],
                capture_output=True,
                text=True,
                timeout=180,
                encoding="utf-8",
                errors="replace",
            )
            if create.returncode:
                raise RuntimeError((create.stderr or create.stdout or "Creazione ambiente Python non riuscita.")[-1200:])
        if not STANDALONE_REQUIREMENTS.is_file():
            raise RuntimeError("File requirements-standalone.txt non trovato nell'applicazione.")
        command = [
            str(STANDALONE_RUNTIME_PYTHON),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            str(STANDALONE_REQUIREMENTS),
        ]
        process = subprocess.Popen(
            command,
            cwd=str(BASE),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        output = []
        with standalone_setup_lock:
            standalone_setup.update(progress=5, message="Installazione runtime PyTorch e Diffusers…")
        for line in iter(process.stdout.readline, ""):
            clean = line.strip()
            if clean:
                output.append(clean)
                output = output[-30:]
                with standalone_setup_lock:
                    standalone_setup["message"] = clean[-220:]
                    standalone_setup["progress"] = 5
        return_code = process.wait()
        if return_code:
            raise RuntimeError("\n".join(output)[-1800:] or "Installazione runtime non riuscita.")
        if not _standalone_runtime_available():
            raise RuntimeError("Installazione terminata, ma mancano moduli richiesti. Riprova o controlla i log.")
        with standalone_setup_lock:
            standalone_setup.update(status="completed", progress=100, message="Runtime Standalone pronto.")
    except Exception as exc:
        app.logger.exception("Configurazione runtime Standalone non riuscita")
        with standalone_setup_lock:
            standalone_setup.update(status="error", progress=0, message=str(exc)[-1800:])


def _standalone_download_manifest(model_id, revision):
    cache_key = (model_id, revision)
    with standalone_size_cache_lock:
        if cache_key in standalone_download_manifest_cache:
            return standalone_download_manifest_cache[cache_key]

    url = (
        f"{STANDALONE_MODEL_API}/{quote(model_id, safe='/')}"
        f"/revision/{quote(revision, safe='')}?blobs=true"
    )
    request_obj = urllib.request.Request(
        url,
        headers={"User-Agent": "BlackBoneVideoAI/1.0", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request_obj, timeout=15) as response:
            details = json.loads(response.read().decode("utf-8"))
        siblings = details.get("siblings") if isinstance(details, dict) else None
        if not isinstance(siblings, list):
            raise ValueError("Hugging Face non ha restituito la lista dei file del modello.")
        files = [
            item
            for item in siblings
            if isinstance(item, dict)
            and Path(str(item.get("rfilename", ""))).suffix.lower()
            in STANDALONE_DOWNLOAD_EXTENSIONS
        ]
        if not files or any(not isinstance(item.get("size"), int) for item in files):
            raise ValueError("La dimensione di uno o più file scaricabili non è disponibile.")
        manifest = [
            {"path": item["rfilename"], "size": item["size"]}
            for item in files
            if isinstance(item.get("rfilename"), str)
            and item["size"] >= 0
            and not Path(item["rfilename"]).is_absolute()
            and ".." not in Path(item["rfilename"]).parts
        ]
        if len(manifest) != len(files) or sum(item["size"] for item in manifest) <= 0:
            raise ValueError("La dimensione complessiva dei file del modello non è valida.")
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        app.logger.warning(
            "Dimensione esatta non disponibile per il modello Standalone %s: %s",
            model_id,
            exc,
        )
        return None

    with standalone_size_cache_lock:
        standalone_download_manifest_cache[cache_key] = manifest
        standalone_size_cache[cache_key] = sum(item["size"] for item in manifest)
    return manifest


def _standalone_download_size(model_id, revision):
    manifest = _standalone_download_manifest(model_id, revision)
    return sum(item["size"] for item in manifest) if manifest else None


def _standalone_model_is_complete(model, model_dir):
    try:
        download_cache = model_dir / ".cache" / "huggingface" / "download"
        if download_cache.is_dir() and next(download_cache.rglob("*.incomplete"), None):
            return False
        model_index = json.loads((model_dir / "model_index.json").read_text(encoding="utf-8"))
        if not isinstance(model_index, dict) or model_index.get("_class_name") != model.get("pipeline"):
            return False
        manifest = model.get("download_files")
        if not isinstance(manifest, list) or not manifest:
            return True
        for item in manifest:
            if not isinstance(item, dict) or not isinstance(item.get("path"), str):
                return False
            relative_path = Path(item["path"])
            expected_size = item.get("size")
            if (
                relative_path.is_absolute()
                or ".." in relative_path.parts
                or not isinstance(expected_size, int)
                or expected_size < 0
            ):
                return False
            file_path = model_dir / relative_path
            if not file_path.is_file() or file_path.stat().st_size != expected_size:
                return False
        return True
    except (OSError, ValueError, TypeError):
        return False


def _next_standalone_catalog_page(link_header):
    match = re.search(r'<([^>]+)>\s*;\s*rel="?next"?', str(link_header or ""), re.IGNORECASE)
    if not match:
        return None
    next_url = match.group(1)
    parsed_url = urlsplit(next_url)
    if parsed_url.scheme != "https" or parsed_url.netloc.lower() != "huggingface.co":
        raise RuntimeError("Hugging Face ha restituito un collegamento di paginazione non valido.")
    if parsed_url.path != "/api/models":
        raise RuntimeError("Hugging Face ha restituito una pagina di catalogo non valida.")
    return next_url


def _deduplicate_standalone_models(models):
    models_by_name = {}

    def popularity(model):
        downloads = model.get("downloads")
        likes = model.get("likes")
        return (
            downloads if isinstance(downloads, (int, float)) else 0,
            likes if isinstance(likes, (int, float)) else 0,
        )

    ordered_models = sorted(
        (model for model in models if isinstance(model, dict)),
        key=popularity,
        reverse=True,
    )
    for model in ordered_models:
        name = re.sub(
            r"\s+",
            " ",
            str(model.get("name") or model.get("id") or "").strip(),
        ).casefold()
        if name and name not in models_by_name:
            models_by_name[name] = model
    return list(models_by_name.values())


def _fetch_standalone_catalog(search_query=""):
    by_id = {}
    headers = {"User-Agent": "BlackBoneVideoAI/1.0", "Accept": "application/json"}
    search_query = str(search_query or "").strip()[:100]
    for pipeline_tag in ("text-to-video", "image-to-video"):
        query = {
            "pipeline_tag": pipeline_tag,
            "filter": "diffusers",
            "sort": "downloads",
            "direction": "-1",
            "limit": "100",
        }
        if search_query:
            query["search"] = search_query
        next_url = f"{STANDALONE_MODEL_API}?{urlencode(query)}"
        visited_pages = set()
        while next_url:
            if next_url in visited_pages:
                raise RuntimeError("Hugging Face ha restituito una paginazione circolare.")
            visited_pages.add(next_url)
            request_obj = urllib.request.Request(next_url, headers=headers)
            try:
                with urllib.request.urlopen(request_obj, timeout=30) as response:
                    results = json.loads(response.read().decode("utf-8"))
                    link_header = response.headers.get("Link")
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                raise RuntimeError(f"Ricerca Hugging Face non riuscita: {exc}") from exc
            if not isinstance(results, list):
                raise RuntimeError("Hugging Face ha restituito un catalogo non valido.")
            for entry in results:
                if not isinstance(entry, dict) or entry.get("library_name") != "diffusers":
                    continue
                model_id = entry.get("id")
                tags = entry.get("tags")
                if not isinstance(model_id, str) or not isinstance(tags, list):
                    continue
                if entry.get("private") or entry.get("disabled") or entry.get("gated"):
                    continue
                if "safetensors" not in tags:
                    continue
                pipeline_name = next(
                    (
                        tag.split(":", 1)[1]
                        for tag in tags
                        if isinstance(tag, str)
                        and tag.startswith("diffusers:")
                        and tag.split(":", 1)[1] in STANDALONE_PIPELINES
                    ),
                    None,
                )
                if pipeline_name is None:
                    continue
                capabilities = STANDALONE_PIPELINES[pipeline_name]
                existing_model = by_id.get(model_id)
                if existing_model and existing_model["pipeline"] != pipeline_name:
                    continue
                model = by_id.setdefault(
                    model_id,
                    {
                        "id": model_id,
                        "name": model_id.rsplit("/", 1)[-1].replace("-", " "),
                        "family": pipeline_name.removesuffix("Pipeline"),
                        "inputs": [],
                        "capabilities": {
                            "text_to_video": False,
                            "image_to_video": False,
                            "video_to_video": False,
                            "video_continuation": False,
                        },
                        "pipeline": pipeline_name,
                        "revision": str(entry.get("sha") or "main"),
                        "downloads": 0,
                        "likes": 0,
                        "catalogued": True,
                        "engine": "standalone",
                    },
                )
                model["revision"] = str(entry.get("sha") or model.get("revision") or "main")
                for capability in capabilities:
                    model["capabilities"][
                        "text_to_video" if capability == "text-to-video" else "image_to_video"
                    ] = True
                    media = "text" if capability == "text-to-video" else "image"
                    if media not in model["inputs"]:
                        model["inputs"].append(media)
                model["downloads"] = max(
                    int(model["downloads"]), int(entry.get("downloads") or 0)
                )
                model["likes"] = max(int(model["likes"]), int(entry.get("likes") or 0))
                license_tag = next(
                    (
                        tag.split(":", 1)[1]
                        for tag in tags
                        if isinstance(tag, str) and tag.startswith("license:")
                    ),
                    None,
                )
                if license_tag:
                    model["license"] = license_tag
                model["url"] = f"https://huggingface.co/{model_id}"
            next_url = _next_standalone_catalog_page(link_header)

    models = _deduplicate_standalone_models(by_id.values())
    cached_models = {}
    if STANDALONE_MODEL_INVENTORY_PATH.is_file():
        try:
            saved_catalog = json.loads(
                STANDALONE_MODEL_INVENTORY_PATH.read_text(encoding="utf-8")
            )
            saved_models = saved_catalog.get("models") if isinstance(saved_catalog, dict) else None
            if not isinstance(saved_models, list):
                raise ValueError("Il catalogo salvato non contiene una lista valida di modelli.")
            for saved_model in saved_models:
                if isinstance(saved_model, dict) and isinstance(saved_model.get("id"), str):
                    cached_models[
                        (saved_model["id"], str(saved_model.get("revision") or "main"))
                    ] = saved_model
        except (OSError, ValueError, TypeError) as exc:
            app.logger.warning("Impossibile riutilizzare le dimensioni modelli salvate: %s", exc)

    pending_manifest_lookups = {}
    for model in models:
        cache_key = (model["id"], model["revision"])
        saved_model = cached_models.get(cache_key, {})
        saved_manifest = saved_model.get("download_files")
        if isinstance(saved_manifest, list) and saved_manifest:
            model["download_files"] = saved_manifest
            saved_size = saved_model.get("download_size_bytes")
            if isinstance(saved_size, int) and saved_size > 0:
                model["download_size_bytes"] = saved_size
                model["download_size_is_estimate"] = False
        elif len(pending_manifest_lookups) < STANDALONE_SIZE_LOOKUP_LIMIT:
            pending_manifest_lookups[cache_key] = model

    if pending_manifest_lookups:
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {
                executor.submit(_standalone_download_manifest, model_id, revision): model
                for (model_id, revision), model in pending_manifest_lookups.items()
            }
            for future in as_completed(futures):
                model = futures[future]
                manifest = future.result()
                if manifest:
                    size_bytes = sum(item["size"] for item in manifest)
                    model["download_files"] = manifest
                    model["download_size_bytes"] = size_bytes
                    model["download_size_is_estimate"] = False
                else:
                    saved_size = cached_models.get(
                        (model["id"], model["revision"]), {}
                    ).get("download_size_bytes")
                    if isinstance(saved_size, int) and saved_size > 0:
                        model["download_size_bytes"] = saved_size
                        model["download_size_is_estimate"] = False

    for model in models:
        try:
            model_dir = _standalone_model_directory(model["id"])
            installed = _standalone_model_is_complete(model, model_dir)
            model["installed"] = installed
            model["availability"] = installed
        except (OSError, ValueError, TypeError):
            model["installed"] = False
            model["availability"] = False
    return {
        "ok": True,
        "engine": "standalone",
        "models": models,
        "scanned_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _save_standalone_catalog(data):
    STANDALONE_MODEL_INVENTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = STANDALONE_MODEL_INVENTORY_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_path.replace(STANDALONE_MODEL_INVENTORY_PATH)


def _update_saved_standalone_model(model_id):
    data = json.loads(STANDALONE_MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
    models = data.get("models")
    if not isinstance(models, list):
        raise ValueError("Il catalogo Standalone salvato non contiene una lista valida.")
    model = next((item for item in models if item.get("id") == model_id), None)
    if model is None:
        raise ValueError("Il modello non è più presente nel catalogo Standalone.")
    if not _standalone_model_is_complete(model, _standalone_model_directory(model_id)):
        raise RuntimeError("Il download è terminato, ma mancano file del modello o non sono completi.")
    model["installed"] = True
    model["availability"] = True
    data["scanned_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    _save_standalone_catalog(data)

def load_dismissed_outputs():
    if not QUEUE_STATE_PATH.exists():
        return set()
    try:
        state = json.loads(QUEUE_STATE_PATH.read_text(encoding="utf-8"))
        return {
            (str(item["path"]), int(item["size"]), int(item["modified_ns"]))
            for item in state.get("dismissed_outputs", [])
        }
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        app.logger.warning("Impossibile caricare lo stato della coda: %s", exc)
        return set()

dismissed_outputs = load_dismissed_outputs()

DEFAULT_CONFIG = {
    "app_name": "BlackBone Video AI",
    "engine": "wan2gp",
    "wan2gp_url": "http://127.0.0.1:7860",
    "wan_root": "",
    "wan_python": "",
    "wan_model_type": "",
    "default_model": "",
    "prompt": "",
    "negative_prompt": "",
    "output_dir": str(OUTPUTS),
    "max_concurrent": 1,
    "theme_accent": "#b45cff",
    "ui_theme": "orb",
    "discord_application_id": "1569417004979327156",
}

def _looks_like_wangp(path):
    try:
        p = Path(path)
        return p.is_dir() and ((p / "wgp.py").exists() or (p / "gradio_server.py").exists())
    except Exception:
        return False


def _is_windows_store_python(path):
    return "windowsapps" in str(path).replace("/", "\\").casefold()


def _is_virtual_environment_python(path):
    executable = Path(path)
    if executable.parent.name.casefold() in {"scripts", "bin"}:
        environment_root = executable.parent.parent
    else:
        environment_root = executable.parent
    return (
        (environment_root / "pyvenv.cfg").is_file()
        or (environment_root / "conda-meta").is_dir()
    )


def _wangp_search_roots():
    home = Path.home()
    roots = [home]
    for value in (os.environ.get("PINOKIO_HOME"), os.environ.get("PINOKIO_ROOT")):
        if value:
            roots.append(Path(value).expanduser())
    roots.extend([
        home / "pinokio",
        home / "pinokio" / "api",
        home / "pinokio" / "apps",
        home / "pinokio" / "app-data",
        home / "AppData" / "Roaming" / "Pinokio",
        home / "AppData" / "Roaming" / "pinokio",
        home / "AppData" / "Roaming" / "pinokio" / "apps",
        home / "AppData" / "Local" / "Programs" / "Pinokio",
        home / "AppData" / "Local" / "pinokio",
        home / "AppData" / "Local" / "pinokio" / "apps",
        home / "Documents" / "Pinokio",
        Path("C:/AI"),
        Path("C:/Pinokio"),
        Path("D:/AI"),
        Path("D:/Pinokio"),
        Path("E:/AI"),
        Path("E:/Pinokio"),
    ])
    if os.name == "nt":
        try:
            drive_mask = ctypes.windll.kernel32.GetLogicalDrives()
        except (AttributeError, OSError):
            drive_mask = 0
        if drive_mask:
            roots.extend(
                Path(f"{chr(ord('A') + index)}:/")
                for index in range(26)
                if drive_mask & (1 << index)
            )
        else:
            roots.extend(Path(f"{letter}:/") for letter in "CDEFGHIJKLMNOPQRSTUVWXYZ")
    else:
        roots.append(Path("/"))
    unique = {}
    for root in roots:
        try:
            if root.is_dir():
                unique.setdefault(str(root.resolve()).casefold(), root.resolve())
        except (OSError, RuntimeError):
            continue
    return list(unique.values())


def _scan_wangp_roots(search_root, visited_directories, max_depth=7, max_directories=5000, deadline=None):
    skipped = {
        "$recycle.bin", "system volume information", "windows",
        "program files", "program files (x86)", "programdata", "node_modules",
        ".git", "__pycache__", "ckpts", "checkpoints", "models", "outputs",
    }
    home = Path.home().resolve()
    visited = 0
    try:
        search_root = search_root.resolve()
        for current, directories, _ in os.walk(search_root, topdown=True, followlinks=False):
            if deadline is not None and time.monotonic() > deadline:
                app.logger.info("Scansione WanGP interrotta: budget di tempo esaurito in %s", search_root)
                return
            current_path = Path(current)
            try:
                relative = current_path.relative_to(search_root)
                depth = len(relative.parts)
            except ValueError:
                directories[:] = []
                continue
            current_key = os.path.normcase(str(current_path))
            if current_key in visited_directories:
                directories[:] = []
                continue
            visited_directories.add(current_key)
            visited += 1
            if visited > max_directories:
                break
            if _looks_like_wangp(current_path):
                yield current_path
            if depth >= max_depth:
                directories[:] = []
                continue
            current_is_home = current_path == home
            directories[:] = sorted(
                (
                    name for name in directories
                    if name.casefold() not in skipped
                    and not (current_is_home and name.casefold() == "appdata")
                    and os.path.normcase(str(current_path / name)) not in visited_directories
                ),
                key=lambda name: (
                    not any(token in name.casefold() for token in ("wan", "pinokio", "ai")),
                    name.casefold(),
                ),
            )
    except OSError as exc:
        app.logger.debug("Impossibile esaminare il percorso WanGP %s: %s", search_root, exc)


def _candidate_wangp_roots():
    candidates = []
    cfg = read_config() if CONFIG_PATH.exists() else {}
    if cfg.get("wan_root"):
        candidates.append(Path(str(cfg["wan_root"]).strip()).expanduser())
    home = Path.home()
    for base in [home, home / "Downloads", home / "Desktop", home / "Documents", Path.cwd(), BASE]:
        for name in ["Wan2GP", "WanGP", "WanGP-main", "Wan2GP-main", "WanGP_v13.10", "Wan2GP_v13.10", "WanGP-main-main"]:
            candidates.append(base / name)
    search_roots = _wangp_search_roots()
    candidates.extend(
        root / relative
        for root in search_roots
        for relative in (
            Path("pinokio") / "api",
            Path("pinokio") / "api" / "wan2gp.git" / "app",
            Path("pinokio") / "api" / "wangp.git" / "app",
            Path("api") / "wan2gp.git" / "app",
            Path("api") / "wangp.git" / "app",
            Path("Wan2GP"),
            Path("WanGP"),
        )
    )
    seen = set()
    for c in candidates:
        key = str(c).casefold()
        if key not in seen:
            seen.add(key)
            if _looks_like_wangp(c):
                yield c.resolve()
    visited_directories = set()
    deadline = time.monotonic() + 25
    for search_root in search_roots:
        try:
            root_key = os.path.normcase(str(search_root.resolve()))
        except (OSError, RuntimeError):
            continue
        if root_key in visited_directories:
            continue
        if time.monotonic() > deadline:
            break
        # Le unità disco intere vengono scansionate in modo superficiale: la cartella
        # WanGP è quasi sempre vicina alla root o in una cartella utente.
        is_drive_root = str(search_root).casefold().endswith(":\\") or str(search_root) == "/"
        for candidate in _scan_wangp_roots(
            search_root,
            visited_directories,
            max_depth=4 if is_drive_root else 7,
            max_directories=900 if is_drive_root else 5000,
            deadline=deadline,
        ):
            key = str(candidate.resolve()).casefold()
            if key not in seen:
                seen.add(key)
                yield candidate.resolve()

def _candidate_python_paths():
    """Trova eseguibili Python di sistema già presenti sul PC (fallback se WanGP non ha un proprio ambiente dedicato)."""
    candidates = []
    for name in ("python.exe", "python3.exe", "python"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    if os.name == "nt":
        for ver in ("3.13", "3.12", "3.11", "3.10", "3.9"):
            try:
                proc = subprocess.run(
                    ["py", f"-{ver}", "-c", "import sys; print(sys.executable)"],
                    capture_output=True, text=True, timeout=5,
                    encoding="utf-8", errors="replace")
                if proc.returncode == 0:
                    exe = proc.stdout.strip()
                    if exe:
                        candidates.append(Path(exe))
            except (OSError, subprocess.SubprocessError):
                continue
    seen = set()
    for candidate in candidates:
        try:
            key = str(candidate).casefold()
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_file() and not _is_windows_store_python(key):
                yield str(candidate.resolve())
        except (OSError, RuntimeError):
            continue


def _candidate_wangp_internal_python(root):
    """Cerca eseguibili Python dentro la cartella WanGP (ambiente dedicato di WanGP)."""
    candidates = []
    try:
        root = Path(root).expanduser().resolve()
    except (OSError, RuntimeError):
        return
    for rel in (
        Path(".venv") / "Scripts" / "python.exe",
        Path(".venv") / "Scripts" / "python",
        Path(".venv") / "bin" / "python",
        Path("env_venv") / "Scripts" / "python.exe",
        Path("env_venv") / "Scripts" / "python",
        Path("env_venv") / "bin" / "python",
        Path("venv") / "Scripts" / "python.exe",
        Path("venv") / "Scripts" / "python",
        Path("venv") / "bin" / "python",
        Path("Scripts") / "python.exe",
        Path("python.exe"),
        Path("python"),
    ):
        candidates.append(root / rel)
    seen = set()
    for candidate in candidates:
        try:
            key = str(candidate).casefold()
            if key in seen:
                continue
            seen.add(key)
            if candidate.is_file() and not _is_windows_store_python(key):
                yield str(candidate.resolve())
        except (OSError, RuntimeError):
            continue


def _find_wangp_python(root):
    errors = []
    for py_exe in _candidate_wangp_internal_python(root):
        ok, detail = _probe_python(py_exe, root)
        if ok:
            return py_exe, detail, errors
        lines = detail.splitlines()
        python_version = next((line for line in lines if line.startswith("PY=")), "")
        reason = lines[-1] if lines else "Verifica PyTorch non riuscita."
        errors.append(f"{py_exe} ({python_version}): {reason}")
    for py_exe in _candidate_python_paths():
        ok, detail = _probe_python(py_exe, root)
        if ok:
            return py_exe, detail, errors
        lines = detail.splitlines()
        python_version = next((line for line in lines if line.startswith("PY=")), "")
        reason = lines[-1] if lines else "Verifica PyTorch non riuscita."
        errors.append(f"{py_exe} ({python_version}): {reason}")
    return None, "", errors


def _wangp_environment_error(errors):
    message = (
        "WanGP è stata trovata, ma l'ambiente Python di WanGP non riesce a importare PyTorch. "
        "Installa PyTorch/CUDA adatti alla GPU e le dipendenze WanGP nell'ambiente Python di WanGP."
    )
    if errors:
        message += " Diagnostica: " + " · ".join(errors[-2:])[-500:]
    return message


def _configured_wangp_python(root, configured_python):
    if not configured_python:
        return None
    try:
        configured_path = Path(configured_python).expanduser().resolve()
        if configured_path.is_file() and not _is_windows_store_python(str(configured_path)):
            return str(configured_path)
    except (OSError, RuntimeError):
        pass
    return None


def _probe_python_uncached(py_exe, root):
    if _is_windows_store_python(py_exe):
        return False, "L’alias Python di Microsoft Store (WindowsApps) non viene usato; seleziona l’ambiente Python di WanGP."
    try:
        env = _clean_env_for_python(py_exe)
        code = (
            "import sys; print('PY='+sys.version.split()[0]); "
            "import torch; print('TORCH='+torch.__version__); "
            "print('CUDA='+str(torch.cuda.is_available())); "
            "print('GPU='+(torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'nessuna CUDA')); "
            "print('VRAM_GB='+(str(round(torch.cuda.get_device_properties(0).total_memory/1024**3,1)) if torch.cuda.is_available() else '0'))"
        )
        proc = subprocess.run([py_exe, "-c", code], capture_output=True, text=True, timeout=PROBE_TIMEOUT_SECONDS, encoding="utf-8", errors="replace", env=env)
        if proc.returncode == 0 and "TORCH=" in proc.stdout:
            return True, proc.stdout.replace("\n", " · ").strip()
        output = (proc.stdout + "\n" + proc.stderr)
        if "TORCH=" not in output:
            try:
                _ensure_wangp_deps(py_exe)
                proc2 = subprocess.run([py_exe, "-c", code], capture_output=True, text=True, timeout=PROBE_TIMEOUT_SECONDS, encoding="utf-8", errors="replace", env=env)
                if proc2.returncode == 0 and "TORCH=" in proc2.stdout:
                    return True, proc2.stdout.replace("\n", " · ").strip()
                output = (proc2.stdout + "\n" + proc2.stderr)
            except Exception:
                pass
        # flash_attn opzionale: se causa crash DLL, lo disinstalla per permettere a torch di funzionare lo stesso
        if "flash_attn_2_cuda" in output or "flash_attn" in output:
            try:
                subprocess.run([py_exe, "-m", "pip", "uninstall", "-y", "flash-attn"], capture_output=True, text=True, timeout=120, env=env)
            except Exception:
                pass
        return False, output[-1000:]
    except subprocess.TimeoutExpired:
        return False, f"Import di PyTorch superiore a {PROBE_TIMEOUT_SECONDS} secondi (timeout)."
    except Exception as exc:
        return False, str(exc)


def _clean_env_for_python(py_exe):
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    py_dir = str(Path(py_exe).resolve().parent)
    env["PATH"] = py_dir + os.pathsep + env.get("PATH", "")
    return env


def _detect_cuda_version():
    """Rileva la versione CUDA disponibile da nvidia-smi (es. '12.4', '11.8', '')."""
    try:
        exe = shutil.which("nvidia-smi")
        if not exe:
            for candidate in [r"C:\Windows\System32\nvidia-smi.exe", r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"]:
                if Path(candidate).is_file():
                    exe = str(candidate)
                    break
        if not exe:
            return ""
        proc = subprocess.run([exe, "--query-gpu=driver_version", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=3, encoding="utf-8", errors="replace")
        if proc.returncode == 0 and proc.stdout.strip():
            driver = proc.stdout.strip().splitlines()[0]
            major_minor = ".".join(driver.split(".")[:2])
            return major_minor
    except Exception:
        pass
    return ""


def _torch_cuda_wheel_index(cuda_version):
    """Restituisce l'index URL PyTorch per la versione CUDA rilevata."""
    mapping = {
        "12.4": "cu124",
        "12.1": "cu121",
        "11.8": "cu118",
        "11.7": "cu117",
    }
    suffix = mapping.get(cuda_version, "cu124")
    return f"https://download.pytorch.org/whl/{suffix}"


def _ensure_wangp_deps(py_exe):
    """Installa automaticamente torch (con CUDA se rilevato), torchvision, torchaudio e flash-attn nell'ambiente di WanGP."""
    env = _clean_env_for_python(py_exe)
    cuda_version = _detect_cuda_version()
    index_url = _torch_cuda_wheel_index(cuda_version) if cuda_version else None

    install_cmd = [py_exe, "-m", "pip", "install", "--upgrade", "torch", "torchvision", "torchaudio"]
    if index_url:
        install_cmd += ["--index-url", index_url]
    subprocess.run(install_cmd, capture_output=True, text=True, timeout=900, env=env)

    subprocess.run([py_exe, "-m", "pip", "install", "--no-build-isolation", "flash-attn"], capture_output=True, text=True, timeout=900, env=env)


def _probe_python(py_exe, root):
    """Verifica PyTorch con cache: rilanciare torch è costoso (10-30 s al primo import)."""
    try:
        key = (str(Path(py_exe)).casefold(), str(Path(root)).casefold())
    except (OSError, RuntimeError):
        key = (str(py_exe).casefold(), str(root).casefold())
    now = time.time()
    cached = probe_cache.get(key)
    if cached:
        stored_at, ok, detail = cached
        ttl = PROBE_SUCCESS_TTL if ok else PROBE_FAILURE_TTL
        if now - stored_at < ttl:
            return ok, detail
    ok, detail = _probe_python_uncached(py_exe, root)
    probe_cache[key] = (now, ok, detail)
    return ok, detail

def read_config():
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            config = {**DEFAULT_CONFIG, **data}
            if config.get("engine") not in {"wan2gp", "standalone"}:
                config["engine"] = "wan2gp"
            discord_application_id = str(config.get("discord_application_id") or "").strip()
            if discord_application_id and not APPLICATION_ID_PATTERN.fullmatch(discord_application_id):
                app.logger.warning("Discord Application ID non valido: Rich Presence disattivata.")
                discord_application_id = ""
            config["discord_application_id"] = discord_application_id
            config.pop("command_template", None)
            return config
        except Exception:
            pass
    return DEFAULT_CONFIG.copy()

def write_config(data):
    current = read_config()
    current.update(data)
    CONFIG_PATH.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return current

def _absolute_output_dir(value=None):
    configured = Path(str(value or OUTPUTS)).expanduser()
    if not configured.is_absolute():
        configured = BASE / configured
    return str(configured.resolve())


def output_directory(config=None):
    config = config or read_config()
    directory = Path(_absolute_output_dir(config.get("output_dir")))
    directory.mkdir(parents=True, exist_ok=True)
    return directory

def public_job(job):
    return {k: v for k, v in job.items() if k not in {"thread", "process", "input_image", "input_media", "reference_media", "output_dir"}}

def title_from_prompt(prompt):
    """Create a compact descriptive title rather than copying the prompt verbatim."""
    text = re.sub(r"[^\w\s'-]", " ", str(prompt), flags=re.UNICODE)
    words = [w for w in re.split(r"\s+", text) if w]
    stop = {"the","a","an","and","with","in","on","at","of","to","for","is","are","il","lo","la","i","gli","le","un","una","uno","e","con","di","da","per","nel","nella","su","che","del","della"}
    chosen = [w for w in words if w.lower() not in stop][:6]
    title = " ".join(chosen).strip().capitalize()
    return (title[:56] or "Nuovo video")


def _discord_activity_snapshot():
    with lock:
        active_statuses = {"running", "paused", "stopping", "queued"}
        active_jobs = [job for job in jobs if job.get("status") in active_statuses]
        active_jobs.sort(
            key=lambda job: (
                {"running": 0, "paused": 1, "stopping": 2, "queued": 3}.get(
                    job.get("status"), 4
                ),
                job.get("started_ts", job.get("created_ts", 0)),
            )
        )
        job = dict(active_jobs[0]) if active_jobs else None
        if job is None:
            recently_finished = [
                candidate
                for candidate in jobs
                if candidate.get("status") in {"completed", "error", "stopped"}
                and time.time() - candidate.get("finished_ts", 0) <= 60
            ]
            recently_finished.sort(key=lambda candidate: candidate.get("finished_ts", 0), reverse=True)
            job = dict(recently_finished[0]) if recently_finished else None

    if job is None:
        return {
            "details": "Creazione di video con l'AI",
            "state": f"BlackBone Video AI {CURRENT_VERSION}",
            "large_image": "blackbone_logo",
            "large_text": "BlackBone Video AI",
            "small_image": "blackbone_logo",
            "small_text": "BlackBone Video AI",
        }

    params = job.get("params") or {}
    mode_labels = {
        "text-to-video": "Generazione video",
        "image-to-video": "Video da immagine",
        "video-to-video": "Modifica video",
        "video-continuation": "Continuazione video",
        "character-swap": "Sostituzione personaggio",
    }
    mode = str(params.get("mode") or "text-to-video")
    status = job.get("status")
    engine = "Standalone" if job.get("engine") == "standalone" else "WanGP"
    if status == "queued":
        details = f"{mode_labels.get(mode, 'Generazione video')} · In coda"
        state = f"{engine} · In attesa"
    elif status == "completed":
        details = "Video completato · 100%"
        state = f"{engine} · Pronto"
    elif status == "error":
        details = "Generazione non riuscita"
        state = f"{engine} · Errore"
    elif status == "stopped":
        details = "Generazione annullata"
        state = f"{engine} · Interrotta"
    else:
        progress = max(0, min(100, int(job.get("progress") or 0)))
        details = f"{mode_labels.get(mode, 'Generazione video')} · {progress}%"
        state = f"{engine} · " + (
            "In pausa" if status == "paused" else "Annullamento" if status == "stopping" else "In corso"
        )
    return {
        "details": details[:128],
        "state": state[:128],
        "large_image": "blackbone_logo",
        "large_text": "BlackBone Video AI",
        "small_image": "blackbone_logo",
        "small_text": "BlackBone Video AI",
    }


discord_presence_manager = DiscordPresenceManager(_discord_activity_snapshot, app.logger)


def start_discord_presence():
    discord_presence_manager.start(read_config().get("discord_application_id", ""))


def stop_discord_presence():
    discord_presence_manager.stop()


def output_video_directories():
    directories = [OUTPUTS, output_directory()]
    unique = {}
    for directory in directories:
        resolved = directory.resolve()
        unique[str(resolved).casefold()] = resolved
    return list(unique.values())

def saved_output_jobs(excluded_names=(), excluded_stems=()):
    excluded_names = {name.casefold() for name in excluded_names}
    excluded_stems = {str(stem).casefold() for stem in excluded_stems}
    with state_lock:
        dismissed_snapshot = set(dismissed_outputs)
    discovered = []
    video_extensions = {".mp4", ".webm", ".mov", ".mkv"}
    candidates = []
    for directory in output_video_directories():
        for path in directory.iterdir():
            if not path.is_file() or path.suffix.lower() not in video_extensions:
                continue
            try:
                file_stat = path.stat()
            except OSError as exc:
                app.logger.warning("Impossibile leggere il file video %s: %s", path, exc)
                continue
            identity = (str(path.resolve()), file_stat.st_size, file_stat.st_mtime_ns)
            if path.name.casefold() in excluded_names or identity in dismissed_snapshot:
                continue
            if path.stem.casefold() in excluded_stems:
                # File in scrittura da un job ancora in corso: l'estensione finale non è nota.
                continue
            candidates.append((path, file_stat, identity))

    groups = {}
    for candidate in candidates:
        groups.setdefault(candidate[1].st_size, []).append(candidate)
    unique_candidates = []
    for group in groups.values():
        group.sort(key=lambda candidate: (
            bool(re.search(r"(?:^|_)seed-?\d+_", candidate[0].stem, re.IGNORECASE)),
            not bool(re.fullmatch(r"[0-9a-f]{10}", candidate[0].stem, re.IGNORECASE)),
        ), reverse=True)
        seen_hashes = set()
        for path, file_stat, identity in group:
            if len(group) > 1:
                digest = cached_video_hashes.get(identity)
                if digest is None:
                    try:
                        hasher = hashlib.sha256()
                        with path.open("rb") as video_file:
                            for chunk in iter(lambda: video_file.read(1024 * 1024), b""):
                                hasher.update(chunk)
                        digest = hasher.hexdigest()
                        cached_video_hashes[identity] = digest
                    except OSError as exc:
                        app.logger.warning("Impossibile confrontare il file video %s: %s", path, exc)
                if digest and digest in seen_hashes:
                    continue
                if digest:
                    seen_hashes.add(digest)
            unique_candidates.append((path, file_stat, identity))

    for path, file_stat, identity in unique_candidates:
        with state_lock:
            completed_output_dirs[path.name] = str(path.parent.resolve())
        match = re.search(r"(?:^|_)seed-?\d+_(.+)$", path.stem, re.IGNORECASE)
        prompt = match.group(1).replace("_", " ").strip() if match else ""
        title = title_from_prompt(prompt) if prompt else path.stem
        created_at = datetime.fromtimestamp(file_stat.st_mtime).strftime("%d/%m/%Y %H:%M")
        discovered.append((file_stat.st_mtime, {
            "id": "saved-" + uuid.uuid5(uuid.NAMESPACE_URL, str(path.resolve())).hex[:12],
            "title": title,
            "created_at": created_at,
            "status": "completed",
            "progress": 100,
            "message": "Video salvato nella cartella output",
            "output": f"/outputs/{quote(path.name)}",
            "output_format": path.suffix.lower().lstrip(".") or "mp4",
            "params": {
                "model": "File locale",
                "prompt": prompt or "Video salvato nella cartella output",
            },
            "saved_file": True,
        }))
    return [job for _, job in sorted(discovered, key=lambda item: item[0], reverse=True)]

def persist_dismissed_outputs(outputs):
    state = {"dismissed_outputs": [
        {"path": path, "size": size, "modified_ns": modified_ns}
        for path, size, modified_ns in sorted(outputs)
    ]}
    temporary_path = QUEUE_STATE_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    temporary_path.replace(QUEUE_STATE_PATH)

def control_process(proc, action):
    if not proc or proc.poll() is not None:
        return False, "Il processo non è attivo."
    try:
        if os.name == "nt":
            handle = ctypes.windll.kernel32.OpenProcess(0x0800, False, proc.pid)
            if not handle: raise OSError("Impossibile aprire il processo")
            try:
                fn = ctypes.windll.ntdll.NtSuspendProcess if action == "pause" else ctypes.windll.ntdll.NtResumeProcess
                status = fn(handle)
                if status != 0: raise OSError(f"Operazione Windows non riuscita: {status}")
            finally:
                ctypes.windll.kernel32.CloseHandle(handle)
        else:
            import signal
            os.kill(proc.pid, signal.SIGSTOP if action == "pause" else signal.SIGCONT)
        return True, "Generazione in pausa." if action == "pause" else "Generazione ripresa."
    except Exception as exc:
        return False, str(exc)

def stop_background_processes():
    processes = {}
    with lock:
        for job in jobs:
            process = job.get("process")
            if process is not None:
                processes[process.pid] = process
    with model_download_lock:
        for download in model_downloads.values():
            process = download.get("process")
            if process is not None:
                try:
                    Path(download["cancel_path"]).touch()
                except OSError as exc:
                    app.logger.warning("Impossibile annullare il download %s: %s", download.get("id", "sconosciuto"), exc)
                processes[process.pid] = process

    for process in processes.values():
        if process.poll() is not None:
            continue
        try:
            process.terminate()
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        except OSError as exc:
            app.logger.warning("Impossibile terminare il processo figlio %s: %s", process.pid, exc)


def _run_standalone_generation(job, params, output_dir):
    if not _standalone_runtime_available():
        raise RuntimeError("Il runtime Standalone non è pronto. Configuralo dalle Impostazioni.")
    model_id = params.get("model_type")
    model = _standalone_model_record(model_id)
    if model is None or model.get("installed") is not True:
        raise RuntimeError("Il modello Standalone non è scaricato. Scaricalo dalla scheda Modelli.")
    model_dir = _standalone_model_directory(model_id)
    if not STANDALONE_RUNNER.is_file():
        raise RuntimeError("Componente di generazione Standalone non disponibile.")
    output_path = output_dir / f"{job['id']}.mp4"
    command = [
        str(STANDALONE_RUNTIME_PYTHON),
        "-u",
        str(STANDALONE_RUNNER),
        "generate",
        "--model-dir",
        str(model_dir),
        "--output",
        str(output_path),
        "--prompt",
        str(params.get("prompt") or ""),
        "--negative-prompt",
        str(params.get("negative_prompt") or ""),
        "--mode",
        str(params.get("mode") or "text-to-video"),
        "--width",
        str(int(params.get("width", 832))),
        "--height",
        str(int(params.get("height", 480))),
        "--fps",
        str(int(params.get("fps", 24))),
        "--duration",
        str(float(params.get("duration", 5))),
        "--steps",
        str(int(params.get("steps", 30))),
        "--guidance",
        str(float(params.get("guidance", 5))),
        "--seed",
        str(int(params.get("seed", -1))),
    ]
    input_media = job.get("input_media")
    if params.get("mode") == "image-to-video" and input_media:
        command.extend(["--input-image", str(input_media)])
    with lock:
        job["message"] = "Avvio runtime Standalone e caricamento del modello…"
        job["progress"] = 5
        job["progress_source"] = "estimate"
        job["progress_phase"] = "Caricamento modello"
    process = subprocess.Popen(
        command,
        cwd=str(BASE),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=_clean_env_for_python(STANDALONE_RUNTIME_PYTHON),
        )
    with lock:
        job["process"] = process
    result_path = None
    error_message = ""
    for line in iter(process.stdout.readline, ""):
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            with lock:
                job["last_log"] = line.strip()[-500:]
            continue
        with lock:
            if event.get("event") == "status":
                job["message"] = str(event.get("message") or "Elaborazione Standalone…")
                job["progress_phase"] = job["message"]
                job["progress"] = max(job["progress"], 8)
            elif event.get("event") == "progress":
                step = event.get("step")
                total = event.get("total")
                if isinstance(step, (int, float)) and isinstance(total, (int, float)) and total > 0:
                    job["progress"] = min(95, max(8, int(step * 90 / total) + 5))
                    job["progress_source"] = "steps"
                    job["progress_step"] = int(step)
                    job["progress_total"] = int(total)
                    job["message"] = "Render Standalone in corso"
            elif event.get("event") == "done":
                result_path = Path(str(event.get("output") or output_path))
            elif event.get("event") == "error":
                error_message = str(event.get("message") or "Generazione Standalone non riuscita.")
    return_code = process.wait()
    if return_code:
        raise RuntimeError(error_message or "Runtime Standalone terminato con errore.")
    if result_path is None:
        result_path = output_path
    if not result_path.is_file() or result_path.stat().st_size == 0:
        raise RuntimeError("Il runtime Standalone ha terminato senza produrre un video valido.")
    result_path = _postprocess_video(result_path, params)
    with lock:
        job["output"] = f"/outputs/{quote(result_path.name)}"
        job["output_format"] = result_path.suffix.lower().lstrip(".") or "mp4"
        details = _probe_video_details(result_path)
        if details:
            job["output_details"] = details
        with state_lock:
            completed_output_dirs[result_path.name] = str(output_dir)
        job["progress"] = 100
        job["status"] = "completed"
        job["message"] = "Video completato da Standalone"
        job["finished_ts"] = time.time()


def run_job(job_id):
    with job_condition:
        job = next((j for j in jobs if j["id"] == job_id), None)
        if not job:
            return
        while job.get("status") == "queued":
            cfg = read_config()
            engine = cfg.get("engine", "wan2gp")
            try:
                max_concurrent = max(1, min(3, int(cfg.get("max_concurrent", 1))))
            except (TypeError, ValueError):
                max_concurrent = 1
            if engine in {"wan2gp", "standalone"}:
                # Ogni job WanGP avvia un processo Python che carica modello e pesi in GPU:
                # eseguire più lavori insieme porta a esaurimento della VRAM.
                max_concurrent = 1
            active_jobs = sum(j.get("status") in {"running", "paused", "stopping"} for j in jobs)
            if active_jobs < max_concurrent:
                job["status"] = "running"
                job["started_ts"] = time.time()
                job["progress"] = 3
                job["progress_source"] = "estimate"
                job["message"] = "Preparazione richiesta…"
                break
            job["message"] = "In attesa di uno slot di generazione…"
            job_condition.wait(timeout=1)
        if job.get("status") != "running":
            return
    cfg = read_config()
    request_file = None
    try:
        output_dir = output_directory(cfg)
        with lock:
            job["output_dir"] = str(output_dir)
        params = job["params"]
        engine = cfg.get("engine", "wan2gp")

        if engine == "standalone":
            _run_standalone_generation(job, params, output_dir)
        elif engine == "wan2gp":
            root = Path(str(cfg.get("wan_root", "")).strip()).expanduser()
            py_exe = _configured_wangp_python(root, str(cfg.get("wan_python", "")).strip())
            if not str(root).strip() or not root.is_dir():
                raise RuntimeError("Configura il percorso della cartella WanGP nelle Impostazioni (deve contenere wgp.py o gradio_server.py).")
            if not py_exe:
                raise RuntimeError("L'ambiente Python di WanGP configurato non è valido per WanGP. Verifica che PyTorch e le dipendenze WanGP siano installati in questo ambiente.")
            input_media = job.get("input_media")
            if params.get("mode") in {"image-to-video", "video-to-video", "character-swap"} and not input_media:
                raise RuntimeError("La modalità selezionata richiede un file sorgente.")
            if params.get("mode") == "character-swap" and not job.get("reference_media"):
                raise RuntimeError("La sostituzione personaggio richiede la foto della persona da inserire nel video.")
            request_file = INPUTS / f"{job_id}_request.json"
            request_file.write_text(json.dumps({"params": params, "config": cfg, "input_media": input_media, "reference_media": job.get("reference_media")}, ensure_ascii=False), encoding="utf-8")
            adapter = BASE / "wan_adapter.py"
            timeout_seconds = max(600, int(float(params.get("duration", 5)) * int(params.get("steps", 30)) * 120))
            with lock:
                job["message"] = "Avvio adapter WanGP e caricamento del modello…"
                job["progress"] = 8
                job["progress_source"] = "estimate"
                job["progress_phase"] = "Caricamento modello"
            # Il file di richiesta resta sul disco per tutta la durata dell'adapter:
            # viene rimosso solo a lavoro concluso (vedi il finally di run_job).
            proc_env = _clean_env_for_python(py_exe)
            proc = subprocess.Popen([py_exe, "-u", str(adapter), "--root", str(root), "--job", str(request_file),
                                         "--output-dir", str(output_dir), "--job-id", str(job_id),
                                         "--timeout", str(timeout_seconds)],
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        encoding="utf-8", errors="replace", bufsize=1, env=proc_env)
            with lock: job["process"] = proc
            output_lines = []
            line_queue = queue.Queue()
            def _read_adapter_output(stream, out_queue):
                try:
                    for output_line in iter(stream.readline, ""):
                        out_queue.put(output_line.rstrip())
                finally:
                    out_queue.put(None)
            reader = threading.Thread(target=_read_adapter_output, args=(proc.stdout, line_queue), daemon=True)
            reader.start()
            stream_finished = False
            while proc.poll() is None or not stream_finished:
                try:
                    line = line_queue.get(timeout=0.35)
                    if line is None:
                        stream_finished = True
                    elif line:
                        output_lines.append(line)
                        try:
                            adapter_event = json.loads(line)
                        except json.JSONDecodeError:
                            adapter_event = None
                        is_progress_event = (
                            isinstance(adapter_event, dict)
                            and adapter_event.get("blackbone_event") == "progress"
                        )
                        with lock:
                            job["last_log"] = line.strip()[-500:]
                            if is_progress_event:
                                reported_progress = max(0, min(100, int(adapter_event.get("progress") or 0)))
                                current_step = adapter_event.get("current_step")
                                total_steps = adapter_event.get("total_steps")
                                has_step_progress = (
                                    isinstance(current_step, (int, float))
                                    and isinstance(total_steps, (int, float))
                                    and total_steps > 0
                                )
                                bounded_progress = min(95, max(8, reported_progress))
                                if job.get("progress_source") == "estimate":
                                    job["progress"] = max(job["progress"], bounded_progress)
                                else:
                                    job["progress"] = max(job["progress"], bounded_progress)
                                job["progress_source"] = "steps" if has_step_progress else "phase"
                                job["progress_phase"] = str(adapter_event.get("phase") or adapter_event.get("status") or "Generazione")
                                job["progress_step"] = int(current_step) if has_step_progress else None
                                job["progress_total"] = int(total_steps) if has_step_progress else None
                                job["message"] = "Render in corso"
                            speed = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*it/s", line, re.I)
                            remain = re.search(r"(?:ETA|remaining|remaining time|secondi rimanenti)\s*[:=]?\s*([0-9hms:. ]+)", line, re.I)
                            if speed: job["speed"] = speed.group(1) + " it/s"
                            if remain: job["eta"] = remain.group(1).strip()
                            if not is_progress_event and job.get("progress_source") == "estimate":
                                job["message"] = "Render in corso"
                except queue.Empty:
                    pass
                if proc.poll() is None:
                    with lock:
                        paused = job.get("status") == "paused"
                        if not paused and job.get("progress_source") == "estimate":
                            elapsed = max(0.0, time.time() - job.get("started_ts", time.time()))
                            estimated_work = max(30.0, float(params.get("duration", 5)) * float(params.get("steps", 30)) * 0.22)
                            estimate = min(92, 8 + int(84 * elapsed / (elapsed + estimated_work)))
                            job["progress"] = max(job["progress"], estimate)
                            job["message"] = "Render in corso"
            reader.join(timeout=1)
            success_payload = None
            for line in reversed(output_lines):
                try:
                    candidate = json.loads(line)
                except (json.JSONDecodeError, TypeError):
                    continue
                if isinstance(candidate, dict) and candidate.get("ok") is True and candidate.get("output"):
                    success_payload = candidate
                    break
            if proc.returncode != 0 and success_payload is None:
                details = "\n".join(output_lines)[-2400:]
                try:
                    parsed = json.loads(output_lines[-1]) if output_lines else {}
                    details = parsed.get("error", details)
                except Exception:
                    pass
                raise RuntimeError(details or "Adapter WanGP terminato con errore.")
            target = None
            if success_payload:
                target = Path(str(success_payload["output"]))
            else:
                for line in reversed(output_lines):
                    try:
                        payload = json.loads(line)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    if isinstance(payload, dict) and payload.get("ok") is True and payload.get("output"):
                        target = Path(str(payload["output"]))
                        break
            if target is None or not target.is_file():
                produced = sorted(
                    (path for path in output_dir.glob(f"{job_id}.*") if path.suffix.lower() in {".mp4", ".webm", ".mov", ".mkv"}),
                    key=lambda path: path.stat().st_mtime,
                )
                target = produced[-1] if produced else None
            if target is None:
                raise RuntimeError("WanGP ha terminato ma nessun file video è stato prodotto.")
            target = _postprocess_video(target, params)
            with lock:
                job["output"] = f"/outputs/{quote(target.name)}"
                job["output_format"] = target.suffix.lower().lstrip(".") or "mp4"
                details = _probe_video_details(target)
                if details:
                    job["output_details"] = details
                with state_lock:
                    completed_output_dirs[target.name] = str(output_dir)
                job["progress"] = 100
                job["status"] = "completed"
                job["message"] = "Video completato da WanGP"
                job["finished_ts"] = time.time()
        else:
            raise RuntimeError(f"Motore non supportato: {engine}")
    except Exception as exc:
        with lock:
            if job.get("status") not in {"stopped", "stopping"}:
                job["status"] = "error"
                job["message"] = str(exc)
                job["progress"] = 0
                job["finished_ts"] = time.time()
    finally:
        # L'upload sorgente non serve più: evita che inputs/ cresca senza controllo.
        if request_file is not None:
            try:
                request_file.unlink(missing_ok=True)
            except OSError as exc:
                app.logger.warning("Impossibile rimuovere il file di richiesta %s: %s", request_file, exc)
        input_media = job.get("input_media") if job else None
        if input_media:
            try:
                media_path = Path(str(input_media)).resolve()
                if media_path.is_file() and media_path.parent == INPUTS.resolve():
                    media_path.unlink()
            except OSError as exc:
                app.logger.warning("Impossibile rimuovere il file sorgente %s: %s", input_media, exc)
        reference_media = job.get("reference_media") if job else None
        if reference_media:
            try:
                reference_path = Path(str(reference_media)).resolve()
                if reference_path.is_file() and reference_path.parent == INPUTS.resolve():
                    reference_path.unlink()
            except OSError as exc:
                app.logger.warning("Impossibile rimuovere la foto di riferimento %s: %s", reference_media, exc)
        audio_guide = (job.get("params") or {}).get("audio_guide") if job else None
        if audio_guide:
            try:
                audio_path = Path(str(audio_guide)).resolve()
                if audio_path.is_file() and audio_path.parent == INPUTS.resolve():
                    audio_path.unlink()
            except OSError as exc:
                app.logger.warning("Impossibile rimuovere la traccia audio %s: %s", audio_guide, exc)
        with job_condition:
            job_condition.notify_all()

@app.route("/")
def index():
    config = read_config()
    template = "index_deprecated.html" if str(config.get("ui_theme", "orb")) == "deprecated" else "index.html"
    return render_template(template, config=config)

@app.get("/api/config/version")
def api_config_version():
    try:
        return jsonify({"mtime": os.path.getmtime(CONFIG_PATH)})
    except OSError:
        return jsonify({"mtime": 0})


@app.get("/api/config")
def api_config():
    config = read_config()
    config["output_dir"] = _absolute_output_dir(config.get("output_dir"))
    config["allowed_resolutions"] = list(ALLOWED_RESOLUTIONS)
    config["allowed_fps"] = list(ALLOWED_FPS)
    return jsonify(config)


@app.get("/api/discord/status")
def discord_presence_status():
    return jsonify({"ok": True, **discord_presence_manager.status()})


@app.post("/api/config")
def save_config():
    payload = request.get_json(force=True)
    allowed = {k: payload[k] for k in DEFAULT_CONFIG if k in payload}
    allowed.pop("wan_python", None)
    current = read_config()
    if "engine" in allowed and allowed["engine"] not in {"wan2gp", "standalone"}:
        return jsonify({"error": "Motore non valido. Scegli Wan2GP oppure Standalone."}), 400
    allowed.pop("command_template", None)
    if "wan_root" in allowed and str(allowed["wan_root"]).strip() != str(current.get("wan_root", "")).strip():
        allowed["wan_python"] = ""
    if "max_concurrent" in allowed:
        try:
            allowed["max_concurrent"] = int(allowed["max_concurrent"])
        except (TypeError, ValueError):
            return jsonify({"error": "Il numero di lavori concorrenti deve essere 1, 2 o 3."}), 400
        if allowed["max_concurrent"] not in {1, 2, 3}:
            return jsonify({"error": "Il numero di lavori concorrenti deve essere 1, 2 o 3."}), 400
    if "theme_accent" in allowed and (
        not isinstance(allowed["theme_accent"], str)
        or not re.fullmatch(r"#[0-9a-fA-F]{6}", allowed["theme_accent"])
    ):
        return jsonify({"error": "Il colore del tema non è valido."}), 400
    if "output_dir" in allowed:
        if not isinstance(allowed["output_dir"], str):
            return jsonify({"error": "La cartella output deve essere testo."}), 400
        raw_output_dir = allowed["output_dir"].strip()
        allowed["output_dir"] = (
            _absolute_output_dir(raw_output_dir) if raw_output_dir else str(OUTPUTS.resolve())
        )
    if "discord_application_id" in allowed:
        application_id = allowed["discord_application_id"]
        if not isinstance(application_id, str):
            return jsonify({"error": "Il Discord Application ID deve essere testo."}), 400
        application_id = application_id.strip()
        if application_id and not APPLICATION_ID_PATTERN.fullmatch(application_id):
            return jsonify({"error": "Il Discord Application ID deve contenere da 17 a 20 cifre."}), 400
        allowed["discord_application_id"] = application_id
    effective_engine = str(allowed.get("engine", current.get("engine", "wan2gp")))
    if effective_engine == "wan2gp":
        # WanGP carica modello e pesi in VRAM: un solo lavoro per volta.
        allowed["max_concurrent"] = 1
    config = write_config(allowed)
    config["output_dir"] = _absolute_output_dir(config.get("output_dir"))
    if "discord_application_id" in allowed:
        discord_presence_manager.configure(config["discord_application_id"])
    if "max_concurrent" in allowed:
        with job_condition:
            job_condition.notify_all()
    return jsonify(config)


@app.get("/api/updates/check")
def updates_check():
    try:
        req = urllib.request.Request(
            GITHUB_RELEASES_API,
            headers={"Accept": "application/vnd.github+json", "User-Agent": "BlackBone-UpdateChecker"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            releases = json.loads(resp.read().decode("utf-8"))
        if not isinstance(releases, list):
            raise ValueError("Il catalogo release GitHub non è valido.")
    except Exception as exc:
        app.logger.warning("Controllo aggiornamenti non riuscito: %s", exc)
        return jsonify({"ok": False, "update": False, "error": str(exc)}), 502

    candidates = []
    for rel in releases:
        if not isinstance(rel, dict) or rel.get("draft"):
            continue
        name = f"{rel.get('name', '')} {rel.get('tag_name', '')}"
        if "BlackBone Video AI" not in name:
            continue
        version_key = _version_key(rel.get("tag_name", ""))
        if version_key:
            candidates.append((version_key, rel))

    current_key = _version_key(CURRENT_VERSION)
    if not current_key:
        raise ValueError(f"Versione locale non valida: {CURRENT_VERSION}")
    if not candidates:
        return jsonify({"ok": True, "update": False, "current": CURRENT_VERSION})

    version_key, target = max(candidates, key=lambda item: item[0])
    latest = str(target.get("tag_name", ""))
    if version_key <= current_key:
        return jsonify({"ok": True, "update": False, "current": CURRENT_VERSION, "latest": latest})

    asset = next(
        (
            item
            for item in target.get("assets", [])
            if str(item.get("name", "")).lower().endswith(".exe")
        ),
        None,
    )
    if not asset:
        app.logger.error("La release %s non contiene un installer .exe.", latest)
        return jsonify({
            "ok": False,
            "update": False,
            "current": CURRENT_VERSION,
            "latest": latest,
            "error": "La release più recente non contiene un installer.",
        }), 502

    return jsonify({
        "ok": True,
        "update": True,
        "current": CURRENT_VERSION,
        "latest": latest,
        "url": asset.get("browser_download_url"),
        "name": target.get("name", latest),
    })


def _version_key(version):
    match = re.search(r"\d+(?:\.\d+)*", str(version))
    if not match:
        return ()
    parts = [int(part) for part in match.group().split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def register_update_shutdown_callback(callback):
    global update_shutdown_callback
    update_shutdown_callback = callback


@app.post("/api/updates/update")
def updates_update():
    global pending_update_installer
    payload = request.get_json(silent=True)
    url = payload.get("url") if isinstance(payload, dict) else None
    parsed_url = urlsplit(url or "")
    if (
        parsed_url.scheme != "https"
        or parsed_url.netloc.lower() != "github.com"
        or not parsed_url.path.startswith(
            "/angelosiglioccolo817-cmyk/BlackBone-Ai-cover/releases/download/"
        )
        or not parsed_url.path.lower().endswith(".exe")
    ):
        return jsonify({"ok": False, "error": "URL installer non valido."}), 400

    fd, installer_path = tempfile.mkstemp(suffix=".exe", prefix="BlackBone_Update_")
    os.close(fd)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "BlackBone-Updater"})
        total_bytes = 0
        with urllib.request.urlopen(req, timeout=120) as resp, open(installer_path, "wb") as out:
            if resp.read(2) != b"MZ":
                raise ValueError("Il file scaricato non è un eseguibile Windows valido.")
            out.write(b"MZ")
            total_bytes = 2
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > 500 * 1024 * 1024:
                    raise ValueError("L'installer scaricato supera il limite consentito.")
                out.write(chunk)
        if total_bytes < 1024 * 1024:
            raise ValueError("L'installer scaricato è incompleto.")
    except Exception as exc:
        Path(installer_path).unlink(missing_ok=True)
        app.logger.exception("Download installer aggiornamento non riuscito")
        return jsonify({"ok": False, "error": str(exc)}), 502

    with update_installer_lock:
        previous_installer = pending_update_installer
        pending_update_installer = installer_path
    if previous_installer:
        Path(previous_installer).unlink(missing_ok=True)
    return jsonify({"ok": True, "downloaded": True})


@app.post("/api/updates/launch")
def updates_launch():
    global pending_update_installer
    with update_installer_lock:
        installer_path = pending_update_installer
        if not installer_path or not Path(installer_path).is_file():
            return jsonify({"ok": False, "error": "Scarica prima l'installer aggiornato."}), 409
        if update_shutdown_callback is None:
            return jsonify({"ok": False, "error": "La chiusura dell'app desktop non è disponibile."}), 503
        pending_update_installer = None

    if os.name != "nt":
        with update_installer_lock:
            pending_update_installer = installer_path
        return jsonify({"ok": False, "error": "L'installer è supportato solo su Windows."}), 501

    def ps_quote(value):
        return "'" + str(value).replace("'", "''") + "'"
    script = (
        f"$parentId = {os.getpid()}; "
        "Wait-Process -Id $parentId -Timeout 60 -ErrorAction SilentlyContinue; "
        "if (Get-Process -Id $parentId -ErrorAction SilentlyContinue) { exit 1 }; "
        f"$setup = Start-Process -FilePath {ps_quote(installer_path)} -PassThru; "
        "Wait-Process -Id $setup.Id; "
        f"Remove-Item -LiteralPath {ps_quote(installer_path)} -Force -ErrorAction SilentlyContinue"
    )
    powershell = shutil.which("powershell.exe")
    if not powershell:
        with update_installer_lock:
            pending_update_installer = installer_path
        return jsonify({"ok": False, "error": "Windows PowerShell non è disponibile."}), 500

    try:
        watcher = subprocess.Popen(
            [powershell, "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", script],
            cwd=str(BASE),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )
    except OSError as exc:
        with update_installer_lock:
            pending_update_installer = installer_path
        app.logger.exception("Impossibile avviare il processo di aggiornamento")
        return jsonify({"ok": False, "error": str(exc)}), 500

    def close_application():
        try:
            update_shutdown_callback()
        except Exception:
            app.logger.exception("Impossibile chiudere l'app per l'aggiornamento")
            try:
                watcher.terminate()
            except OSError:
                pass

    threading.Timer(1, close_application).start()
    return jsonify({"ok": True, "message": "L'app verrà chiusa e si aprirà l'installer."})


@app.get("/api/jobs")
def get_jobs():
    with lock:
        current_jobs = [public_job(job) for job in reversed(jobs)]
        known_outputs = {
            Path(str(job.get("output", ""))).name.casefold()
            for job in jobs
            if job.get("output")
        }
        active_outputs = {
            f"{job['id']}.mp4".casefold()
            for job in jobs
            if job.get("status") in {"queued", "running", "paused", "stopping"}
        }
        active_stems = {
            str(job["id"]).casefold()
            for job in jobs
            if job.get("status") in {"queued", "running", "paused", "stopping"}
        }
    # La scansione della cartella output (stat + hashing dei duplicati) resta fuori dal
    # lock globale: bloccherebbe tutte le API durante i file video di grandi dimensioni.
    saved_jobs = saved_output_jobs(known_outputs | active_outputs, active_stems)
    return jsonify(current_jobs + saved_jobs)

@app.delete("/api/jobs/<job_id>")
def delete_completed_job(job_id):
    with lock:
        job = next((item for item in jobs if item["id"] == job_id), None)
        if job is not None:
            if job.get("status") != "completed" or not job.get("output"):
                return jsonify({"ok": False, "message": "Puoi eliminare solo un video completato."}), 409
            filename = Path(str(job["output"])).name
            directory = Path(job.get("output_dir") or output_directory()).resolve()
        else:
            saved_job = next((item for item in saved_output_jobs() if item["id"] == job_id), None)
            if saved_job is None:
                return jsonify({"ok": False, "message": "Video non trovato nella coda."}), 404
            filename = Path(str(saved_job["output"])).name
            with state_lock:
                saved_directory = completed_output_dirs.get(filename)
            if not saved_directory:
                return jsonify({"ok": False, "message": "Cartella del video non disponibile."}), 404
            directory = Path(saved_directory).resolve()

        if Path(filename).name != filename or Path(filename).suffix.lower() not in {".mp4", ".webm", ".mov", ".mkv"}:
            return jsonify({"ok": False, "message": "Percorso del video non valido."}), 400

        video_path = directory / filename
        try:
            resolved_video = video_path.resolve(strict=True)
            if resolved_video.parent != directory or not resolved_video.is_file():
                return jsonify({"ok": False, "message": "Percorso del video non valido."}), 400
            file_stat = resolved_video.stat()
            resolved_video.unlink()
        except FileNotFoundError:
            return jsonify({"ok": False, "message": "Il file video non esiste più."}), 404
        except OSError as exc:
            app.logger.error("Impossibile eliminare definitivamente il video %s: %s", video_path, exc)
            return jsonify({"ok": False, "message": "Impossibile eliminare il file video: " + str(exc)}), 500

        cached_video_hashes.pop((str(resolved_video), file_stat.st_size, file_stat.st_mtime_ns), None)
        with state_lock:
            completed_output_dirs.pop(filename, None)
            dismissed_outputs.add((str(resolved_video), file_stat.st_size, file_stat.st_mtime_ns))
        if job is not None:
            jobs.remove(job)

    return jsonify({"ok": True, "message": "Video eliminato definitivamente."})

@app.post("/api/jobs/clear-completed")
def clear_completed_jobs():
    with lock:
        completed = [job for job in jobs if job.get("status") == "completed"]
        active_outputs = {
            f"{job['id']}.mp4".casefold()
            for job in jobs
            if job.get("status") in {"queued", "running", "paused", "stopping"}
        }
        active_stems = {
            str(job["id"]).casefold()
            for job in jobs
            if job.get("status") in {"queued", "running", "paused", "stopping"}
        }
        to_dismiss = set(dismissed_outputs)
        for directory in output_video_directories():
            for path in directory.iterdir():
                if not path.is_file() or path.suffix.lower() not in {".mp4", ".webm", ".mov", ".mkv"}:
                    continue
                if path.name.casefold() in active_outputs or path.stem.casefold() in active_stems:
                    continue
                try:
                    file_stat = path.stat()
                except OSError as exc:
                    app.logger.warning("Impossibile leggere il file video %s: %s", path, exc)
                    continue
                to_dismiss.add((str(path.resolve()), file_stat.st_size, file_stat.st_mtime_ns))
        for job in completed:
            if not job.get("output"):
                continue
            path = Path(job.get("output_dir") or output_directory()) / Path(job["output"]).name
            try:
                file_stat = path.stat()
            except OSError:
                continue
            to_dismiss.add((str(path.resolve()), file_stat.st_size, file_stat.st_mtime_ns))
        known_outputs = {
            Path(str(job.get("output", ""))).name.casefold()
            for job in jobs
            if job.get("output")
        }
        removed_count = len(completed) + len(saved_output_jobs(known_outputs | active_outputs, active_stems))
        try:
            persist_dismissed_outputs(to_dismiss)
        except OSError as exc:
            app.logger.error("Impossibile salvare la pulizia della coda: %s", exc)
            return jsonify({"ok": False, "message": "Impossibile salvare la pulizia della coda su disco."}), 500
        with state_lock:
            dismissed_outputs.update(to_dismiss)
        if not completed:
            return jsonify({"ok": True, "removed": removed_count})
        completed_ids = {job["id"] for job in completed}
        jobs[:] = [job for job in jobs if job["id"] not in completed_ids]
    return jsonify({"ok": True, "removed": removed_count})

@app.post("/api/jobs/<job_id>/<action>")
def job_control(job_id, action):
    if action not in {"pause", "resume", "stop"}:
        return jsonify({"ok": False, "message": "Azione non valida."}), 400
    with lock:
        job = next((j for j in jobs if j["id"] == job_id), None)
        if not job: return jsonify({"ok": False, "message": "Lavoro non trovato."}), 404
        proc = job.get("process")
        status = job.get("status")
        if action == "pause" and status != "running": return jsonify({"ok": False, "message": "Puoi mettere in pausa solo una generazione attiva."}), 400
        if action == "resume" and status != "paused": return jsonify({"ok": False, "message": "La generazione non è in pausa."}), 400
        if action == "stop":
            job["status"] = "stopping"
            job["message"] = "Interruzione richiesta…"
            job_condition.notify_all()
    if action == "stop":
        try:
            if proc and proc.poll() is None: proc.terminate()
        except Exception: pass
        with lock:
            job["status"] = "stopped"; job["message"] = "Generazione interrotta dall'utente."
            job["finished_ts"] = time.time()
            job_condition.notify_all()
        return jsonify({"ok": True, "job": public_job(job)})
    ok, message = control_process(proc, action)
    if not ok: return jsonify({"ok": False, "message": message}), 400
    with lock:
        job["status"] = "paused" if action == "pause" else "running"
        job["message"] = message
        job_condition.notify_all()
    return jsonify({"ok": True, "job": public_job(job)})

@app.post("/api/generate")
def generate():
    if request.mimetype == "multipart/form-data":
        payload = request.form.to_dict()
        upload = request.files.get("source_file")
        reference_upload = request.files.get("reference_file")
    else:
        payload = request.get_json(force=True)
        upload = None
        reference_upload = None
    prompt = str(payload.get("prompt", "")).strip()
    mode = str(payload.get("mode", "text-to-video"))
    if mode not in {"text-to-video", "image-to-video", "video-to-video", "video-continuation", "character-swap"}:
        return jsonify({"error": "Modalità di generazione non valida."}), 400
    if not prompt and mode != "character-swap":
        return jsonify({"error": "Inserisci un prompt prima di avviare la generazione."}), 400
    config = read_config()
    engine = str(payload.get("engine") or config.get("engine", "wan2gp")).strip().lower()
    if mode == "character-swap" and engine != "wan2gp":
        return jsonify({
            "error": "La sostituzione personaggio richiede il motore WanGP: il motore Standalone non segue un video di controllo con una foto di riferimento."
        }), 400
    resolution = _normalize_resolution(payload)
    if resolution is None:
        return jsonify({
            "error": "Risoluzione non supportata. Valori ammessi: " + ", ".join(ALLOWED_RESOLUTIONS) + "."
        }), 400
    width, height = (int(value) for value in resolution.split("x"))
    fps = _clamp_int(payload.get("fps"), 24, min(ALLOWED_FPS), max(ALLOWED_FPS))
    if fps not in ALLOWED_FPS:
        fps = 24
    duration = _clamp_float(payload.get("duration"), 5.0, MIN_DURATION, MAX_DURATION)
    steps = _clamp_int(payload.get("steps"), 30, MIN_STEPS, MAX_STEPS)
    guidance = _clamp_float(payload.get("guidance"), 5.0, MIN_GUIDANCE, MAX_GUIDANCE)
    seed = _clamp_int(payload.get("seed"), -1, -1, MAX_SEED)
    parse_bool = lambda value: value is True or str(value or "").strip().lower() in {"1", "true", "on", "yes"}
    audio_enabled = parse_bool(payload.get("audio_enabled"))
    generate_speech = parse_bool(payload.get("generate_speech"))
    apply_postprocessing = parse_bool(payload.get("apply_postprocessing"))
    sampler = str(payload.get("sampler") or "").strip()
    codec = str(payload.get("codec") or "h264").strip().lower()
    upscale = str(payload.get("upscale") or "none").strip().lower()
    interpolation = str(payload.get("interpolation") or "none").strip().lower()
    if sampler and not re.fullmatch(r"[A-Za-z0-9_+.-]{1,48}", sampler):
        return jsonify({"error": "Sampler non valido."}), 400
    if codec not in {"h264", "h265", "vp9"}:
        return jsonify({"error": "Codec di post-processing non valido."}), 400
    if upscale not in {"none", "2x"} or interpolation not in {"none", "2x"}:
        return jsonify({"error": "Impostazione di post-processing non valida."}), 400
    model_type = str(payload.get("model_type") or config.get("wan_model_type", "")).strip()
    if engine == "standalone":
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,96}/[A-Za-z0-9._-]{1,96}", model_type):
            return jsonify({"error": "Seleziona un modello Hugging Face valido."}), 400
        model_record = _standalone_model_record(model_type)
        if model_record is None or model_record.get("installed") is not True:
            return jsonify({"error": "Il modello Standalone non è scaricato. Scaricalo dalla scheda Modelli."}), 400
        if not _standalone_runtime_available():
            return jsonify({"error": "Configura prima il runtime Standalone nelle Impostazioni."}), 400
        supports_mode = _model_supports_mode_for_record(model_record, mode)
    else:
        if not re.fullmatch(r"[A-Za-z0-9_.\-]{1,64}", model_type):
            return jsonify({"error": "ID del modello WanGP non valido."}), 400
        supports_mode = _model_supports_mode(model_type, mode)
    if supports_mode is not True:
        return jsonify({
            "error": f"Il modello {model_type} non supporta la modalità {mode}. Scegli un altro modello o un'altra modalità."
        }), 400
    job_id = uuid.uuid4().hex[:10]
    source_strength = _clamp_float(payload.get("input_video_strength"), 0.5, 0.0, 1.0)
    keep_source_frames = max(0, _clamp_int(payload.get("keep_source_frames"), 0, 0, 500))
    keep_character = parse_bool(payload.get("keep_character"))
    source_job_id = str(payload.get("source_job_id", "")).strip()
    params = {
        "prompt": prompt,
        "negative_prompt": str(payload.get("negative_prompt", ""))[:2000],
        "model": str(payload.get("model", read_config().get("default_model", ""))),
        "model_type": model_type,
        "mode": mode,
        "resolution": resolution,
        "width": width,
        "height": height,
        "fps": fps,
        "duration": duration,
        "steps": steps,
        "guidance": guidance,
        "audio_enabled": audio_enabled,
        "audio_guidance_scale": _clamp_float(payload.get("audio_guidance_scale"), 0.0, 0.0, 10.0),
        "audio_prompt": str(payload.get("audio_prompt", ""))[:2000],
        "generate_speech": generate_speech,
        "video_stg_scale": _clamp_float(payload.get("video_stg_scale"), 0.0, 0.0, 10.0),
        "modality_guidance_scale": _clamp_float(payload.get("modality_guidance_scale"), 1.0, 0.0, 20.0),
        "guidance_rescale": _clamp_float(payload.get("guidance_rescale"), 0.0, 0.0, 1.0),
        "sampler": sampler,
        "apply_postprocessing": apply_postprocessing,
        "upscale": upscale,
        "interpolation": interpolation,
        "codec": codec,
        "encode_quality": _clamp_int(payload.get("encode_quality"), 23, 0, 51),
        "bitrate_mbps": _clamp_int(payload.get("bitrate_mbps"), 8, 1, 50),
        "seed": seed,
        "quality": str(payload.get("quality", "Bilanciato")),
        "input_video_strength": source_strength,
        "keep_source_frames": keep_source_frames,
        "keep_character": keep_character
    }
    input_media = None
    reference_media = None
    source_details = None
    if upload and upload.filename:
        suffix = Path(upload.filename).suffix.lower()
        allowed_suffixes = (
            {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
            if mode == "image-to-video"
            else {".mp4", ".webm", ".mov", ".mkv"}
            if mode in {"video-to-video", "video-continuation", "character-swap"}
            else set()
        )
        if suffix not in allowed_suffixes:
            return jsonify({"error": "Formato file non valido per la modalità di generazione selezionata."}), 400
        safe_name = f"{job_id}{suffix}"
        input_path = INPUTS / safe_name
        upload.save(input_path)
        input_media = str(input_path.resolve())
        if suffix in {".mp4", ".webm", ".mov", ".mkv"}:
            source_details = _probe_video_details(input_path)
    elif source_job_id:
        # Sorgente scelto direttamente dalla coda: il server risolve il file dai propri
        # registri, il client non può indicare percorsi arbitrari.
        queue_video = _find_queue_video(source_job_id)
        if queue_video is None:
            return jsonify({"error": "Il video selezionato dalla coda non è più disponibile."}), 400
        if mode not in {"video-to-video", "video-continuation"}:
            return jsonify({"error": "I video della coda si possono usare solo nelle modalità video."}), 400
        input_media = str(queue_video.resolve())
        params["source_job_id"] = source_job_id
        source_details = _probe_video_details(queue_video)
    if mode in {"image-to-video", "video-to-video", "video-continuation", "character-swap"} and not input_media:
        return jsonify({"error": "La modalità selezionata richiede un file sorgente."}), 400
    if mode == "character-swap":
        if not (reference_upload and reference_upload.filename):
            return jsonify({"error": "La sostituzione personaggio richiede anche la foto della persona da inserire nel video."}), 400
        reference_suffix = Path(reference_upload.filename).suffix.lower()
        if reference_suffix not in {".png", ".jpg", ".jpeg", ".webp", ".bmp"}:
            return jsonify({"error": "La foto di riferimento deve essere PNG, JPG, WEBP o BMP."}), 400
        reference_path = INPUTS / f"{job_id}_reference{reference_suffix}"
        reference_upload.save(reference_path)
        reference_media = str(reference_path.resolve())
        # Nello swap la durata è quella del video sorgente: il modello segue il
        # video di controllo per tutta la sua lunghezza (slider bloccato lato UI,
        # qui si forza il valore letto dal file anche se il client ne invia un altro).
        swap_duration = duration
        if source_details and float(source_details.get("duration") or 0) > 0:
            swap_duration = _clamp_float(source_details.get("duration"), duration, MIN_DURATION, MAX_DURATION)
            params["duration"] = swap_duration
        params["video_length_frames"] = max(1, int(round(swap_duration * fps)) + 1)
        if source_details:
            params["source_duration"] = round(float(source_details.get("duration") or 0), 2)
            params["source_total_duration"] = params["source_duration"]
    if mode in {"video-to-video", "video-continuation"}:
        if keep_character:
            # Aspetto fedele: più frame del sorgente vengono riutilizzati e il modello
            # segue il video di partenza con maggiore fedeltà.
            source_strength = max(source_strength, 0.85)
            params["input_video_strength"] = source_strength
            keep_source_frames = max(keep_source_frames, 25)
        frame_plan = _plan_source_frames(mode, duration, fps, source_details, keep_source_frames)
        if frame_plan.get("error"):
            return jsonify({"error": frame_plan["error"]}), 400
        params.update(frame_plan["params"])
        params["keep_source_frames"] = keep_source_frames
        params["keep_character"] = keep_character
        if keep_character:
            # Voce identica: la traccia audio del sorgente guida la generazione.
            audio_target = INPUTS / f"{job_id}_voice.wav"
            audio_path = _extract_audio_guide(input_media, audio_target, params.get("source_total_duration"))
            if audio_path is not None:
                params["audio_guide"] = str(audio_path.resolve())
            else:
                app.logger.warning("Impossibile estrarre la traccia audio del sorgente %s", input_media)
    job = {"id": job_id, "title": title_from_prompt(prompt) if prompt else ("Sostituzione personaggio" if mode == "character-swap" else "Nuovo video"), "created_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
           "status": "queued", "progress": 0, "message": "In coda", "output": None,
           "params": params, "input_media": input_media, "reference_media": reference_media, "engine": engine, "created_ts": time.time()}
    with lock:
        jobs.append(job)
    thread = threading.Thread(target=run_job, args=(job_id,), daemon=True)
    thread.start()
    return jsonify(public_job(job)), 202


@app.post("/api/wan2gp/autodetect")
def autodetect_wan2gp():
    first_root = None
    for root_index, root in enumerate(_candidate_wangp_roots()):
        if root_index >= 12:
            break
        if first_root is None:
            first_root = root
        py_exe, detail, errors = _find_wangp_python(root)
        if py_exe:
            cfg = write_config({"wan_root": str(root), "wan_python": py_exe, "engine": "wan2gp"})
            return jsonify({"ok": True, "message": f"WanGP usa l'ambiente Python di WanGP: {py_exe}. {root} · {detail}", "wan_root": str(root), "wan_python": py_exe, "config": cfg})
        if errors:
            app.logger.debug("Nessun ambiente WanGP valido in %s: %s", root, " · ".join(errors[-3:]))
    if first_root is None:
        return jsonify({"ok": False, "message": "Non ho trovato automaticamente WanGP nelle cartelle utente, in Pinokio o nelle unità disponibili. Seleziona manualmente la cartella che contiene wgp.py.", "wan_root": "", "wan_python": ""}), 404
    return jsonify({"ok": False, "message": _wangp_environment_error(errors), "wan_root": str(first_root), "wan_python": ""}), 400

@app.post("/api/wan2gp/check")
def check_wan2gp():
    payload = request.get_json(force=True)
    root_value = str(payload.get("wan_root", "")).strip()
    root = Path(root_value).expanduser()
    write_config({"wan_root": root_value, "wan_python": ""})
    if not root.is_dir():
        return jsonify({"ok": False, "message": "Percorso WanGP non trovato. Usa Rileva automaticamente o seleziona la cartella che contiene wgp.py/gradio_server.py."}), 400
    if not ((root / "wgp.py").exists() or (root / "gradio_server.py").exists()):
        return jsonify({"ok": False, "message": "La cartella non sembra WanGP: manca wgp.py/gradio_server.py."}), 400
    if not (root / "shared" / "api.py").exists():
        return jsonify({"ok": False, "message": "Trovata WanGP, ma manca shared/api.py. L'API richiesta da questo adapter non è disponibile in questa installazione."}), 400
    py_exe, detail, errors = _find_wangp_python(root)
    if not py_exe:
        return jsonify({"ok": False, "message": _wangp_environment_error(errors), "details": errors[-4:]}), 400
    write_config({"wan_root": str(root.resolve()), "wan_python": py_exe, "engine": "wan2gp"})
    return jsonify({"ok": True, "message": "WanGP e l'ambiente Python di WanGP sono verificati. " + detail + ". Ora puoi rilevare i modelli.", "wan_root": str(root.resolve()), "wan_python": py_exe})

@app.post("/api/wan2gp/install-deps")
def wan2gp_install_deps():
    payload = request.get_json(force=True)
    py_exe = str(payload.get("py_exe", "")).strip()
    deps = payload.get("deps", ["flash-attn"])
    if not py_exe:
        return jsonify({"ok": False, "error": "py_exe mancante"}), 400
    try:
        env = _clean_env_for_python(py_exe)
        cmd = [py_exe, "-m", "pip", "install", "--no-build-isolation"] + list(deps)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8", errors="replace", env=env)
        return jsonify({"ok": proc.returncode == 0, "stdout": proc.stdout[-2000:], "stderr": proc.stderr[-2000:]})
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "error": "Installazione timeout (10 min)"}), 400
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400


@app.get("/api/gpu/telemetry")
def gpu_telemetry():
    # Lightweight: one nvidia-smi query per request, no persistent polling process or torch import.
    exe = shutil.which("nvidia-smi")
    if not exe:
        for candidate in [Path(r"C:\Windows\System32\nvidia-smi.exe"), Path(r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe")]:
            if candidate.is_file():
                exe = str(candidate)
                break
    if not exe:
        return jsonify({"ok": False, "message": "nvidia-smi non disponibile"})
    try:
        proc = subprocess.run([exe, "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=2.5, encoding="utf-8", errors="replace")
        if proc.returncode != 0 or not proc.stdout.strip():
            return jsonify({"ok": False, "message": "GPU non rilevata da NVIDIA-SMI"})
        fields = [x.strip() for x in proc.stdout.splitlines()[0].split(",")]
        if len(fields) < 4:
            raise ValueError("Formato nvidia-smi inatteso")
        return jsonify({"ok": True, "temperature_c": int(float(fields[0])), "utilization_pct": int(float(fields[1])), "memory_used_mb": int(float(fields[2])), "memory_total_mb": int(float(fields[3]))})
    except Exception as exc:
        return jsonify({"ok": False, "message": str(exc)})


@app.get("/api/hardware/specs")
def hardware_specs():
    try:
        total_ram_bytes = _system_memory_bytes()
    except (AttributeError, OSError, ValueError) as exc:
        app.logger.warning("Impossibile rilevare la RAM di sistema: %s", exc)
        total_ram_bytes = None

    ram_specs = {
        "ram_total_bytes": total_ram_bytes,
        "ram_total_gb": round(total_ram_bytes / 1024**3, 1) if total_ram_bytes else None,
    }
    exe = shutil.which("nvidia-smi")
    if not exe:
        for candidate in (
            Path(r"C:\Windows\System32\nvidia-smi.exe"),
            Path(r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe"),
        ):
            if candidate.is_file():
                exe = str(candidate)
                break
    if not exe:
        return jsonify({
            "ok": True,
            "detected": False,
            "message": "GPU NVIDIA non rilevata.",
            **ram_specs,
        })
    try:
        proc = subprocess.run(
            [
                exe,
                "--id=0",
                "--query-gpu=name,memory.total",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=3,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return jsonify({
                "ok": True,
                "detected": False,
                "message": "Specifiche GPU non disponibili.",
                **ram_specs,
            })
        name, memory_mb = (value.strip() for value in proc.stdout.splitlines()[0].split(",", 1))
        total_memory_mb = int(memory_mb)
        if total_memory_mb <= 0:
            raise ValueError("Memoria VRAM GPU non valida.")
        return jsonify({
            "ok": True,
            "detected": True,
            "gpu_name": name,
            "vram_total_mb": total_memory_mb,
            "vram_total_gb": round(total_memory_mb / 1024, 1),
            **ram_specs,
        })
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        app.logger.warning("Impossibile rilevare le specifiche GPU: %s", exc)
        return jsonify({"ok": False, "detected": False, "message": str(exc)}), 500


def _system_memory_bytes():
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        memory_status = MemoryStatus()
        memory_status.dwLength = ctypes.sizeof(MemoryStatus)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory_status)):
            raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx non riuscita.")
        return int(memory_status.ullTotalPhys)

    page_size = os.sysconf("SC_PAGE_SIZE")
    page_count = os.sysconf("SC_PHYS_PAGES")
    if page_size <= 0 or page_count <= 0:
        raise ValueError("Capacità della RAM di sistema non valida.")
    return int(page_size * page_count)


@app.get("/api/standalone/status")
def standalone_status():
    ready = _standalone_runtime_available()
    with standalone_setup_lock:
        setup = dict(standalone_setup)
    if ready:
        setup.update(status="completed", progress=100, message="Runtime Standalone pronto.")
    elif setup.get("status") == "completed":
        setup.update(status="error", progress=0, message="Runtime incompleto. Avvia di nuovo la configurazione.")
    return jsonify(
        {
            **setup,
            "ok": True,
            "runtime_ready": ready,
            "runtime_python": str(STANDALONE_RUNTIME_PYTHON) if STANDALONE_RUNTIME_PYTHON.is_file() else "",
        }
    )


@app.post("/api/standalone/setup")
def standalone_setup_start():
    if not STANDALONE_RUNNER.is_file() or not STANDALONE_REQUIREMENTS.is_file():
        return jsonify({"ok": False, "message": "I componenti del runtime Standalone non sono inclusi nell'app."}), 500
    with standalone_setup_lock:
        if standalone_setup.get("status") == "running":
            return jsonify({"ok": True, **standalone_setup}), 202
        if _standalone_runtime_available():
            standalone_setup.update(status="completed", progress=100, message="Runtime Standalone pronto.")
            return jsonify({"ok": True, **standalone_setup})
        standalone_setup.update(status="queued", progress=0, message="Configurazione runtime in coda…")
    worker = threading.Thread(target=_run_standalone_setup, daemon=True)
    worker.start()
    return jsonify({"ok": True, **standalone_setup}), 202


@app.get("/api/standalone/models")
def standalone_models():
    try:
        search_query = request.args.get("search", "").strip()[:100]
        data = _fetch_standalone_catalog(search_query)
        if STANDALONE_MODEL_INVENTORY_PATH.is_file():
            saved = json.loads(STANDALONE_MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
            previous_models = saved.get("models")
            if isinstance(previous_models, list):
                merged = {item["id"]: item for item in previous_models if isinstance(item, dict) and item.get("id")}
                merged.update({item["id"]: item for item in data["models"]})
                data["models"] = _deduplicate_standalone_models(merged.values())
        if search_query:
            data["search"] = search_query
        _save_standalone_catalog(data)
        return jsonify(data)
    except Exception as exc:
        app.logger.exception("Ricerca modelli Standalone non riuscita")
        return jsonify({"ok": False, "message": str(exc), "models": []}), 502


@app.get("/api/standalone/models/cache")
def standalone_models_cache():
    if not STANDALONE_MODEL_INVENTORY_PATH.is_file():
        return jsonify({"ok": True, "available": False, "models": []})
    try:
        data = json.loads(STANDALONE_MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            raise ValueError("Il catalogo salvato non contiene una lista valida di modelli.")
        unique_models = _deduplicate_standalone_models(data["models"])
        changed = len(unique_models) != len(data["models"])
        data["models"] = unique_models
        for model in data["models"]:
            if not isinstance(model, dict) or not isinstance(model.get("id"), str):
                continue
            installed = _standalone_model_is_complete(
                model, _standalone_model_directory(model["id"])
            )
            if model.get("installed") is not installed:
                changed = True
            model["installed"] = installed
            model["availability"] = installed
        if changed:
            _save_standalone_catalog(data)
        return jsonify({**data, "ok": True, "available": True})
    except (OSError, ValueError, TypeError) as exc:
        app.logger.exception("Catalogo Standalone non leggibile")
        return jsonify({"ok": False, "available": False, "models": [], "message": str(exc)}), 500


def run_standalone_model_download(download_id, model_id, model_dir, python_executable):
    with model_download_lock:
        download = model_downloads[download_id]
        if download["cancel_requested"]:
            download.update(status="cancelled", message="Download annullato.")
            return
        download.update(status="running", message="Download del modello da Hugging Face…")
    try:
        process_env = _clean_env_for_python(python_executable)
        process_env["BLACKBONE_CANCEL_FILE"] = model_downloads[download_id]["cancel_path"]
        process = subprocess.Popen(
            [
                python_executable,
                "-u",
                str(STANDALONE_RUNNER),
                "download",
                "--model-id",
                model_id,
                "--revision",
                str(_standalone_model_record(model_id).get("revision") or "main"),
                "--model-dir",
                str(model_dir),
            ],
            cwd=str(BASE),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=process_env,
        )
        with model_download_lock:
            download = model_downloads[download_id]
            download["process"] = process
            cancel_requested = download["cancel_requested"]
        if cancel_requested:
            process.terminate()
        error_message = ""
        for line in iter(process.stdout.readline, ""):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            with model_download_lock:
                download = model_downloads[download_id]
                if event.get("event") == "status":
                    download["message"] = str(event.get("message") or "Download in corso…")
                elif event.get("event") == "progress":
                    download["progress"] = max(0, min(99, int(event.get("progress") or 0)))
                    download["message"] = str(event.get("message") or "Download in corso…")
                elif event.get("event") == "error":
                    error_message = str(event.get("message") or "Download del modello non riuscito.")
                elif event.get("event") == "cancelled":
                    download["cancel_requested"] = True
        return_code = process.wait()
        with model_download_lock:
            cancelled = model_downloads[download_id]["cancel_requested"]
        if cancelled:
            with model_download_lock:
                model_downloads[download_id].update(status="cancelled", message="Download annullato.")
            return
        if return_code:
            raise RuntimeError(error_message or "Download Hugging Face terminato con errore.")
        _update_saved_standalone_model(model_id)
        with model_download_lock:
            model_downloads[download_id].update(
                status="completed", progress=100, message="Modello scaricato e pronto per l'uso."
            )
    except Exception as exc:
        app.logger.exception("Download Standalone non riuscito per %s", model_id)
        with model_download_lock:
            download = model_downloads[download_id]
            if download["cancel_requested"]:
                download.update(status="cancelled", message="Download annullato.")
            else:
                download.update(status="error", message=str(exc))
    finally:
        with model_download_lock:
            download = model_downloads.get(download_id)
            if download:
                download.pop("process", None)
                try:
                    Path(download["cancel_path"]).unlink(missing_ok=True)
                except OSError as exc:
                    app.logger.warning("Impossibile rimuovere il segnale di annullamento: %s", exc)


@app.post("/api/standalone/models/download")
def start_standalone_model_download():
    payload = request.get_json(force=True)
    model_id = str(payload.get("model_id") or "")
    try:
        model_dir = _standalone_model_directory(model_id)
    except ValueError as exc:
        return jsonify({"ok": False, "message": str(exc)}), 400
    model = _standalone_model_record(model_id)
    if model is None or model.get("catalogued") is not True:
        return jsonify({"ok": False, "message": "Rileva prima il catalogo Hugging Face da Modelli."}), 400
    if model.get("installed") is True:
        return jsonify({"ok": False, "message": "Questo modello risulta già installato."}), 409
    if not _standalone_runtime_available():
        return jsonify({"ok": False, "message": "Configura prima il runtime Standalone nelle Impostazioni."}), 400
    if not STANDALONE_RUNNER.is_file():
        return jsonify({"ok": False, "message": "Componente downloader Standalone non disponibile."}), 500

    with model_download_lock:
        active_downloads = [
            item for item in model_downloads.values() if item["status"] in {"queued", "running"}
        ]
        active = next((item for item in active_downloads if item["model_type"] == model_id), None)
        if active:
            return jsonify({"ok": True, "download": public_model_download(active)})
        if active_downloads:
            return jsonify(
                {
                    "ok": False,
                    "message": "È già in corso un altro download. Attendi o annullalo prima di avviarne un altro.",
                }
            ), 409
        download_id = uuid.uuid4().hex[:12]
        cancel_path = str(Path(tempfile.gettempdir()) / f"blackbone-model-download-{download_id}.cancel")
        model_downloads[download_id] = {
            "id": download_id,
            "engine": "standalone",
            "model_type": model_id,
            "model_name": str(model.get("name") or model_id),
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "cancel_path": cancel_path,
            "status": "queued",
            "progress": 0,
            "message": "Download in coda…",
            "cancel_requested": False,
        }
    worker = threading.Thread(
        target=run_standalone_model_download,
        args=(download_id, model_id, model_dir, str(STANDALONE_RUNTIME_PYTHON)),
        daemon=True,
    )
    worker.start()
    return jsonify({"ok": True, "download": public_model_download(model_downloads[download_id])}), 202


@app.get("/api/standalone/model-downloads")
def get_standalone_model_downloads():
    with model_download_lock:
        current = [
            public_model_download(item)
            for item in model_downloads.values()
            if item.get("engine") == "standalone"
        ]
        current.sort(key=lambda item: item["created_at"], reverse=True)
        return jsonify(current)


@app.post("/api/standalone/model-downloads/<download_id>/cancel")
def cancel_standalone_model_download(download_id):
    with model_download_lock:
        download = model_downloads.get(download_id)
        if download is None or download.get("engine") != "standalone":
            return jsonify({"ok": False, "message": "Download non trovato."}), 404
        if download["status"] not in {"queued", "running"}:
            return jsonify({"ok": False, "message": "Il download è già terminato."}), 409
        try:
            Path(download["cancel_path"]).touch()
        except OSError as exc:
            app.logger.exception("Impossibile annullare il download Standalone")
            return jsonify({"ok": False, "message": "Impossibile annullare il download: " + str(exc)}), 500
        download["cancel_requested"] = True
        download["message"] = "Annullamento del download…"
        process = download.get("process")
        if process is None:
            download.update(status="cancelled", message="Download annullato.")
        elif process.poll() is None:
            try:
                process.terminate()
            except OSError as exc:
                app.logger.warning(
                    "Il segnale di annullamento è stato registrato, ma il downloader %s non si è arrestato subito: %s",
                    download_id,
                    exc,
                )
    return jsonify({"ok": True})


@app.get("/api/wan2gp/models")
def wan2gp_models():
    cfg = read_config()
    root = Path(str(cfg.get("wan_root", "")).strip()).expanduser()
    py_exe = _configured_wangp_python(root, str(cfg.get("wan_python", "")).strip())
    if not root.is_dir() or not (root / "shared" / "api.py").exists():
        return jsonify({"ok": False, "message": "Prima verifica l'installazione WanGP da Impostazioni; shared/api.py deve essere presente.", "models": []}), 400
    if not py_exe:
        return jsonify({"ok": False, "message": "Prima verifica WanGP e PyTorch nell'ambiente Python di WanGP configurato.", "models": []}), 400
    valid, detail = _probe_python(py_exe, root)
    if not valid:
        return jsonify({"ok": False, "message": "Verifica installazione obbligatoria non superata: " + detail[-400:], "models": []}), 400
    helper = BASE / "wan_discovery.py"
    try:
        proc = subprocess.run([py_exe, str(helper), str(root)], cwd=str(root), capture_output=True, text=True, timeout=90, encoding="utf-8", errors="replace", env=_clean_env_for_python(py_exe))
        lines = [line for line in proc.stdout.splitlines() if line.strip().startswith("{")]
        data = json.loads(lines[-1]) if lines else {"ok": False, "error": (proc.stderr or proc.stdout)[-1200:]}
        if proc.returncode != 0 or not data.get("ok"):
            return jsonify({"ok": False, "message": data.get("error", "Rilevamento modelli fallito."), "models": []}), 500
        data["scanned_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        data["wan_root"] = str(root.resolve())
        data["wan_python"] = str(Path(py_exe).resolve())
        temporary_path = MODEL_INVENTORY_PATH.with_suffix(".json.tmp")
        try:
            temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            temporary_path.replace(MODEL_INVENTORY_PATH)
        except OSError as exc:
            app.logger.error("Impossibile salvare il catalogo modelli rilevato: %s", exc)
            temporary_path.unlink(missing_ok=True)
            return jsonify({"ok": False, "message": "Modelli rilevati, ma non è stato possibile salvare il catalogo su disco: " + str(exc), "models": []}), 500
        return jsonify(data)
    except subprocess.TimeoutExpired:
        return jsonify({"ok": False, "message": "WanGP non ha risposto entro 90 secondi. La prima inizializzazione API può essere lenta; riprova dopo aver aperto WanGP.", "models": []}), 504
    except Exception as exc:
        return jsonify({"ok": False, "message": str(exc), "models": []}), 500

def public_model_download(download):
    return {key: value for key, value in download.items() if key not in {"process", "cancel_requested", "cancel_path"}}

def update_saved_model_status(model_type):
    data = json.loads(MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
    models = data.get("models")
    if not isinstance(models, list):
        raise ValueError("Il catalogo modelli salvato non contiene una lista valida.")
    model = next((item for item in models if item.get("id") == model_type), None)
    if model is None:
        raise ValueError("Il modello scaricato non è più presente nel catalogo salvato.")
    model["installed"] = True
    model["availability"] = True
    data["scanned_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    temporary_path = MODEL_INVENTORY_PATH.with_suffix(".json.tmp")
    temporary_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary_path.replace(MODEL_INVENTORY_PATH)

def run_model_download(download_id, root, python_executable, model_type):
    with model_download_lock:
        download = model_downloads[download_id]
        if download["cancel_requested"]:
            download.update(status="cancelled", message="Download annullato.")
            return
        download.update(status="running", message="Avvio downloader WanGP…")
    try:
        process = subprocess.Popen(
            [python_executable, "-u", str(MODEL_DOWNLOAD_RUNNER), root, model_type, download["cancel_path"]],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=_clean_env_for_python(python_executable),
        )
        with model_download_lock:
            download["process"] = process
            if download["cancel_requested"]:
                process.terminate()
        error_message = ""
        for line in iter(process.stdout.readline, ""):
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            with model_download_lock:
                download = model_downloads[download_id]
                if event.get("event") == "status":
                    download["message"] = str(event.get("message") or "Preparazione download…")
                elif event.get("event") == "progress":
                    progress = event.get("progress") or {}
                    total = progress.get("total")
                    completed = progress.get("completed") or 0
                    file_percent = min(100, int(completed * 100 / total)) if isinstance(total, (int, float)) and total > 0 else None
                    file_index = progress.get("file_index", 1)
                    file_count = progress.get("file_count", 1)
                    if file_percent is not None:
                        download["progress"] = min(99, int(((file_index - 1 + file_percent / 100) / max(file_count, 1)) * 100))
                    filename = progress.get("filename") or "file modello"
                    download["message"] = f"File {file_index}/{file_count}: {filename}" + (f" · {file_percent}%" if file_percent is not None else "")
                elif event.get("event") == "error":
                    error_message = str(event.get("message") or "Download del modello non riuscito.")
                    download["message"] = error_message
        return_code = process.wait()
        with model_download_lock:
            download = model_downloads[download_id]
            cancelled = download["cancel_requested"]
        if cancelled:
            with model_download_lock:
                download.update(status="cancelled", message="Download annullato.")
            return
        if return_code != 0:
            raise RuntimeError(error_message or "Il downloader WanGP è terminato con errore.")
        update_saved_model_status(model_type)
        with model_download_lock:
            download.update(status="completed", progress=100, message="File modello scaricati. Modello pronto all’uso.")
    except Exception as exc:
        app.logger.exception("Download del modello %s non riuscito", model_type)
        with model_download_lock:
            download = model_downloads[download_id]
            if download["cancel_requested"]:
                download.update(status="cancelled", message="Download annullato.")
            else:
                download.update(status="error", message=str(exc))
    finally:
        with model_download_lock:
            download = model_downloads.get(download_id)
            if download:
                download.pop("process", None)
                try:
                    Path(download["cancel_path"]).unlink(missing_ok=True)
                except OSError as exc:
                    app.logger.warning("Impossibile rimuovere il segnale temporaneo di annullamento: %s", exc)

@app.post("/api/wan2gp/models/<model_type>/download")
def start_model_download(model_type):
    if not MODEL_INVENTORY_PATH.exists():
        return jsonify({"ok": False, "message": "Rileva prima il catalogo WanGP da Modelli."}), 400
    try:
        inventory = json.loads(MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        app.logger.error("Impossibile leggere il catalogo modelli: %s", exc)
        return jsonify({"ok": False, "message": "Il catalogo modelli salvato non è leggibile: " + str(exc)}), 500
    model = next((item for item in inventory.get("models", []) if item.get("id") == model_type), None)
    if model is None or model.get("catalogued") is not True:
        return jsonify({"ok": False, "message": "Il modello non è presente nel catalogo WanGP verificato."}), 404
    if model.get("installed") is True:
        return jsonify({"ok": False, "message": "Questo modello risulta già installato."}), 409

    config = read_config()
    root = str(Path(str(config.get("wan_root", "")).strip()).expanduser().resolve())
    python_executable = str(Path(str(config.get("wan_python", "")).strip()).expanduser().resolve())
    if not Path(root, "shared", "api.py").is_file():
        return jsonify({"ok": False, "message": "Il percorso WanGP configurato non contiene shared/api.py."}), 400
    python_executable = _configured_wangp_python(root, python_executable)
    if not python_executable:
        return jsonify({"ok": False, "message": "L'ambiente Python di WanGP configurato non è più disponibile. Verifica l'ambiente e riprova."}), 400
    valid, detail = _probe_python(python_executable, Path(root))
    if not valid:
        return jsonify({"ok": False, "message": "L'ambiente Python di WanGP non supera la verifica PyTorch: " + detail[-400:]}), 400
    if Path(str(inventory.get("wan_root", ""))).resolve() != Path(root):
        return jsonify({"ok": False, "message": "Il catalogo salvato appartiene a un’altra installazione WanGP. Rileva di nuovo i modelli."}), 409
    if not MODEL_DOWNLOAD_RUNNER.is_file():
        app.logger.error("Downloader WanGP non trovato: %s", MODEL_DOWNLOAD_RUNNER)
        return jsonify({"ok": False, "message": "Il componente per il download modelli non è disponibile."}), 500

    with model_download_lock:
        active_downloads = [item for item in model_downloads.values() if item["status"] in {"queued", "running"}]
        active = next((item for item in active_downloads if item["model_type"] == model_type), None)
        if active:
            return jsonify({"ok": True, "download": public_model_download(active)})
        if active_downloads:
            return jsonify({"ok": False, "message": "È già in corso il download di un altro modello. Attendi o annullalo prima di avviarne un altro."}), 409
        download_id = uuid.uuid4().hex[:12]
        cancel_path = str(Path(tempfile.gettempdir()) / f"blackbone-model-download-{download_id}.cancel")
        model_downloads[download_id] = {
            "id": download_id,
            "engine": "wan2gp",
            "model_type": model_type,
            "model_name": str(model.get("name") or model_type),
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "cancel_path": cancel_path,
            "status": "queued",
            "progress": 0,
            "message": "Download in coda…",
            "cancel_requested": False,
        }
        download = model_downloads[download_id]
    worker = threading.Thread(
        target=run_model_download,
        args=(download_id, root, python_executable, model_type),
        daemon=True,
    )
    worker.start()
    return jsonify({"ok": True, "download": public_model_download(download)}), 202

@app.get("/api/wan2gp/model-downloads")
def get_model_downloads():
    with model_download_lock:
        current = sorted(
            (item for item in model_downloads.values() if item.get("engine", "wan2gp") == "wan2gp"),
            key=lambda item: item["created_at"],
            reverse=True,
        )
        return jsonify([public_model_download(item) for item in current])

@app.post("/api/wan2gp/model-downloads/<download_id>/cancel")
def cancel_model_download(download_id):
    with model_download_lock:
        download = model_downloads.get(download_id)
        if download is None:
            return jsonify({"ok": False, "message": "Download non trovato."}), 404
        if download["status"] not in {"queued", "running"}:
            return jsonify({"ok": False, "message": "Il download è già terminato."}), 409
        process = download.get("process")
        if process is not None:
            try:
                Path(download["cancel_path"]).touch()
            except OSError as exc:
                app.logger.error("Impossibile segnalare l'annullamento del download: %s", exc)
                return jsonify({"ok": False, "message": "Impossibile annullare il download: " + str(exc)}), 500
        download["cancel_requested"] = True
        download["message"] = "Annullamento del download…"
        if process is None:
            download.update(status="cancelled", message="Download annullato.")
    return jsonify({"ok": True})

@app.get("/api/wan2gp/models/cache")
def wan2gp_models_cache():
    if not MODEL_INVENTORY_PATH.exists():
        return jsonify({"ok": True, "available": False, "models": []})
    try:
        data = json.loads(MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("models"), list):
            raise ValueError("Il catalogo salvato non contiene una lista valida di modelli.")
        return jsonify({**data, "ok": True, "available": True})
    except (OSError, ValueError, TypeError) as exc:
        app.logger.error("Impossibile leggere il catalogo modelli salvato: %s", exc)
        return jsonify({"ok": False, "available": False, "models": [], "message": "Il catalogo modelli salvato non è leggibile: " + str(exc)}), 500

@app.get("/outputs/<path:filename>")
def outputs(filename):
    with lock:
        job = next((j for j in jobs if Path(str(j.get("output", ""))).name == filename), None)
        job_directory = job.get("output_dir") if job else None
    with state_lock:
        saved_directory = completed_output_dirs.get(filename)
    directory = Path(job_directory) if job_directory else Path(saved_directory) if saved_directory else None
    return send_from_directory(directory or output_directory(), filename)

purge_stale_inputs(max_age_seconds=None)

# Agent API for BlackBone Assistant
import sys as _sys
_sys.modules.setdefault("app", _sys.modules[__name__])
try:
    import agent_api
except Exception as e:
    print('agent_api import failed:', e)

if __name__ == "__main__":
    start_discord_presence()
    try:
        app.run(host="127.0.0.1", port=5050, debug=False, threaded=True)
    finally:
        stop_discord_presence()
        try:
            (BASE / "session_state.json").unlink(missing_ok=True)
        except Exception:
            pass

