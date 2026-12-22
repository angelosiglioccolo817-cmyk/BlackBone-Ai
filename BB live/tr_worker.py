"""
BlackBone Live - Translator worker (runs in its own venv: venv_tr).

  speech (16 kHz) -> Whisper (text + language) -> NLLB / Argos (translation) -> XTTS v2 (cloned or built-in voice, 24 kHz)

Results are streamed sentence by sentence, so the first sentence is heard while the next one is still being generated.
XTTS v2 is released under the Coqui Public Model License (non-commercial use).
"""
import base64
import json
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
CACHE = ROOT / "tr_cache"
os.environ.setdefault("COQUI_TOS_AGREED", "1")
os.environ.setdefault("HF_HOME", str(CACHE / "hf"))
os.environ.setdefault("TTS_HOME", str(CACHE / "tts"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import numpy as np
import torch                      # imported before faster_whisper so the CUDA/cuDNN DLLs bundled with torch are found
try:                              # free speed on RTX 20xx and newer: faster matrix maths, no audible difference
    torch.backends.cuda.matmul.allow_tf32 = True; torch.backends.cudnn.allow_tf32 = True
    torch.set_float32_matmul_precision("high")
except Exception:
    pass
import uvicorn
from fastapi import Body, FastAPI
from fastapi.responses import StreamingResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("tr_worker")

WORKER_VER = "2026-11-song8"          # translator.py restarts a worker that runs an older version
app = FastAPI()
STEPS = ("asr", "mt", "tts", "warm")
S = {"state": "idle", "msg": "", "dev": "cpu", "asr": None, "xtts": None, "mt": None, "asr_size": "", "asr_dev": "cpu",
     "steps": {k: "wait" for k in STEPS}, "dl_mb": 0, "ratio": 1.0}
LAT = {}
LOCK = threading.Lock()
_INDEX_UPDATED = False

XTTS_LANGS = {"en", "es", "fr", "de", "it", "pt", "pl", "tr", "ru", "nl", "cs", "ar", "zh", "ja", "hu", "ko", "hi"}
XTTS_CODE = {"zh": "zh-cn"}
BUILTIN = {"f": "Claribel Dervla", "m": "Andrew Chipper"}
ASR_REPO = {"turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}   # large-v3 quality at ~1/6 of the time (multilingual)


def asr_name(size):
    return ASR_REPO.get(size, size)


def asr_compute(size, dev):
    if dev != "cuda":
        return "int8"
    return "int8_float16" if size in ("large-v3", "large-v2", "turbo") else "float16"   # int8 weights: half the VRAM, same speed


NLLB = {"en": "eng_Latn", "it": "ita_Latn", "es": "spa_Latn", "fr": "fra_Latn", "de": "deu_Latn", "pt": "por_Latn",
        "ru": "rus_Cyrl", "zh": "zho_Hans", "ja": "jpn_Jpan", "ko": "kor_Hang", "ar": "arb_Arab", "tr": "tur_Latn",
        "pl": "pol_Latn", "nl": "nld_Latn", "cs": "ces_Latn", "hu": "hun_Latn", "hi": "hin_Deva"}


def step(name, state, msg=None):
    S["steps"][name] = state
    if msg:
        S["msg"] = msg
        log.info(msg)


def _dir_mb(p):
    n = 0
    try:
        for root, _, files in os.walk(p):
            for f in files:
                try: n += os.path.getsize(os.path.join(root, f))
                except OSError: pass
    except Exception:
        pass
    return n / 1048576


def _disk_watch():
    """Shows how much has been downloaded so far, so the user can see something is happening."""
    cands = [CACHE]
    for env in ("LOCALAPPDATA", "APPDATA"):
        if os.environ.get(env):
            cands.append(Path(os.environ[env]) / "tts")
    while S["state"] == "loading":
        S["dl_mb"] = int(sum(_dir_mb(c) for c in cands if c.exists()))
        time.sleep(2)


READY = (CACHE / "models_ready").exists()          # written after the first complete start: from then on nothing is asked to the internet


def _whisper(name, **kw):
    from faster_whisper import WhisperModel
    if READY:
        try:
            return WhisperModel(name, local_files_only=True, **kw)
        except Exception as e:
            log.info("Whisper not found locally (%s): trying online", type(e).__name__)
    return WhisperModel(name, **kw)


def _hf(cls, name, **kw):
    if READY:
        try:
            return cls.from_pretrained(name, local_files_only=True, **kw)
        except Exception as e:
            log.info("%s not found locally (%s): trying online", name, type(e).__name__)
    return cls.from_pretrained(name, **kw)


def free_ram_gb():
    """Free memory (GB) on Windows; None if it cannot be read."""
    try:
        import ctypes

        class MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
        m = MS(); m.dwLength = ctypes.sizeof(MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
        return m.ullAvailPhys / 2 ** 30
    except Exception:
        return None


def _fast_dir(name):
    return CACHE / "mt_fp16" / name.split("/")[-1]


MT_REPO = {"600M": "facebook/nllb-200-distilled-600M", "1.3B": "facebook/nllb-200-distilled-1.3B"}


def _load(size, mt="600M"):
    try:
        S.update(state="loading", dl_mb=0)
        for k in STEPS: S["steps"][k] = "wait"
        threading.Thread(target=_disk_watch, daemon=True).start()
        dev = "cuda" if torch.cuda.is_available() else "cpu"
        S["dev"] = dev

        # 1) + 2) + 3): the three models load at the same time (disk, CPU and GPU work overlap: much faster start)
        errs = []
        name_mt = MT_REPO.get(mt, MT_REPO["600M"])
        fast_ok = (_fast_dir(name_mt) / "ok").exists()
        if mt == "1.3B":
            fr = free_ram_gb(); need = 5.0 if fast_ok else 9.0
            if fr is not None and fr < need:                           # a half-empty RAM makes the big model crawl (hours): use the standard one
                log.warning("Only %.1f GB of free memory (the high quality translator needs about %.0f GB): using the standard translator", fr, need)
                S["msg"] = f"Not enough free memory for the high quality translator ({fr:.1f} GB free): using the standard one"
                mt = "600M"; fast_ok = (_fast_dir(MT_REPO["600M"]) / "ok").exists()
        import importlib
        # Heavy libraries are imported here, ONE AT A TIME, in this single thread. Importing 'transformers' / 'TTS' from two
        # threads at once makes Python fail with "cannot import name 'GPT2Config' from 'transformers'".
        for mod in ("faster_whisper", "transformers", "TTS.api", "TTS.tts.layers.xtts.gpt", "TTS.tts.models.xtts"):
            try:
                importlib.import_module(mod)
            except Exception as e:
                log.warning("import %s failed: %s", mod, e)
        try:
            from transformers import (AutoModelForSeq2SeqLM, AutoTokenizer, GPT2Config, GPT2PreTrainedModel,  # noqa: F401
                                      GenerationConfig, LogitsProcessorList)
        except Exception as e:
            log.warning("transformers classes: %s", e)

        def load_asr():
            # 1) speech recognition
            step("asr", "run", f"1/4 Loading speech recognition ({size}); the first time it downloads the model…")
            asr = None
            if dev == "cuda":
                try:
                    asr = _whisper(asr_name(size), device="cuda", compute_type=asr_compute(size, "cuda"))
                    list(asr.transcribe(np.zeros(16000, np.float32), beam_size=1)[0])   # catches missing cuDNN right away
                    try:   # warms up the word-timestamp path too, so the first song window is not slow
                        rs = np.random.default_rng(0).standard_normal(48000).astype(np.float32) * 0.02
                        list(asr.transcribe(rs, beam_size=1, word_timestamps=True, vad_filter=False)[0])
                    except Exception:
                        pass
                    S["asr_dev"] = "cuda"
                except Exception as e:
                    log.warning("Whisper on GPU failed (%s): falling back to CPU", e)
                    asr = None
            if asr is None:
                asr = _whisper(size if size in ("tiny", "base", "small") else "small", device="cpu", compute_type="int8")
                S["asr_dev"] = "cpu"
            S["asr"], S["asr_size"] = asr, size
            step("asr", "done")


        def load_chk():
            # a small Whisper is enough to hear our own clean synthetic speech (loads next to the big one)
            if size not in ("tiny", "base", "small") and dev == "cuda":
                try:
                    S["chk_small"] = _whisper("small", device="cuda", compute_type="int8_float16")
                except Exception as e:
                    log.warning("Small checking model not available (%s): the main one is used", e)

        def load_mt():
            # 2) translator
            name = MT_REPO.get(mt, MT_REPO["600M"])
            if S.get("mt_name") != name and S["mt"] is not None:           # another size was chosen: unload the old one
                S["mt"] = None
                try: torch.cuda.empty_cache()
                except Exception: pass
            if S["mt"] is None:
                step("mt", "run", f"2/4 Loading the translator ({'high quality, 1.3B' if mt == '1.3B' else 'standard'}; first time it downloads {'about 5 GB' if mt == '1.3B' else 'about 2.5 GB'})…")
                try:
                    from transformers import AutoTokenizer, AutoModelForSeq2SeqLM
                    fast = CACHE / "mt_fp16" / name.split("/")[-1]              # half-precision copy: loads in seconds instead of minutes
                    tok = mdl = None
                    if dev == "cuda" and (fast / "config.json").exists() and (fast / "ok").exists():
                        try:
                            tok = AutoTokenizer.from_pretrained(str(fast))
                            mdl = AutoModelForSeq2SeqLM.from_pretrained(str(fast), torch_dtype=torch.float16, low_cpu_mem_usage=True).to(dev).eval()
                            log.info("Translator loaded from the fast copy")
                        except Exception as e:
                            log.warning("Fast copy of the translator not usable (%s): loading the normal one", e); tok = mdl = None
                    if mdl is None:
                        tok = _hf(AutoTokenizer, name)
                        dt_ = torch.float16 if dev == "cuda" else torch.float32
                        mdl = None
                        if dev == "cuda":                                        # weights go straight to the GPU: almost no system memory used
                            try:
                                mdl = _hf(AutoModelForSeq2SeqLM, name, torch_dtype=dt_, low_cpu_mem_usage=True, device_map={"": 0}).eval()
                            except Exception as e:
                                log.info("Loading straight to the GPU not available (%s)", type(e).__name__); mdl = None
                        if mdl is None:
                            mdl = _hf(AutoModelForSeq2SeqLM, name, torch_dtype=dt_, low_cpu_mem_usage=True).to(dev).eval()
                        if dev == "cuda":
                            def save_fast(tok=tok, mdl=mdl):
                                try:
                                    import shutil
                                    tmp = fast.with_name(fast.name + ".tmp"); shutil.rmtree(tmp, ignore_errors=True)
                                    mdl.save_pretrained(str(tmp), safe_serialization=True); tok.save_pretrained(str(tmp))
                                    (tmp / "ok").write_text("1"); shutil.rmtree(fast, ignore_errors=True); os.replace(tmp, fast)
                                    log.info("Fast copy of the translator saved: the next start will be much quicker")
                                except Exception as e:
                                    log.warning("Could not save the fast copy (%s)", e)
                            threading.Thread(target=save_fast, daemon=True).start()
                    S["mt"] = (tok, mdl); S["mt_name"] = name
                    step("mt", "done")
                except Exception as e:
                    log.warning("NLLB not available (%s): using Argos Translate", e)
                    step("mt", "skip", "2/4 Using the simpler translator (Argos)")
            else:
                step("mt", "done")


        def load_tts():
            # 3) voice engine
            if S["xtts"] is None:
                step("tts", "run", "3/4 Loading the voice engine (first time: downloads about 1.8 GB)…")
                from TTS.api import TTS
                t = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
                t.to(dev)
                S["xtts"] = t.synthesizer.tts_model
            step("tts", "done")


        done = set()

        def guarded(fn):
            def run():
                try:
                    fn(); done.add(fn.__name__)
                except Exception as e:
                    log.exception("loader failed"); errs.append(e)
            return run
        big_first_time = (mt == "1.3B" and not fast_ok)                 # 5 GB checkpoint: loaded ALONE, after the others (not all fighting for disk and RAM)
        first = (load_asr, load_chk, load_tts) if big_first_time else (load_asr, load_chk, load_mt, load_tts)
        ths = [threading.Thread(target=guarded(f), daemon=True) for f in first]
        for th in ths: th.start()
        for th in ths: th.join()
        if big_first_time:
            th = threading.Thread(target=guarded(load_mt), daemon=True); th.start(); th.join()
        if errs:                                                       # parallel loading failed somewhere: one by one, as before
            log.warning("Parallel loading failed (%s): loading the models one by one", errs[0]); errs.clear()
            for f in (load_asr, load_chk, load_mt, load_tts):
                if f.__name__ not in done:
                    f(); done.add(f.__name__)
        S["chk"] = S.pop("chk_small", None) if S["asr_dev"] == "cuda" else None
        S["chk"] = S["chk"] or S["asr"]

        # 4) warm-up
        step("warm", "run", "4/4 Warming up…")

        def warm_tts():
            try:
                speak("Hello.", "en", "builtin:f")
                if dev == "cuda":                                       # is half precision faster AND still clear? measure, do not guess
                    txt = "Hello, how are you doing today? I hope you are well."
                    t0 = time.perf_counter(); w32 = speak(txt, "en", "builtin:f"); t32 = time.perf_counter() - t0
                    XTTS_HALF["on"] = True
                    t0 = time.perf_counter(); w16 = speak(txt, "en", "builtin:f"); t16 = time.perf_counter() - t0
                    ok = XTTS_HALF["on"] and len(w16) > 0.6 * len(w32) and np.isfinite(w16).all()
                    if ok:
                        try: ok = wer(txt, asr_hear(w16, "en"), "en") <= 0.25
                        except Exception: ok = False
                    XTTS_HALF["on"] = bool(ok and t16 < 0.9 * t32)
                    log.info("XTTS speed test: full precision %.2f s, half precision %.2f s -> using %s", t32, t16, "half" if XTTS_HALF["on"] else "full")
            except Exception as e:
                XTTS_HALF["on"] = False; log.warning("Voice warm-up failed: %s", e)

        def warm_mt():
            try:
                if S["mt"] is not None: translate("Hello, how are you?", "en", "it")
            except Exception as e: log.warning("Translator warm-up failed: %s", e)
        ws = [threading.Thread(target=warm_tts, daemon=True), threading.Thread(target=warm_mt, daemon=True)]
        for th in ws: th.start()
        for th in ws: th.join()
        step("warm", "done")
        S.update(state="ready", msg="Ready")
        try:
            CACHE.mkdir(exist_ok=True); (CACHE / "models_ready").write_text("1")      # next start: no internet round trips
        except Exception:
            pass
        log.info("Worker ready (device=%s, whisper=%s on %s)", dev, size, S["asr_dev"])
        try:
            if dev == "cuda":
                fr, tot = torch.cuda.mem_get_info()
                log.info("GPU memory: %.1f GB free of %.1f GB (the main app, Demucs and the voice model need space too: "
                         "if this is under 1.5 GB, everything becomes very slow, choose a smaller recognition quality)", fr / 1e9, tot / 1e9)
        except Exception:
            pass
    except Exception as e:
        log.exception("Load failed")
        for k in STEPS:
            if S["steps"][k] == "run": S["steps"][k] = "fail"
        S.update(state="error", msg=f"{type(e).__name__}: {e}")


def latents(voice):
    """voice = 'builtin:f' | 'builtin:m' | path to a wav sample. Cached, so cloning costs nothing after the first phrase."""
    m = S["xtts"]
    key = voice
    if not voice.startswith("builtin:"):
        key = f"{voice}:{os.path.getmtime(voice)}"
    if key in LAT:
        return LAT[key]
    if voice.startswith("builtin:"):
        sp = m.speaker_manager.speakers
        name = BUILTIN.get(voice[8:], BUILTIN["f"])
        if name not in sp:
            name = next(iter(sp))
        r = (sp[name]["gpt_cond_latent"], sp[name]["speaker_embedding"])
    else:
        r = m.get_conditioning_latents(audio_path=[voice], gpt_cond_len=30, max_ref_length=60)
    LAT[key] = r
    return r


XTTS_HALF = {"on": False}      # half precision: faster on RTX cards; switched on only after a speed + clarity test at start-up


def speak(text, lang, voice, speed=1.0, lat=None, temp=0.7, rep=10.0):
    m = S["xtts"]
    gl, se = lat if lat is not None else latents(voice)

    def run():
        return m.inference(text, XTTS_CODE.get(lang, lang), gl, se, temperature=temp, top_p=0.85, top_k=50,
                           length_penalty=1.0, repetition_penalty=rep, speed=speed, enable_text_splitting=True)

    with torch.inference_mode():
        if XTTS_HALF["on"]:
            try:
                with torch.autocast("cuda", dtype=torch.float16):
                    out = run()
                wv = np.asarray(out["wav"], dtype=np.float32)
                if np.isfinite(wv).all():
                    return wv
                raise FloatingPointError("half precision gave invalid audio")
            except Exception as e:
                log.warning("XTTS half precision not usable (%s): full precision from now on", e)
                XTTS_HALF["on"] = False
        out = run()
    return np.asarray(out["wav"], dtype=np.float32)


def _sentences(text):
    parts = [s.strip() for s in re.split(r"(?<=[.!?。！？])\s+", text) if s.strip()]
    return parts or [text]


def tts_chunks(text):
    """Sentences for the voice engine: very short ones are merged so the intonation stays natural."""
    out = []
    for p in _sentences(text):
        if out and len(out[-1]) < 30:
            out[-1] += " " + p
        else:
            out.append(p)
    if len(out) > 1 and len(out[-1]) < 12:
        last = out.pop()
        out[-1] += " " + last
    return out


def _have(Tr, a, b):
    langs = Tr.get_installed_languages()
    fl = next((l for l in langs if l.code == a), None)
    tl = next((l for l in langs if l.code == b), None)
    return bool(fl and tl and fl.get_translation(tl))


def ensure_pair(a, b):
    """Argos fallback: installs the language packs needed for a->b (through English if needed)."""
    global _INDEX_UPDATED
    import argostranslate.package as P
    import argostranslate.translate as Tr
    if a == b or _have(Tr, a, b):
        return
    if not _INDEX_UPDATED:
        P.update_package_index()
        _INDEX_UPDATED = True
    avail = P.get_available_packages()

    def get(x, y):
        if _have(Tr, x, y):
            return
        pk = next((p for p in avail if p.from_code == x and p.to_code == y), None)
        if pk is None:
            raise RuntimeError(f"No translation pack for {x} -> {y}")
        log.info("Installing language pack %s -> %s", x, y)
        P.install_from_path(pk.download())

    if any(p.from_code == a and p.to_code == b for p in avail):
        get(a, b)
    else:
        get(a, "en")
        get("en", b)


def translate(text, a, b):
    if a == b:
        return text
    if S["mt"] is not None and a in NLLB and b in NLLB:
        try:
            tok, mdl = S["mt"]
            tok.src_lang = NLLB[a]
            enc = tok(_sentences(text), return_tensors="pt", padding=True, truncation=True, max_length=256).to(mdl.device)
            with torch.inference_mode():
                out = mdl.generate(**enc, forced_bos_token_id=tok.convert_tokens_to_ids(NLLB[b]), num_beams=4,
                                   max_new_tokens=int(enc["input_ids"].shape[1] * 2 + 24), no_repeat_ngram_size=4)
            return " ".join(x.strip() for x in tok.batch_decode(out, skip_special_tokens=True)).strip()
        except Exception as e:
            log.warning("NLLB translation failed (%s): trying Argos", e)
    import argostranslate.translate as Tr
    ensure_pair(a, b)
    return Tr.translate(text, a, b)


def _wav_b64(w):
    return base64.b64encode((np.clip(w, -1, 1) * 32767).astype("<i2").tobytes()).decode()


@app.get("/status")
def status():
    return {"ver": WORKER_VER, "state": S["state"], "msg": S["msg"], "dev": S["dev"], "asr_dev": S["asr_dev"], "size": S["asr_size"],
            "steps": S["steps"], "dl_mb": S["dl_mb"]}


@app.post("/load")
def load(d: dict = Body(default={})):
    if S["state"] == "loading":
        return {"ok": True}
    S["state"] = "loading"
    threading.Thread(target=_load, args=(d.get("size", "small"), d.get("mt", "600M")), daemon=True).start()
    return {"ok": True}


@app.post("/prepare")
def prepare(d: dict = Body(...)):
    try:
        a, b = d.get("src", "auto"), d["dst"]
        if S["mt"] is not None:
            return {"ok": True}
        if a != "auto":
            ensure_pair(a, b)
        elif b != "en":
            ensure_pair("en", b)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


def _line(o):
    return json.dumps(o, ensure_ascii=False) + "\n"


@app.post("/process")
def process(d: dict = Body(...)):
    """Streams NDJSON: one 'meta' line (text + translation), then one 'audio' line per sentence, then 'end'."""
    def gen():
        if S["state"] != "ready":
            yield _line({"ok": False, "err": "Worker not ready"}); return
        try:
            with LOCK:
                t0 = time.perf_counter()
                audio = np.frombuffer(base64.b64decode(d["audio"]), dtype="<i2").astype(np.float32) / 32768.0
                src = d.get("src", "auto")
                segs, info = S["asr"].transcribe(
                    audio, language=None if src == "auto" else src, beam_size=1, vad_filter=True,
                    condition_on_previous_text=False, temperature=0.0)
                segs = [s for s in segs if s.no_speech_prob < 0.7 and s.avg_logprob > -1.2]
                text = " ".join(s.text.strip() for s in segs).strip()
                t1 = time.perf_counter()
                if len(text) < 2:
                    yield _line({"kind": "empty"}); return
                lang, dst = info.language, d["dst"]
                if dst not in XTTS_LANGS:
                    yield _line({"ok": False, "err": f"The voice engine cannot speak '{dst}'"}); return
                out_text = translate(text, lang, dst)
                t2 = time.perf_counter()
                yield _line({"kind": "meta", "lang": lang, "text": text, "translated": out_text,
                             "ms": {"asr": int((t1 - t0) * 1000), "mt": int((t2 - t1) * 1000)}})

                voice = d["voice"]
                src_dur = (segs[-1].end - segs[0].start) if segs else len(audio) / 16000
                lat = None
                if d.get("expressive") and not voice.startswith("builtin:") and src_dur >= 2.0:
                    try:   # the voice also "listens" to how you just said it: energy, emotion, pace
                        import soundfile as sf
                        CACHE.mkdir(exist_ok=True)
                        tmp = CACHE / "phrase.wav"
                        sf.write(str(tmp), audio, 16000)
                        lat = S["xtts"].get_conditioning_latents(audio_path=[voice, str(tmp)], gpt_cond_len=30, max_ref_length=60)
                    except Exception as e:
                        log.warning("Expressive conditioning skipped: %s", e)
                base = float(d.get("speed", 1.0))
                speed = base
                if d.get("adaptive", True):   # keep up with the speaker: long translations are spoken a bit faster
                    speed = base * float(np.clip(S["ratio"] / 1.15, 1.0, 1.25))
                total = 0.0
                t3 = time.perf_counter()
                for i, chunk in enumerate(tts_chunks(out_text)):
                    w = speak(chunk, dst, voice, speed, lat)
                    total += len(w) / 24000
                    yield _line({"kind": "audio", "i": i, "audio": _wav_b64(w), "sr": 24000,
                                 "ms_tts": int((time.perf_counter() - t3) * 1000)})
                    t3 = time.perf_counter()
                if src_dur > 1.0 and total > 0:
                    S["ratio"] = 0.6 * S["ratio"] + 0.4 * float(np.clip(total * speed / base / src_dur, 0.7, 2.0))
            yield _line({"kind": "end"})
        except Exception as e:
            log.exception("process failed")
            yield _line({"ok": False, "err": f"{type(e).__name__}: {e}"})
    return StreamingResponse(gen(), media_type="application/x-ndjson")


@app.post("/tts")
def tts(d: dict = Body(...)):
    """Type-to-speak test: translates the typed text (from d['src']) and speaks it."""
    if S["state"] != "ready":
        return {"ok": False, "err": "Worker not ready"}
    try:
        with LOCK:
            dst, src = d["dst"], d.get("src", "en")
            txt = translate(d["text"], src, dst) if src != "auto" else d["text"]
            parts = []
            for chunk in tts_chunks(txt):
                parts += [speak(chunk, dst, d["voice"], float(d.get("speed", 1.0))), np.zeros(int(0.15 * 24000), "float32")]
        return {"ok": True, "translated": txt, "audio": _wav_b64(np.concatenate(parts)), "sr": 24000}
    except Exception as e:
        log.exception("tts failed")
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


# ------------------------------------------------------------------ song translation (used by song_translate.py)
def _syl(text, lang):
    try:
        from singing import count_syllables
        return count_syllables(text, lang)
    except Exception:
        return max(1, len(re.findall(r"[aeiouyàèéìòùáíóú]+", text.lower())))


from tr_text import GpuGate, has_repeat, split_fit, tts_text, units, wer   # noqa: E402

def _gate_on():
    try: return torch.cuda.is_available() and not (CACHE / "no_gpu_gate").exists()    # create tr_cache/no_gpu_gate to switch it off
    except Exception: return False


GATE = GpuGate(CACHE / "gpu.lock", _gate_on)        # the main app (Demucs, RVC) uses the same lock: one GPU job at a time


def asr_hear(w, lang):
    """What does the speech sound like? Whisper listens to the voice engine's output (24 kHz)."""
    from scipy.signal import resample_poly
    a16 = resample_poly(np.asarray(w, np.float32), 2, 3).astype(np.float32)
    segs, _ = (S.get("chk") or S["asr"]).transcribe(a16, language=lang if lang else None, beam_size=1, best_of=1, vad_filter=False,
                                  condition_on_previous_text=False, temperature=0.0, without_timestamps=True)
    return " ".join(s.text.strip() for s in segs).strip()


def speak_checked(text, lang, voice, speed, temp, tries, target):
    """Speaks the line, listens to it, and speaks it again (other seed / temperature) if words are missing or wrong.
    Returns (wav, wer, heard, attempts)."""
    clean = tts_text(text, lang)
    exp = max(0.6, len(clean) / (4.0 if lang in ("zh", "ja", "ko") else 14.0))      # plausible duration of the line
    temps = [temp, temp + 0.1, max(0.25, temp - 0.2), temp + 0.2]
    reps = [4.0, 3.0, 6.0, 5.0] if has_repeat(clean) else [10.0, 6.0, 8.0, 4.0]   # deliberate repeats ("no no no") need a low penalty
    nw = len(units(clean, lang))
    if nw <= 3: target = max(target, 0.4)               # one word of three is 0.33: Whisper is not reliable on 2-3 words, do not redo them
    elif nw <= 6: target = max(target, 0.2)
    best = None
    for k in range(max(1, tries)):
        torch.manual_seed(1234 + 97 * k)
        w = _trim(speak(clean, lang, voice, speed, temp=temps[k % 4], rep=reps[k % 4]))
        dur = len(w) / 24000
        heard, score = "", 9.0
        if 0.3 * exp <= dur <= 3.5 * exp and S["asr"] is not None and tries > 1:
            try:
                heard = asr_hear(w, lang); score = wer(clean, heard, lang)
            except Exception as e:
                log.warning("speech check failed (%s)", e); score = 0.5
        elif tries <= 1:
            score = 0.0
        if best is None or score < best[1]:
            best = (w, score, heard, k + 1)
        if score <= target:
            break
    return best


def _trim(w, sr=24000, keep=0.03):
    a = np.abs(w)
    if not len(w) or a.max() < 1e-4:
        return w
    idx = np.where(a > 0.02 * a.max())[0]
    k = int(keep * sr)
    return w[max(0, idx[0] - k): idx[-1] + k + 1]


def _nll(tok, mdl, enc, cands, b):
    """Average log-probability of each candidate translation (comparable between candidates)."""
    tok.tgt_lang = NLLB[b]
    lab = tok(text_target=cands, return_tensors="pt", padding=True).input_ids.to(mdl.device)
    labels = lab.clone(); labels[labels == tok.pad_token_id] = -100
    rep = {k: v.repeat(len(cands), 1) for k, v in enc.items()}
    with torch.inference_mode():
        lg = mdl(**rep, labels=labels).logits.float().log_softmax(-1)
    lp = lg.gather(2, lab.unsqueeze(-1)).squeeze(-1)
    m = (labels != -100).float()
    return ((lp * m).sum(1) / m.sum(1).clamp(min=1)).tolist()


def translate_nbest(text, a, b, n=4, target_syl=None):
    """Several candidate translations of ONE line: [(text, avg_logprob)] best first.
    One beam search; a second one (that prefers SHORT sentences) only if no candidate fits the number of notes."""
    if S["mt"] is None or a not in NLLB or b not in NLLB:
        return [(translate(text, a, b), -1.0)]
    tok, mdl = S["mt"]
    tok.src_lang = NLLB[a]
    enc = tok(text, return_tensors="pt", truncation=True, max_length=256).to(mdl.device)
    enc = {k: v for k, v in enc.items()}
    found = []

    def gen(lp):
        try:
            with torch.inference_mode():
                out = mdl.generate(**enc, forced_bos_token_id=tok.convert_tokens_to_ids(NLLB[b]), num_beams=n,
                                   num_return_sequences=n, length_penalty=lp, no_repeat_ngram_size=0 if has_repeat(text) else 3,
                                   max_new_tokens=int(enc["input_ids"].shape[1] * 2 + 16))
            found.extend(tok.batch_decode(out, skip_special_tokens=True))
        except Exception as e:
            log.warning("n-best generation failed (%s)", e)

    gen(1.0)
    fits = lambda: target_syl is None or any(_syl(x, b) <= 1.12 * target_syl for x in found if x.strip())
    if not fits():
        gen(-0.7)
    cands = list(dict.fromkeys(x.strip() for x in found if x.strip()))
    if not cands:
        return [(translate(text, a, b), -1.0)]
    try:
        sc = _nll(tok, mdl, enc, cands, b)
    except Exception as e:
        log.warning("candidate scoring failed (%s)", e); sc = [-1.0] * len(cands)
    return sorted(zip(cands, sc), key=lambda kv: -kv[1])


@app.post("/song/lyrics")
def song_lyrics(d: dict = Body(...)):
    """Hears the lyrics of an ISOLATED vocal (16 kHz): words with their times. 'prompt' = the lines already heard (context)."""
    if S["state"] != "ready":
        return {"ok": False, "err": "Worker not ready"}
    try:
        with LOCK, GATE.hold("lyrics"):
            audio = np.frombuffer(base64.b64decode(d["audio"]), dtype="<i2").astype(np.float32) / 32768.0
            src = d.get("src", "auto")
            rel = bool(d.get("relaxed"))
            t0 = time.perf_counter()
            # ONE decoding pass: with several temperatures Whisper decodes the same window again and again when it sings
            # (low confidence), which is what made Large take a minute. The relaxed pass (gaps only) may try a second temperature.
            segs, info = S["asr"].transcribe(
                audio, language=None if src == "auto" else src, beam_size=3 if rel else (1 if d.get("fast") else 2), best_of=1, word_timestamps=True, vad_filter=False,
                condition_on_previous_text=False, temperature=(0.0, 0.3) if rel else 0.0, initial_prompt=(d.get("prompt") or None),
                no_speech_threshold=None if rel else 0.8, log_prob_threshold=None, compression_ratio_threshold=2.8)
            words = []
            for s in segs:                              # singing gets low scores: only drop clear hallucinations
                if s.no_speech_prob > (0.99 if rel else 0.95) and s.avg_logprob < -1.5:
                    continue
                if s.avg_logprob < (-3.5 if rel else -2.6) or s.compression_ratio > 3.0:
                    continue
                for w in (s.words or []):
                    t = w.word.strip()
                    if t and w.end > w.start:
                        words.append({"w": t, "s": round(float(w.start), 3), "e": round(float(w.end), 3), "p": round(float(w.probability), 2)})
        log.info("song/lyrics: %.0f s of audio -> %d words in %.1f s (%s on %s)", len(audio) / 16000, len(words), time.perf_counter() - t0, S["asr_size"], S["asr_dev"])
        return {"ok": True, "lang": info.language, "prob": round(float(info.language_probability), 2), "words": words}
    except Exception as e:
        log.exception("song_lyrics failed")
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


@app.post("/song/adapt")
def song_adapt(d: dict = Body(...)):
    """Translates one sung line so that it FITS the melody: among several candidates it picks the one whose number of
    syllables matches the original line (or the number of notes, if given) and that is still a good translation."""
    if S["state"] != "ready":
        return {"ok": False, "err": "Worker not ready"}
    try:
        text, a, b = d["text"], d["src"], d["dst"]
        dur = float(d.get("dur", 3.0))
        n_src = _syl(text, a)
        target = max(1, int(d.get("n_syl") or n_src))
        with LOCK, GATE.hold("translate"):
            t0 = time.perf_counter()
            cands = translate_nbest(text, a, b, int(d.get("n", 4)), target) if a != b else [(text, 0.0)]
            log.info("song/adapt: translated in %.2f s (%d candidates)", time.perf_counter() - t0, len(cands))
        rate_max = float(d.get("rate_max", 6.5))
        rows = []
        for t, lp in cands:
            syl = _syl(t, b)
            ratio = syl / target
            pen = 0.0
            if ratio > 1.15: pen += (ratio - 1.15) * 2.5               # too many syllables: hard to sing on these notes
            if ratio < 0.6: pen += (0.6 - ratio) * 1.0                 # too few: the vowels would be dragged a lot
            if syl > dur * rate_max: pen += 1.5 + (syl - dur * rate_max) * 0.3
            if a not in ("zh", "ja", "ko") and b not in ("zh", "ja", "ko") and len(t) < 0.45 * len(text): pen += (0.45 - len(t) / max(1, len(text))) * 2.0   # content was dropped
            rows.append({"t": t, "syl": syl, "lp": round(lp, 3), "score": round(lp - pen, 3)})
        best_lp = max(r["lp"] for r in rows)
        pool = [r for r in rows if r["lp"] >= best_lp - 0.25] or rows   # never trade the MEANING for the syllable count
        pool.sort(key=lambda r: -r["score"])
        rows = pool + [r for r in sorted(rows, key=lambda r: -r["score"]) if r not in pool]
        return {"ok": True, "text": rows[0]["t"], "syl": rows[0]["syl"], "target": target, "src_syl": n_src, "cands": rows[:5]}
    except Exception as e:
        log.exception("song_adapt failed")
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


@app.post("/song/adapt_group")
def song_adapt_group(d: dict = Body(...)):
    """Translates a whole SENTENCE that is sung over several lines (much better meaning than line by line) and then cuts the
    translation back into one piece per line, each with about the syllables of its line."""
    if S["state"] != "ready":
        return {"ok": False, "err": "Worker not ready"}
    try:
        lines, a, b = d["lines"], d["src"], d["dst"]
        full = " ".join(x["text"] for x in lines)
        targets = [max(1, int(x.get("n_syl") or _syl(x["text"], a))) for x in lines]
        durs = [float(x.get("dur", 3.0)) for x in lines]
        with LOCK, GATE.hold("translate"):
            t0 = time.perf_counter()
            cands = translate_nbest(full, a, b, int(d.get("n", 5)), sum(targets)) if a != b else [(full, 0.0)]
            log.info("song/adapt_group: %d lines translated together in %.2f s (%d candidates)", len(lines), time.perf_counter() - t0, len(cands))
        char = b in ("zh", "ja")
        best_lp = max(lp for _, lp in cands)
        pool = [c for c in cands if c[1] >= best_lp - 0.25] or cands            # the MEANING first
        scored = []
        for text, lp in pool:
            words = list(text.replace(" ", "")) if char else text.split()
            sp = split_fit(words, targets, durs, lambda x: _syl(x, b))
            if sp is not None:
                scored.append((lp - 0.25 * sp[1], text, sp[0], lp))
        if not scored:
            return {"ok": False, "err": "could not split the translation"}
        best = max(scored, key=lambda r: r[0])
        join = "" if char else " "
        return {"ok": True, "lines": [join.join(p) for p in best[2]], "full": best[1], "lp": round(best[3], 3)}
    except Exception as e:
        log.exception("song_adapt_group failed")
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


@app.post("/song/prepare")
def song_prepare(d: dict = Body(...)):
    """Prepares the voice (cloning latents) before the first line, so the first line is not slower than the others."""
    try:
        with LOCK:
            latents(d["voice"])
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


@app.post("/song/speak")
def song_speak(d: dict = Body(...)):
    """Speaks one line (voice engine, 24 kHz). The server then gives it the melody and the rhythm."""
    if S["state"] != "ready":
        return {"ok": False, "err": "Worker not ready"}
    try:
        dst = d["dst"]
        if dst not in XTTS_LANGS:
            return {"ok": False, "err": f"The voice engine cannot speak '{dst}'"}
        with LOCK, GATE.hold("voice"):
            t0 = time.perf_counter()
            w, sc, heard, n = speak_checked(d["text"], dst, d["voice"], float(d.get("speed", 1.0)), float(d.get("temp", 0.5)),
                                            int(d.get("tries", 3)), float(d.get("target_wer", 0.15)))
            log.info("song/speak: %.1f s of speech in %.1f s, %d attempt(s), wer %.2f | said: %s | heard: %s", len(w) / 24000,
                     time.perf_counter() - t0, n, sc, d["text"][:60], heard[:60])
        return {"ok": True, "audio": _wav_b64(w), "sr": 24000, "dur": round(len(w) / 24000, 3), "wer": round(sc, 3), "heard": heard, "tries": n}
    except Exception as e:
        log.exception("song_speak failed")
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


@app.post("/song/check")
def song_check(d: dict = Body(...)):
    """How understandable is a sung line? Whisper listens to it (16 kHz) and we compare with the words it should say."""
    if S["state"] != "ready" or S["asr"] is None:
        return {"ok": False, "err": "Worker not ready"}
    try:
        a16 = np.frombuffer(base64.b64decode(d["audio"]), dtype="<i2").astype(np.float32) / 32768.0
        lang = d.get("lang")
        with LOCK, GATE.hold("check"):
            segs, _ = S["asr"].transcribe(a16, language=lang, beam_size=1, best_of=1, vad_filter=False, condition_on_previous_text=False,
                                          temperature=0.0, without_timestamps=True)
            heard = " ".join(s.text.strip() for s in segs).strip()
        return {"ok": True, "wer": round(wer(tts_text(d["text"], lang or "en"), heard, lang or "en"), 3), "heard": heard}
    except Exception as e:
        log.exception("song_check failed")
        return {"ok": False, "err": f"{type(e).__name__}: {e}"}


@app.post("/shutdown")
def shutdown():
    threading.Timer(0.3, lambda: os._exit(0)).start()
    return {"ok": True}


if __name__ == "__main__":
    try:
        if os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00008000)   # above normal
    except Exception:
        pass
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 7861
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
