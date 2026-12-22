"""
Downloads the translator models during installation (run by setup_translator.bat inside venv_tr).
Uses the same cache folders as tr_worker.py. Never fatal: whatever fails is downloaded at the first start.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
CACHE = ROOT / "tr_cache"
os.environ.setdefault("COQUI_TOS_AGREED", "1")
os.environ.setdefault("HF_HOME", str(CACHE / "hf"))
os.environ.setdefault("TTS_HOME", str(CACHE / "tts"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

size = os.environ.get("BB_WHISPER", "turbo")
try:   # without an NVIDIA GPU only the small model is ever used
    mode = json.loads((ROOT / "compute.json").read_text(encoding="utf-8")).get("mode", "cuda")
    if mode != "cuda":
        size = "small"
except Exception:
    pass

ASR_REPO = {"turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}   # same table as tr_worker.py


def step(n, title, fn):
    print(f"\n[{n}/3] {title}", flush=True)
    try:
        fn()
        print("      OK", flush=True)
    except Exception as e:
        print(f"      skipped ({type(e).__name__}: {e}); it will be downloaded at the first start", flush=True)


def whisper():
    from huggingface_hub import snapshot_download
    snapshot_download(ASR_REPO.get(size, f"Systran/faster-whisper-{size}"))


def nllb():
    from huggingface_hub import snapshot_download
    snapshot_download("facebook/nllb-200-distilled-600M",
                      ignore_patterns=["*.msgpack", "*.h5", "*.ot", "tf_model*", "flax_model*", "rust_model*"])


def xtts():
    from TTS.utils.manage import ModelManager
    ModelManager().download_model("tts_models/multilingual/multi-dataset/xtts_v2")


step(1, f"Speech recognition ({size})", whisper)
step(2, "Translator (NLLB)", nllb)
step(3, "Voice engine (XTTS v2)", xtts)
print("\nModels ready.", flush=True)
