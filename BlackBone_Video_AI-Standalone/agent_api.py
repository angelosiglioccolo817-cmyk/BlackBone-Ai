"""Agent API for BlackBone Video AI (Flask): lets BlackBone Assistant control this app."""
import json
import re
import threading
import time
import uuid
from pathlib import Path

from flask import jsonify, request

import app as _A

_jobs = {}
_tools = {}
_lock = threading.Lock()

_STATE = {}
_SESSION_STATE_PATH = _A.BASE / "session_state.json"
_session_lock = threading.Lock()


def _save_session_state():
    try:
        _SESSION_STATE_PATH.write_text(
            json.dumps(_STATE, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def _load_session_state():
    try:
        if _SESSION_STATE_PATH.is_file():
            data = json.loads(_SESSION_STATE_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                _STATE.update(data)
    except Exception:
        _STATE.clear()


# Ogni avvio parte pulito: non si carica lo stato salvato e si rimuove
# eventuale residuo di session_state.json lasciato da chiusure non pulite.
try:
    _SESSION_STATE_PATH.unlink(missing_ok=True)
except Exception:
    pass


def _tool(name, description, properties=None, required=None):
    def deco(fn):
        _tools[name] = {"fn": fn, "schema": {
            "name": name, "description": description,
            "parameters": {"type": "object", "properties": properties or {},
                           "required": required if required is not None else list((properties or {}).keys())}}}
        return fn
    return deco


_MODE_CAPS = {
    "text-to-video": "text_to_video",
    "image-to-video": "image_to_video",
    "video-to-video": "video_to_video",
    "video-continuation": "video_continuation",
}

# Defaults mirror app.generate(); numeric ranges mirror its clamps.
_VIDEO_DEFAULTS = {
    "mode": "text-to-video", "resolution": "832x480", "fps": 24, "duration": 5.0,
    "steps": 30, "guidance": 5.0, "seed": -1, "quality": "Bilanciato",
    "sampler": "", "audio_enabled": False, "generate_speech": False,
    "audio_guidance_scale": 0.0, "audio_prompt": "", "video_stg_scale": 0.0,
    "modality_guidance_scale": 1.0, "guidance_rescale": 0.0,
    "apply_postprocessing": False, "upscale": "none", "interpolation": "none",
    "codec": "h264", "encode_quality": 23, "bitrate_mbps": 8,
    "input_video_strength": 0.5, "keep_source_frames": 0, "keep_character": False,
}
_VIDEO_NUMERIC = {  # name -> (min, max, integer?)
    "duration": (1.0, 20.0, False), "steps": (1, 100, True),
    "guidance": (0.0, 20.0, False), "seed": (-1, 2147483647, True),
    "audio_guidance_scale": (0.0, 10.0, False), "video_stg_scale": (0.0, 10.0, False),
    "modality_guidance_scale": (0.0, 20.0, False), "guidance_rescale": (0.0, 1.0, False),
    "encode_quality": (0, 51, True), "bitrate_mbps": (1, 50, True),
    "input_video_strength": (0.0, 1.0, False), "keep_source_frames": (0, 500, True),
}
_VIDEO_ENUMS = {
    "mode": ("text-to-video", "image-to-video", "video-to-video", "video-continuation", "character-swap"),
    "codec": ("h264", "h265", "vp9"),
    "upscale": ("none", "2x"), "interpolation": ("none", "2x"),
    "quality": ("veloce", "bilanciato", "massima qualità"),
}
_QUALITY_CANONICAL = {"veloce": "Veloce", "bilanciato": "Bilanciato", "massima qualità": "Massima qualità"}
_VIDEO_BOOLS = ("audio_enabled", "generate_speech", "apply_postprocessing", "keep_character")

_RESOLUTIONS_DESC = ", ".join(_A.ALLOWED_RESOLUTIONS)
_VIDEO_PROPS = {
    "mode": {"type": "string", "enum": list(_VIDEO_ENUMS["mode"]),
             "description": "generation mode (character-swap: WanGP engine only, needs a source video + a reference person photo)"},
    "resolution": {"type": "string",
                   "description": "one of: " + _RESOLUTIONS_DESC},
    "fps": {"type": "integer", "description": "16, 24 or 30 (default 24)"},
    "duration": {"type": "number", "description": "seconds, 1-20 (the model's frame limit may be lower)"},
    "steps": {"type": "integer", "description": "inference steps 1-100 (default 30)"},
    "guidance": {"type": "number", "description": "guidance scale 0-20 (default 5)"},
    "seed": {"type": "integer", "description": "-1 = random, otherwise 0..2147483647"},
    "quality": {"type": "string", "enum": list(_QUALITY_CANONICAL.values()),
                "description": "quality preset (UI segmented control)"},
    "negative_prompt": {"type": "string", "description": "things to avoid in the generation"},
    "sampler": {"type": "string", "description": "optional sampler/scheduler: euler, euler_a, dpm++, uni_pc (only if the model exposes one)"},
    "audio_enabled": {"type": "boolean", "description": "generate the audio track (audio-capable models only)"},
    "generate_speech": {"type": "boolean", "description": "audible speech/dialogue in the audio (audio-capable models only)"},
    "audio_prompt": {"type": "string", "description": "audio direction: sounds or dialogue to generate"},
    "audio_guidance_scale": {"type": "number", "description": "audio guidance 0-10 (default 0; audio models only)"},
    "video_stg_scale": {"type": "number", "description": "advanced, 0-10 (default 0; only if the model exposes it)"},
    "modality_guidance_scale": {"type": "number", "description": "advanced, 0-20 (default 1; only if the model exposes it)"},
    "guidance_rescale": {"type": "number", "description": "advanced, 0-1 (default 0; only if the model exposes it)"},
    "apply_postprocessing": {"type": "boolean", "description": "apply upscale/interpolation/encode settings after generation"},
    "upscale": {"type": "string", "enum": ["none", "2x"], "description": "post-processing upscale"},
    "interpolation": {"type": "string", "enum": ["none", "2x"], "description": "post-processing frame interpolation (2x fps)"},
    "codec": {"type": "string", "enum": ["h264", "h265", "vp9"], "description": "output codec for post-processing"},
    "encode_quality": {"type": "integer", "description": "0-51, lower is better (default 23)"},
    "bitrate_mbps": {"type": "integer", "description": "1-50 Mbps (default 8)"},
    "input_video_strength": {"type": "number", "description": "video modes: 0-1 (default 0.5), how strongly the source video drives the result"},
    "keep_source_frames": {"type": "integer", "description": "video modes: source frames kept, 0-500 (default 0)"},
    "keep_character": {"type": "boolean", "description": "video modes: faithful appearance and the source voice"},
}
_VIDEO_KEYS = list(_VIDEO_PROPS)


def _validate_video_values(values):
    """Returns an error string, or None while clamping/coercing values in place."""
    if "resolution" in values and str(values["resolution"]).strip().lower() not in _A.ALLOWED_RESOLUTIONS:
        return ("Risoluzione non supportata: %s. Valori ammessi: %s."
                % (values["resolution"], _RESOLUTIONS_DESC))
    if "fps" in values and values["fps"] not in _A.ALLOWED_FPS:
        return "FPS non supportati: usa uno tra %s." % ", ".join(str(f) for f in _A.ALLOWED_FPS)
    for name, allowed in _VIDEO_ENUMS.items():
        if name in values and str(values[name]).strip().lower() not in allowed:
            return "%s non valido: %r. Valori ammessi: %s." % (name, values[name], ", ".join(allowed))
    for name in ("mode", "codec", "upscale", "interpolation"):
        if name in values:
            values[name] = str(values[name]).strip().lower()
    if "quality" in values:
        values["quality"] = _QUALITY_CANONICAL[str(values["quality"]).strip().lower()]
    if "sampler" in values and values["sampler"] and not re.fullmatch(r"[A-Za-z0-9_+.-]{1,48}", str(values["sampler"])):
        return "Sampler non valido."
    for name, (lo, hi, is_int) in _VIDEO_NUMERIC.items():
        if name not in values or values[name] is None:
            continue
        try:
            v = int(values[name]) if is_int else float(values[name])
        except (TypeError, ValueError):
            return "%s deve essere un numero." % name
        values[name] = max(lo, min(hi, v))
    for name in _VIDEO_BOOLS:
        if name in values:
            values[name] = values[name] is True or str(values[name] or "").strip().lower() in ("1", "true", "on", "yes")
    return None


def _effective_settings():
    out = dict(_VIDEO_DEFAULTS)
    for k in out:
        if k in _STATE:
            out[k] = _STATE[k]
    return out


def _model_summary(m):
    caps = m.get("capabilities") if isinstance(m.get("capabilities"), dict) else {}
    modes = [mode for mode, key in _MODE_CAPS.items() if caps.get(key) is True]
    if caps.get("reference_images") is True and caps.get("control_video") is True:
        modes.append("character-swap")  # metaswap: reference photo + control video (WanGP)
    modes = modes or None
    return {
        "id": m.get("id"), "name": m.get("name") or m.get("id"),
        "family": m.get("family") or "",
        "modes": modes,
        "audio_output": bool(caps.get("audio_output")),
        "reference_images": bool(caps.get("reference_images")),
        "control_video": bool(caps.get("control_video")),
        "frames_minimum": m.get("frames_minimum"),
        "frames_maximum": m.get("frames_maximum"),
        "fps": m.get("fps"),
        "installed": True,
    }


@_tool("get_settings", "Get the current engine, selected model, prompt, and all effective video settings (stored values with generation defaults), plus the allowed resolutions/fps.", {})
def get_settings():
    cfg = _A.read_config()
    return {"engine": _STATE.get("engine", cfg.get("engine")),
            "wan_model_type": _STATE.get("wan_model_type", cfg.get("wan_model_type")),
            "default_model": _STATE.get("default_model", cfg.get("default_model")),
            "prompt": _STATE.get("prompt", cfg.get("prompt", "")),
            "negative_prompt": _STATE.get("negative_prompt", cfg.get("negative_prompt", "")),
            "settings": _effective_settings(),
            "allowed_resolutions": list(_A.ALLOWED_RESOLUTIONS),
            "allowed_fps": list(_A.ALLOWED_FPS)}


@_tool("list_installed_models", "List installed models for the current engine, with the modes each supports (e.g. text-to-video), audio_output, fps and frame limits. Check this before choosing a model or options.", {})
def list_installed_models():
    cfg = _A.read_config()
    engine = _STATE.get("engine", cfg.get("engine", "wan2gp"))
    if engine == "standalone":
        if not _A.STANDALONE_MODEL_INVENTORY_PATH.is_file():
            return {"engine": engine, "models": []}
        data = json.loads(_A.STANDALONE_MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
        models = []
        for m in data.get("models", []):
            if not isinstance(m, dict) or not m.get("id"):
                continue
            if _A._standalone_model_is_complete(m, _A._standalone_model_directory(m["id"])):
                models.append(_model_summary(m))
        return {"engine": engine, "models": models}
    # wan2gp
    if not _A.MODEL_INVENTORY_PATH.is_file():
        return {"engine": engine, "models": []}
    data = json.loads(_A.MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
    models = []
    for m in data.get("models", []):
        if not isinstance(m, dict) or not m.get("id"):
            continue
        if m.get("installed") is True or m.get("availability") is True:
            models.append(_model_summary(m))
    return {"engine": engine, "models": models}


@_tool("set_engine", "Set the generation engine (wan2gp or standalone). This changes ONLY the engine, not the selected model. Use select_model to choose a model. Temporary (memory only): applies only while the app is open; config.json is not modified.", {"engine": {"type": "string"}}, ["engine"])
def set_engine(engine):
    engine = str(engine).strip().lower()
    if engine not in {"wan2gp", "standalone"}:
        return {"error": "Motore non valido. Usa 'wan2gp' o 'standalone'."}
    cfg = _A.read_config()
    previous = _STATE.get("engine", cfg.get("engine"))
    _STATE["engine"] = engine
    _save_session_state()
    return {"previous": previous, "engine": engine, "changed": previous != engine,
            "note": "Impostazione temporanea: vale solo finché l'app è aperta."}


@_tool("select_model", "Select an installed model by id for generation. This does NOT change the engine. Call this whenever the user asks to select a model, even if it appears already selected. Call list_installed_models first to get valid ids. Temporary (memory only): applies only while the app is open; config.json is not modified.", {"model_id": {"type": "string"}}, ["model_id"])
def select_model(model_id):
    model_id = str(model_id).strip()
    cfg = _A.read_config()
    engine = _STATE.get("engine", cfg.get("engine", "wan2gp"))
    if engine == "standalone":
        rec = _A._standalone_model_record(model_id)
        if rec is None or rec.get("installed") is not True:
            return {"error": f"Modello Standalone non installato: {model_id}"}
    else:
        if not _A.MODEL_INVENTORY_PATH.is_file():
            return {"error": "Catalogo modelli WanGP non disponibile."}
        data = json.loads(_A.MODEL_INVENTORY_PATH.read_text(encoding="utf-8"))
        rec = next((m for m in data.get("models", []) if m.get("id") == model_id), None)
        if rec is None:
            return {"error": f"Modello WanGP non trovato: {model_id}"}
        if not (rec.get("installed") is True or rec.get("availability") is True):
            return {"error": f"Modello WanGP non installato: {model_id}"}
    _STATE["wan_model_type"] = model_id
    _STATE["default_model"] = (rec.get("name") if isinstance(rec, dict) else None) or model_id
    _save_session_state()
    return {"selected": model_id, "engine": engine}


@_tool("set_video_settings", "Store default video generation settings for the next generations. All parameters optional; only provided ones are changed. Covers mode, resolution, fps, duration, steps, guidance, seed, quality, sampler, audio options (audio_enabled, generate_speech, audio_prompt, audio_guidance_scale), advanced guidance (video_stg_scale, modality_guidance_scale, guidance_rescale), post-processing (apply_postprocessing, upscale, interpolation, codec, encode_quality, bitrate_mbps) and video-source options (input_video_strength, keep_source_frames, keep_character). Modes include character-swap (WanGP engine only; needs a source video + reference person photo at generation time). Check list_installed_models first: audio/advanced options only work on models that expose them. Temporary (memory only): applies only while the app is open; config.json is not modified.", _VIDEO_PROPS, [])
def set_video_settings(mode=None, resolution=None, fps=None, duration=None, steps=None,
                       guidance=None, seed=None, quality=None, negative_prompt=None, sampler=None,
                       audio_enabled=None, generate_speech=None, audio_prompt=None, audio_guidance_scale=None,
                       video_stg_scale=None, modality_guidance_scale=None, guidance_rescale=None,
                       apply_postprocessing=None, upscale=None, interpolation=None, codec=None,
                       encode_quality=None, bitrate_mbps=None, input_video_strength=None,
                       keep_source_frames=None, keep_character=None):
    values = {k: v for k, v in locals().items()
              if k in _VIDEO_KEYS and v is not None}
    error = _validate_video_values(values)
    if error:
        return {"error": error}
    _STATE.update(values)
    _save_session_state()
    return {"ok": True, "settings": _effective_settings()}


@_tool("set_prompt", "Set the default prompt for video generation. Temporary (memory only): applies only while the app is open; config.json is not modified.", {"prompt": {"type": "string"}, "negative_prompt": {"type": "string"}}, ["prompt"])
def set_prompt(prompt, negative_prompt=None):
    _STATE["prompt"] = str(prompt)
    if negative_prompt is not None:
        _STATE["negative_prompt"] = str(negative_prompt)
    _save_session_state()
    return {"ok": True, "prompt_set": bool(_STATE["prompt"]), "negative_prompt": bool(_STATE.get("negative_prompt", ""))}


@_tool("generate_video", "Generate a video now. Uses the stored prompt/settings (set_prompt/set_video_settings) unless overridden here; every parameter is optional if already stored. Supports all generation options: mode, resolution, fps, duration, steps, guidance, seed, quality, sampler, audio (audio_enabled, generate_speech, audio_prompt, audio_guidance_scale), advanced guidance (video_stg_scale, modality_guidance_scale, guidance_rescale), post-processing (apply_postprocessing, upscale, interpolation, codec, encode_quality, bitrate_mbps) and video-source options (input_video_strength, keep_source_frames, keep_character, source_job_id, source_path, reference_path). For image-to-video/video-to-video/video-continuation attach the source in the Video AI UI, pass source_path (absolute local file path), or use source_job_id for queued videos. character-swap (WanGP engine only; the model must support reference_images + control_video) replaces the person in a source video with the person from a reference photo: pass source_path (source video) + reference_path (person photo) or attach both in the UI; the prompt is optional and the duration follows the source video. Returns the queued job; queued/running is not finished. Temporary (memory only) settings apply only while the app is open.", dict(_VIDEO_PROPS, prompt={"type": "string", "description": "video prompt (falls back to the stored prompt)"}, model_type={"type": "string", "description": "override the selected model id for this generation"}, source_job_id={"type": "string", "description": "reuse a queued/generated video as source (video-to-video/video-continuation only)"}, source_path={"type": "string", "description": "absolute path of a local source file (image for image-to-video, video for the video modes and character-swap); the same file you would attach in the UI"}, reference_path={"type": "string", "description": "character-swap only: absolute path of the reference person photo (PNG/JPG/WEBP/BMP)"}), [])
def generate_video(prompt=None, mode=None, resolution=None, fps=None, duration=None, steps=None,
                   guidance=None, seed=None, quality=None, negative_prompt=None, sampler=None,
                   audio_enabled=None, generate_speech=None, audio_prompt=None, audio_guidance_scale=None,
                   video_stg_scale=None, modality_guidance_scale=None, guidance_rescale=None,
                   apply_postprocessing=None, upscale=None, interpolation=None, codec=None,
                   encode_quality=None, bitrate_mbps=None, input_video_strength=None,
                   keep_source_frames=None, keep_character=None, model_type=None, source_job_id=None, source_path=None, reference_path=None):
    cfg = _A.read_config()
    overrides = {k: v for k, v in locals().items()
                 if k in _VIDEO_KEYS and v is not None}
    error = _validate_video_values(overrides)
    if error:
        return {"error": error}
    payload = {}
    payload["prompt"] = prompt if prompt is not None else _STATE.get("prompt", "")
    # stored settings first, explicit overrides on top
    merged = _effective_settings()
    merged.update(overrides)
    if not str(payload.get("prompt", "")).strip() and merged.get("mode") != "character-swap":
        return {"error": "Prompt mancante. Imposta il prompt prima di generare."}
    neg = _STATE.get("negative_prompt", cfg.get("negative_prompt", ""))
    if "negative_prompt" in overrides:
        neg = overrides["negative_prompt"]
    for k in _VIDEO_KEYS:
        if k == "negative_prompt":
            continue
        if merged.get(k) is not None:
            payload[k] = merged[k]
    payload["negative_prompt"] = neg
    if source_job_id:
        payload["source_job_id"] = source_job_id
    elif _STATE.get("source_job_id"):
        payload["source_job_id"] = _STATE["source_job_id"]
    if model_type and str(model_type).strip():
        payload["model_type"] = str(model_type).strip()
    elif "model_type" not in payload or not str(payload.get("model_type", "")).strip():
        payload["model_type"] = _STATE.get("wan_model_type", cfg.get("wan_model_type", ""))
    payload.setdefault("model", _STATE.get("default_model", cfg.get("default_model", "")))
    payload.setdefault("engine", _STATE.get("engine", cfg.get("engine", "wan2gp")))
    # Local source/reference files: the same files the UI attaches as uploads.
    mode_now = merged.get("mode")
    uploads = {}

    def _check_file(raw, kinds, label):
        p = Path(str(raw)).expanduser()
        if not p.is_file():
            return None, f"{label} non trovato: {raw}"
        if p.suffix.lower() not in kinds:
            return None, f"{label}: formato non valido ({p.suffix or 'nessuna estensione'})."
        return p, None

    _IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
    _VID = {".mp4", ".webm", ".mov", ".mkv"}
    if reference_path and mode_now != "character-swap":
        return {"error": "reference_path (foto della persona) è solo per la modalità character-swap."}
    if source_path:
        p, err = _check_file(source_path, _IMG if mode_now == "image-to-video" else _VID, "File sorgente")
        if err:
            return {"error": err}
        uploads["source_file"] = p
    if reference_path:
        p, err = _check_file(reference_path, _IMG, "Foto di riferimento")
        if err:
            return {"error": err}
        uploads["reference_file"] = p
    # run generate within request context
    handles = []
    try:
        if uploads:
            form = {k: ("true" if v is True else "false" if v is False else str(v))
                    for k, v in payload.items() if v is not None}
            for key, p in uploads.items():
                h = open(p, "rb")
                handles.append(h)
                form[key] = (h, p.name)
            ctx = _A.app.test_request_context("/api/generate", method="POST", data=form,
                                                content_type="multipart/form-data")
        else:
            ctx = _A.app.test_request_context("/api/generate", method="POST", json=payload)
        with ctx:
            resp = _A.generate()
            if isinstance(resp, tuple):
                resp = resp[0]
            try:
                data = resp.get_json()
            except Exception:
                data = {"error": str(resp)}
    finally:
        for h in handles:
            h.close()
    if isinstance(data, dict) and data.get("job_id"):
        _jobs[data["job_id"]] = {"status": "queued"}
    return data


@_A.app.route("/agent/manifest")
def manifest():
    return jsonify({"tools": [t["schema"] for t in _tools.values()]})


@_A.app.route("/agent/state")
def agent_state():
    return jsonify(dict(_STATE))


@_A.app.route("/agent/call/<name>", methods=["POST"])
def call(name):
    if name not in _tools:
        return jsonify({"error": "unknown tool"}), 404
    args = request.get_json(force=True) or {}
    jid = uuid.uuid4().hex[:10]

    def run():
        try:
            res = _tools[name]["fn"](**args)
            _jobs[jid] = {"status": "done", "progress": 100, "result": res}
        except Exception as e:
            _jobs[jid] = {"status": "error", "error": str(e)}

    _jobs[jid] = {"status": "running", "message": "Starting…", "progress": None}
    threading.Thread(target=run, daemon=True).start()
    return jsonify({"job_id": jid})


@_A.app.route("/agent/job/<jid>")
def job(jid):
    return jsonify(_jobs.get(jid, {"status": "error", "error": "unknown job"}))
