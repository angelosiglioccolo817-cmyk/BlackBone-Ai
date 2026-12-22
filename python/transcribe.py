#!/usr/bin/env python3
"""Whisper transcription without requiring ffmpeg binary."""
from __future__ import annotations
import argparse, json, sys, traceback, tempfile, os, time, hashlib, urllib.request
from pathlib import Path

# Riduci la frammentazione della GPU (evita OOM del vocoder/whisper su 8GB).
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")

def log(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()

# Windows: stdout predefinito cp1252 crasha su caratteri accentati/non-ASCII.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

def load_audio_any(path: Path, target_sr: int = 16000):
    """Load audio to mono float32 without ffmpeg if possible."""
    import numpy as np
    path = Path(path)
    # 1) soundfile (wav/flac/ogg)
    try:
        import soundfile as sf
        data, sr = sf.read(str(path), always_2d=False)
        data = np.asarray(data, dtype=np.float32)
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != target_sr:
            # simple resample
            duration = len(data) / sr
            new_len = int(duration * target_sr)
            x_old = np.linspace(0, 1, num=len(data), endpoint=False)
            x_new = np.linspace(0, 1, num=new_len, endpoint=False)
            try:
                from scipy.signal import resample_poly
                from math import gcd
                g = gcd(int(sr), int(target_sr))
                data = resample_poly(data, int(target_sr) // g, int(sr) // g).astype(np.float32)
            except Exception:
                data = np.interp(x_new, x_old, data).astype(np.float32)
            sr = target_sr
        return data, sr
    except Exception as e:
        log({"status": "warning", "message": f"soundfile: {e}"})

    # 2) whisper's loader (needs ffmpeg for mp3)
    try:
        import whisper
        audio = whisper.load_audio(str(path))
        return audio.astype("float32"), target_sr
    except Exception as e:
        raise RuntimeError(
            f"Impossibile leggere audio ({path.name}). "
            f"Converti in WAV oppure installa ffmpeg. Dettaglio: {e}"
        )

def split_chunks(audio, sr, maxlen=26.0, minlen=12.0):
    """Taglia l'audio in pezzi <= maxlen secondi, sempre nel punto piu' silenzioso."""
    import numpy as np
    n = len(audio)
    if n <= maxlen * sr:
        return [(0, n)]
    fr = int(0.05 * sr)
    nf = n // fr
    rms = np.sqrt(np.mean(audio[: nf * fr].reshape(nf, fr) ** 2, axis=1))
    rms = np.convolve(rms, np.ones(3) / 3.0, mode="same")
    cuts, pos = [0], 0
    while n - pos > maxlen * sr:
        lo = (pos + int(minlen * sr)) // fr
        hi = min(nf - 1, (pos + int(maxlen * sr)) // fr)
        k = lo + int(np.argmin(rms[lo:hi + 1]))
        cut = k * fr
        cuts.append(cut)
        pos = cut
    cuts.append(n)
    return [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1)]


ORDER = ["large-v3", "large", "medium", "small", "base"]
NEED_CPU = {"base": 1.0, "small": 2.5, "medium": 5.5, "large": 11.0, "large-v3": 11.0}
NEED_GPU = {"base": 0.8, "small": 1.5, "medium": 3.5, "large": 9.0, "large-v3": 11.0}

def model_dir() -> Path:
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "whisper"

def free_gb(device):
    """Memoria libera (GB) su GPU o RAM; None se non si riesce a leggerla."""
    try:
        if device == "cuda":
            import torch
            return torch.cuda.mem_get_info()[0] / 1e9
    except Exception:
        pass
    try:
        if sys.platform.startswith("win"):
            import ctypes
            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullExtendedVirtual", ctypes.c_ulonglong)]
            st = MS(); st.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.ullAvailPhys / 1e9
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable"):
                    return int(line.split()[1]) / 1e6
    except Exception:
        return None
    return None

def ensure_model(name, progress=0.2):
    """Scarica il modello: un solo downloader alla volta (lock), ripresa automatica se la connessione cade."""
    import whisper
    models = getattr(whisper, "_MODELS", {})
    if name not in models:
        return name  # nome sconosciuto o percorso: ci pensa whisper
    url = models[name]
    fn = model_dir() / Path(url).name
    sha = url.split("/")[-2]
    ok = lambda: fn.exists() and fn.stat().st_size > 10_000_000
    if ok():
        return str(fn)
    fn.parent.mkdir(parents=True, exist_ok=True)
    tmp, lock = fn.with_suffix(".part"), fn.with_suffix(".lock")
    # --- lock: se un altro processo sta gia' scaricando, aspetta lui invece di scrivere sullo stesso file ---
    last_log = 0.0
    while True:
        if ok():
            return str(fn)
        try:
            os.close(os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                age = time.time() - lock.stat().st_mtime
            except FileNotFoundError:
                continue
            if age > 30:  # il downloader e' morto: il lock non viene piu' aggiornato
                try:
                    lock.unlink()
                except OSError:
                    pass
                continue
            if time.time() - last_log > 1.0:
                last_log = time.time()
                sz = tmp.stat().st_size if tmp.exists() else 0
                log({"status": "downloading", "message": f"Whisper {name} e' gia' in scarico: {sz // 1_000_000} MB…", "progress": progress})
            time.sleep(1.0)
    try:
        attempt, total = 0, 0
        while True:
            have = tmp.stat().st_size if tmp.exists() else 0
            hdr = {"User-Agent": "Blackbone/1.0"}
            if have:
                hdr["Range"] = f"bytes={have}-"
            try:
                r = urllib.request.urlopen(urllib.request.Request(url, headers=hdr), timeout=30)
                with r:
                    status = getattr(r, "status", 200)
                    if status != 206:
                        have = 0  # il server ignora la ripresa: si riparte da zero
                    clen = int(r.headers.get("Content-Length") or 0)
                    total = clen + have if clen else total
                    done, last = have, 0.0
                    with open(tmp, "ab" if status == 206 else "wb") as f:
                        while True:
                            b = r.read(1 << 20)
                            if not b:
                                break
                            f.write(b); done += len(b)
                            if time.time() - last > 0.7:
                                last = time.time()
                                try:
                                    os.utime(str(lock))  # battito: "sto ancora scaricando"
                                except OSError:
                                    pass
                                frac = (done / total) if total else 0.0
                                log({"status": "downloading", "message": f"Scarico Whisper {name}: {done // 1_000_000}/{total // 1_000_000 if total else '?'} MB",
                                     "progress": progress + 0.05 * frac})
                if total and tmp.stat().st_size >= total:
                    break
                raise ConnectionError("download incompleto")
            except Exception as e:  # noqa: BLE001
                attempt += 1
                if attempt > 12:
                    raise RuntimeError(f"download di '{name}' impossibile ({e}). Scaricalo a mano da {url} e mettilo in {fn.parent}")
                log({"status": "downloading", "message": f"Connessione interrotta ({str(e)[:60]}): riprendo da {(tmp.stat().st_size if tmp.exists() else 0) // 1_000_000} MB (tentativo {attempt}/12)…",
                     "progress": progress})
                time.sleep(min(10, 1.5 * attempt))
        h = hashlib.sha256()
        with open(tmp, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 22), b""):
                h.update(chunk)
        if h.hexdigest() != sha:
            tmp.unlink()
            raise RuntimeError(f"il file scaricato di '{name}' e' corrotto: riprova")
        tmp.replace(fn)
        return str(fn)
    finally:
        try:
            lock.unlink()
        except OSError:
            pass

def load_with_fallback(want, device):
    """Prova il modello scelto; se non parte (rete, memoria, file rotto) scende al successivo e lo dice."""
    import whisper
    if want in ORDER:
        chain = [want] + ORDER[ORDER.index(want) + 1:]
    else:
        # want non in ORDER (es. "large-v3"): prova lui, poi tutti i modelli dal piu' grande al piu' piccolo
        chain = [want] + ORDER[:]
    last_err = "nessun modello disponibile"
    for i, m in enumerate(chain):
        need = (NEED_GPU if device == "cuda" else NEED_CPU).get(m)
        free = free_gb(device)
        if need and free is not None and free < need * 0.85 and i < len(chain) - 1:
            log({"status": "warning", "message": f"Memoria insufficiente per Whisper {m} ({free:.1f} GB liberi, servono ~{need:.0f}): provo il modello piu' piccolo."})
            last_err = f"memoria insufficiente per {m}"
            continue
        try:
            log({"status": "loading_model", "message": f"Modello Whisper {m} ({device})…", "progress": 0.2})
            path = ensure_model(m)
            model = whisper.load_model(path, device=device)
            if m != want:
                log({"status": "warning", "message": f"Uso Whisper {m} perche' {want} non e' partito ({last_err})."})
            return model, m
        except Exception as e:  # noqa: BLE001
            last_err = str(e)[:200]
            try:
                import torch, gc
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            log({"status": "warning", "message": f"Whisper {m} non parte: {last_err}"})
    raise RuntimeError(last_err)


HALLU = ("sottotitoli", "amara.org", "grazie a tutti", "iscriviti", "subtitles", "thanks for watching", "www.", "traduzione",
         "thank you for watching", "please subscribe", "like button", "hit that", "subscribe to", "channel", "comment below")

# Stricter defaults for better accuracy
DEFAULT_MODEL = "small"
DEFAULT_TEMPERATURE = (0.0, 0.2)
DEFAULT_BEAM_SIZE = 3
DEFAULT_BEST_OF = 3
DEFAULT_NO_SPEECH_THRESHOLD = 0.98
DEFAULT_LOGPROB_THRESHOLD = -1.8
DEFAULT_COMPRESSION_RATIO = 2.2

def clean_words(words):
    """Toglie le classiche allucinazioni di Whisper (silenzio -> frasi inventate, ripetizioni a ciclo).
    Unisce SOLO token di singola lettera (es. "c" "a" "s" "a" -> "casa") e collassa le
    ripetizioni consecutive, senza fondere pezzi di parole diverse in blob senza senso."""
    # 1) scarta allucinazioni ovvie / caratteri singoli poco probabili / blob di char ripetuti
    kept = []
    for w in words:
        low = w["word"].lower()
        if any(h in low for h in HALLU) and w.get("p", 1.0) < 0.6:
            continue
        if len(w["word"]) == 1 and w.get("p", 1.0) < 0.8:
            continue
        if len(w["word"]) > 20 and len(set(low)) <= 3:
            continue
        if w["end"] - w["start"] > 6.0:
            w = dict(w, end=w["start"] + 1.0)
        if w["end"] <= w["start"] + 0.02:
            w = dict(w, end=w["start"] + 0.12)
        kept.append(w)
    if not kept:
        return kept

    # 2) unisce SOLO lettere singole consecutive che formano una parola (max 6 lettere)
    merged = []
    i = 0
    while i < len(kept):
        w = kept[i]
        if len(w["word"]) == 1 and w["word"].isalpha():
            j = i + 1
            combined = w["word"]
            start = w["start"]
            while (j < len(kept) and len(kept[j]["word"]) == 1 and kept[j]["word"].isalpha()
                   and kept[j]["start"] - start < 1.2 and len(combined) < 6):
                combined += kept[j]["word"]
                j += 1
            if j > i + 1 and any(ch in "aeiou" for ch in combined.lower()):
                merged.append({"start": start, "end": kept[j - 1]["end"], "word": combined, "p": w.get("p", 1.0)})
                i = j
                continue
        merged.append(w)
        i += 1

    # 3) collassa parole identiche consecutive (loop "la la la la" / "a mo a diun al" ripetuto)
    out = []
    for w in merged:
        wl = w["word"].lower()
        if len(out) >= 2 and out[-1]["word"].lower() == wl and out[-2]["word"].lower() == wl:
            continue  # terza copia di fila -> taglia il loop
        out.append(w)
    return out


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("input", nargs="?", default="")
    p.add_argument("--prefetch", action="store_true")
    p.add_argument("--model", default="small")
    p.add_argument("--language", default="it")
    p.add_argument("--device", default="auto")
    p.add_argument("--out", default="")
    p.add_argument("--prompt-file", default="")
    p.add_argument("--prompt-file-2", default="")
    p.add_argument("--prompt-switch-chunk", type=int, default=3)
    args = p.parse_args()

    if args.prefetch:
        try:
            ensure_model(args.model)
            log({"status": "done", "message": f"Whisper {args.model} pronto.", "model": args.model, "text": "", "words": [], "segments": []})
            return 0
        except Exception as e:  # noqa: BLE001
            log({"status": "error", "message": str(e)[:400]})
            return 1

    path = Path(args.input).resolve()
    if not path.is_file():
        log({"status": "error", "message": f"File non trovato: {path}"})
        return 1

    log({"status": "starting", "message": "Caricamento Whisper…", "progress": 0.05})
    try:
        import numpy as np
        import torch
        import whisper
    except ImportError as e:
        log({"status": "error", "message": f"Dipendenze mancanti: {e}. Rilancia start.bat"})
        return 2

    device = "cuda" if args.device in ("auto", "cuda") and torch.cuda.is_available() else "cpu"

    try:
        log({"status": "loading_audio", "message": "Lettura audio…", "progress": 0.1})
        audio, sr = load_audio_any(path, 16000)
        if audio is None or len(audio) < 1600:
            log({"status": "error", "message": "Audio troppo corto o vuoto."})
            return 1
        # peak normalize
        peak = float(max(1e-6, abs(audio).max()))
        audio = (audio / peak).astype("float32")

        model, used_model = load_with_fallback(args.model, device)

        log({"status": "transcribing", "message": "Trascrizione testo…", "progress": 0.45})
        lang = None if args.language in ("", "auto", "detect") else args.language

        prompt = None
        prompt2 = None
        if args.prompt_file and Path(args.prompt_file).is_file():
            try:
                prompt = Path(args.prompt_file).read_text(encoding="utf-8").strip()[:3000] or None
            except Exception:
                prompt = None
        if args.prompt_file_2 and Path(args.prompt_file_2).is_file():
            try:
                prompt2 = Path(args.prompt_file_2).read_text(encoding="utf-8").strip()[:3000] or None
            except Exception:
                prompt2 = None
        chunks = split_chunks(audio, 16000)
        result = {"segments": [], "text": "", "language": None}
        texts = []
        for ci, (ca, cb) in enumerate(chunks):
            log({"status": "transcribing", "message": f"Trascrizione parte {ci + 1}/{len(chunks)}…",
                 "progress": 0.45 + 0.5 * ci / max(1, len(chunks))})
            piece = audio[ca:cb]
            # Usa prompt2 per chunk successivi al prompt-switch-chunk
            current_prompt = prompt2 if ci >= args.prompt_switch_chunk and prompt2 else prompt
            try:
                r = model.transcribe(
                    piece,
                    language=lang,
                    task="transcribe",
                    verbose=False,
                    word_timestamps=True,
                    fp16=(device == "cuda"),
                    condition_on_previous_text=False,
                    temperature=DEFAULT_TEMPERATURE,
                    beam_size=DEFAULT_BEAM_SIZE,
                    best_of=DEFAULT_BEST_OF,
                    initial_prompt=current_prompt,
                    no_speech_threshold=DEFAULT_NO_SPEECH_THRESHOLD,
                    logprob_threshold=DEFAULT_LOGPROB_THRESHOLD,
                    compression_ratio_threshold=DEFAULT_COMPRESSION_RATIO,
                )
            except RuntimeError as e:
                # OOM GPU: svuota la cache e riprova (prima fp16, poi CPU se serve)
                if "out of memory" in str(e).lower():
                    try:
                        import torch
                        torch.cuda.empty_cache()
                    except Exception:
                        pass
                    log({"status": "warning", "message": "GPU piena: riprovo il blocco con meno memoria…"})
                    try:
                        r = model.transcribe(piece, language=lang, task="transcribe", verbose=False,
                                             word_timestamps=True, fp16=False, condition_on_previous_text=False,
                                             temperature=DEFAULT_TEMPERATURE, beam_size=DEFAULT_BEAM_SIZE,
                                             best_of=DEFAULT_BEST_OF, initial_prompt=current_prompt)
                    except RuntimeError:
                        # ultima risorsa: CPU
                        log({"status": "warning", "message": "GPU non basta: uso la CPU per questo blocco."})
                        model = model.cpu()
                        device = "cpu"
                        r = model.transcribe(piece, language=lang, task="transcribe", verbose=False,
                                             word_timestamps=True, fp16=False, condition_on_previous_text=False,
                                             temperature=DEFAULT_TEMPERATURE, beam_size=DEFAULT_BEAM_SIZE,
                                             best_of=DEFAULT_BEST_OF, initial_prompt=current_prompt)
                else:
                    raise
            try:
                import torch
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()
            except Exception:
                pass
            off = ca / 16000.0
            for seg in r.get("segments") or []:
                seg["start"] = float(seg["start"]) + off
                seg["end"] = float(seg["end"]) + off
                for w in seg.get("words") or []:
                    w["start"] = float(w["start"]) + off
                    w["end"] = float(w["end"]) + off
                result["segments"].append(seg)
            if r.get("text"):
                texts.append(r["text"].strip())
            result["language"] = result["language"] or r.get("language")
        result["text"] = " ".join(texts)

        segments, words = [], []
        HALLU_SEG = ("thank you for watching", "thanks for watching", "please subscribe", "like button",
                     "hit that", "subscribe to", "subtitles by", "amara.org", "grazie a tutti", "iscriviti")
        def is_hallu_seg(t):
            tl = t.lower()
            return any(h in tl for h in HALLU_SEG)
        for seg in result.get("segments") or []:
            text = (seg.get("text") or "").strip()
            if is_hallu_seg(text):
                continue
            if text:
                segments.append({"start": float(seg["start"]), "end": float(seg["end"]), "text": text})
            for w in seg.get("words") or []:
                wt = (w.get("word") or "").strip()
                if wt:
                    words.append({"start": float(w["start"]), "end": float(w["end"]), "word": wt,
                                  "p": round(float(w.get("probability", 1.0)), 3)})

        words = clean_words(words)
        full = (result.get("text") or "").strip()
        if not words and segments:
            for seg in segments:
                parts = seg["text"].split()
                if not parts:
                    continue
                dur = max(0.01, seg["end"] - seg["start"])
                step = dur / len(parts)
                for i, part in enumerate(parts):
                    words.append({"start": seg["start"] + i * step, "end": seg["start"] + (i + 1) * step, "word": part})
        if not words and full:
            parts = full.split()
            for i, part in enumerate(parts):
                words.append({"start": i * 0.4, "end": i * 0.4 + 0.35, "word": part})

        payload = {"model": used_model, "language": result.get("language"), "text": full, "segments": segments, "words": words}
        if args.out:
            Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        log({"status": "done", "message": f"Testo: {len(words)} parole", "progress": 1.0, **payload})
        return 0
    except Exception as e:
        log({"status": "error", "message": str(e), "traceback": traceback.format_exc()})
        return 3

if __name__ == "__main__":
    sys.exit(main())
