#!/usr/bin/env python3
"""Blackbone - canto neurale (DiffSinger originale + modello OpenCPop).

Flusso:
  1. ds_setup.ensure_all()  -> codice originale + 3 modelli (scarica solo se mancano)
  2. spartito -> frasi (fonemi / note / durate)
  3. ds_runner.py (processo separato)  -> WAV
  4. (opzionale) timbro della voce scelta (pyworld)

Il modello OpenCPop e' CINESE: i testi vengono avvicinati ai suoi fonemi.
In caso di errore restituisce il motivo VERO (stadio + riga di errore).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import struct
import subprocess
import sys
import tempfile
import unicodedata
import wave
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG_PATH = HERE.parent / "blackbone-neural.log"
PLAIN = False  # modo --selftest: stampa testo leggibile invece di JSON
sys.path.insert(0, str(HERE))


# ------------------------------------------------------------------ log
def log_file(msg: str) -> None:
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.now().isoformat(timespec='seconds')}] {msg}\n")
    except Exception:
        pass


def log(obj: dict) -> None:
    if PLAIN:
        line = obj.get("message") or json.dumps(obj, ensure_ascii=False)
        print(f"[{obj.get('status', '')}] {line}", flush=True)
    else:
        sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    log_file(json.dumps(obj, ensure_ascii=False))


# ------------------------------------------------------------------ testo -> fonemi OpenCPop
_INITIALS_DIGRAPH = {"zh": "zh", "ch": "ch", "sh": "sh", "th": "s", "ph": "f", "gh": "g", "kh": "k",
                     "gl": "g", "gn": "n", "sc": "s", "qu": "k"}
_INITIAL_SINGLE = {
    "b": "b", "p": "p", "m": "m", "f": "f", "d": "d", "t": "t", "n": "n", "l": "l", "g": "g", "k": "k",
    "h": "h", "j": "j", "q": "q", "x": "x", "z": "z", "s": "s", "r": "l", "v": "f", "w": "w", "y": "y",
}
_FINAL_MAP = [  # (grafia, [finali candidate in ordine])
    ("iao", ["iao"]), ("uai", ["uai"]), ("iou", ["iu"]), ("uei", ["ui"]),
    ("ai", ["ai"]), ("ei", ["ei"]), ("ao", ["ao"]), ("au", ["ao"]), ("ou", ["ou"]), ("ow", ["ou"]),
    ("ay", ["ei", "ai"]), ("ey", ["ei"]), ("ee", ["i"]), ("ea", ["i"]), ("oo", ["u"]), ("ie", ["ie"]),
    ("ia", ["ia"]), ("io", ["iao", "uo"]), ("ua", ["ua"]), ("uo", ["uo"]), ("ui", ["ui"]), ("iu", ["iu"]),
    ("oi", ["ei"]), ("oa", ["uo"]),
    ("a", ["a"]), ("e", ["e", "ei"]), ("i", ["i", "in"]), ("o", ["uo", "o", "ou"]), ("u", ["u", "ou"]),
]
_BARE = {"AP", "SP"}


def strip_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def load_py2ph(repo: Path) -> dict:
    d = {"AP": "AP", "SP": "SP"}
    f = repo / "inference" / "svs" / "opencpop" / "cpop_pinyin2ph.txt"
    with open(f, encoding="utf-8") as fh:
        for line in fh:
            el = [x.strip() for x in line.split("|") if x.strip()]
            if len(el) >= 2:
                d[el[0]] = el[1]
    return d


# --- Italiano -> sillaba cinese piu' vicina (il modello OpenCPop e' cinese) ---
_VOWELS = "aeiou"
_ONS_SIMPLE = {"b": "b", "p": "p", "m": "m", "f": "f", "d": "d", "t": "t", "n": "n", "l": "l", "r": "l", "g": "g",
               "k": "k", "c": "k", "q": "k", "s": "s", "z": "ts", "v": "v", "w": "w", "j": "dj", "x": "s", "y": "y"}


def _parse_syllable(w: str):
    """Sillaba italiana -> (classe attacco, glide, vocale, dittongo, coda nasale)."""
    if len(w) > 1 and w[0] == "h" and w[1] not in "h":
        w = w[1:]  # la h e' muta
    cls, rest = "", w
    if w.startswith("sc") and len(w) > 2 and w[2] in "ei":
        cls, rest = "sh", w[2:]
    elif w.startswith("sch") and len(w) > 3 and w[3] in "ei":
        cls, rest = "k", w[3:]
    elif w.startswith("sc"):
        cls, rest = "k", w[2:]
    elif w.startswith("ch"):
        cls, rest = "k", w[2:]
    elif w.startswith("gh"):
        cls, rest = "g", w[2:]
    elif w.startswith("gli"):
        cls, rest = "ly", w[2:]
    elif w.startswith("gl"):
        cls, rest = "g", w[2:]
    elif w.startswith("gn"):
        cls, rest = "ny", w[2:]
    elif w.startswith("qu"):
        cls, rest = "kw", w[2:]
    elif len(w) > 1 and w[0] == "c" and w[1] in "ei":
        cls, rest = "tc", w[1:]
    elif len(w) > 1 and w[0] == "g" and w[1] in "ei":
        cls, rest = "dj", w[1:]
    elif w and w[0] in _ONS_SIMPLE:
        cls, rest = _ONS_SIMPLE[w[0]], w[1:]
        if cls == "y":
            cls = ""
            rest = "i" + rest
        # gruppo consonantico: 'st-','sp-': la occlusiva conta di piu'; 'tr-','bl-': resta la prima
        k = 0
        while k < len(rest) and rest[k] not in _VOWELS:
            k += 1
        cluster = rest[:k]
        if w[0] == "s" and cluster and cluster[0] in "ptcdbgk":
            cls = _ONS_SIMPLE.get(cluster[0], cls)
        rest = rest[k:]
    else:
        k = 0
        while k < len(w) and w[k] not in _VOWELS:
            k += 1
        rest = w[k:]
    # 'i' muta dopo c/g/sc/gl davanti a vocale (cia, gio, scia, glia)
    if cls in ("tc", "dj", "sh", "ly") and len(rest) > 1 and rest[0] == "i" and rest[1] in _VOWELS:
        rest = rest[1:]
    glide, main, diph, tail = "", "a", "", ""
    if rest:
        if len(rest) > 1 and rest[0] in "iu" and rest[1] in _VOWELS and rest[0] != rest[1]:
            glide, main, tail = rest[0], rest[1], rest[2:]
        else:
            main, tail = rest[0], rest[1:]
            if tail and tail[0] in "iu" and main in "aeo":
                diph, tail = main + tail[0], tail[1:]
    if main not in _VOWELS:
        main = "a"
    if cls == "kw":
        glide = glide or "u"
    nasal = bool(tail) and tail[0] in "nm" and not (len(tail) > 1 and tail[1] in _VOWELS)
    return cls, glide, main, diph, nasal


def _finals(cls: str, glide: str, main: str, diph: str, nasal: bool) -> list[str]:
    if nasal:
        return {"a": ["an"], "e": ["en", "eng"], "i": ["in", "ing"], "o": ["ong", "uo"], "u": ["un", "ong"]}[main]
    if diph:
        return {"ai": ["ai"], "ei": ["ei"], "oi": ["ei", "ai"], "au": ["ao"], "eu": ["ei", "ou"]}.get(diph, ["a"])
    if glide == "i":
        return {"a": ["ia", "a"], "e": ["ie", "ei"], "o": ["iao", "uo"], "u": ["iu", "u"], "i": ["i"]}[main]
    if glide == "u":
        return {"a": ["ua", "a"], "e": ["ui", "ei"], "i": ["ui", "i"], "o": ["uo", "o"], "u": ["u"]}[main]
    if main == "e" and cls in ("tc", "dj", "sh", "ly", "ny"):
        return ["ie", "e"]
    if main == "o" and cls in ("b", "p", "m", "f"):
        return ["o", "uo"]
    return {"a": ["a"], "e": ["ei", "e"], "i": ["i"], "o": ["uo", "o", "ou"], "u": ["u", "ou"]}[main]


_ZERO = {"a": "a", "an": "an", "en": "en", "eng": "eng", "ei": "ei", "e": "ei", "i": "yi", "in": "yin", "ing": "ying",
         "u": "wu", "un": "wen", "o": "wo", "uo": "wo", "ia": "ya", "ie": "ye", "iao": "yao", "iu": "you", "ua": "wa",
         "ui": "wei", "ai": "ai", "ao": "ao", "ou": "ou", "ong": "weng"}


def pinyin_candidates(w: str) -> list[str]:
    cls, glide, main, diph, nasal = _parse_syllable(w)
    fin = _finals(cls, glide, main, diph, nasal)
    out: list[str] = []
    if cls == "":
        out += [_ZERO.get(f, f) for f in fin]
        return out + ["a"]
    itype = fin[0].startswith("i") and fin[0] not in ("in", "ing") or fin[0] in ("i", "in", "ing", "ie")
    if cls in ("tc", "dj"):
        ons = ["j"] if itype else ["zh"]
    elif cls == "sh":
        ons = ["x"] if itype else ["sh"]
    elif cls == "ly":
        ons = ["l"]
    elif cls == "ny":
        ons = ["n"]
    elif cls == "s":
        ons = ["x", "s"] if fin[0] == "i" else ["s"]
    elif cls == "ts":
        ons = ["j", "z"] if fin[0] == "i" else ["z"]
    elif cls == "kw":
        ons = ["k"]
    elif cls == "v":
        ons = ["w", "f"]
    elif cls == "dj":
        ons = ["j"]
    else:
        ons = [cls]
    if cls in ("k", "g") and fin[0] == "i":  # ki / gi non esistono in cinese
        out += (["qi", "ji"] if cls == "k" else ["gui", "gei"])
    if cls in ("f", "v") and fin[0] in ("i", "ie"):
        out += ["wei", "fei"] if cls == "v" else ["fei"]
    if cls == "v":
        fin = ["ei"] if fin[0] in ("i", "ei", "e", "ie") else fin
    for o in ons:
        for f in fin:
            if o == "w" and f.startswith("u"):
                f = f[1:] or "u"
            out.append(o + f)
    base = ons[0]
    return out + [base + "a", base + "u", base + "i"]


def lyric_to_phones(lyric: str, py2ph: dict, lang: str = "it") -> tuple[list[str], bool]:
    """-> (fonemi, is_melisma). Melisma = nota di prolungamento (- + ~). [ma] = pinyin diretto."""
    raw = (lyric or "").strip()
    if raw in ("-", "+", "~", "ー", "_", "—"):
        return [], True
    if len(raw) > 2 and raw[0] == "[" and raw[-1] == "]" and raw[1:-1].lower() in py2ph:
        return py2ph[raw[1:-1].lower()].split(), False
    w = re.sub(r"[^a-z]", "", strip_accents(raw).lower()) or "a"
    if lang == "zh" and w in py2ph and w not in _BARE:
        return py2ph[w].split(), False
    for key in pinyin_candidates(w):
        if key in py2ph and key not in _BARE:
            return py2ph[key].split(), False
    return ["a"], False


SHIFT = [0]


def fit_range(m, auto=True) -> int:
    """Nota nel registro del modello: con auto, eventuali estremi vengono piegati di un'ottava."""
    v = int(round(float(m)))
    if not auto:
        return midi_clamp(v)
    while v > 84:
        v -= 12
    while v < 50:
        v += 12
    return midi_clamp(v)


def midi_clamp(m) -> int:
    return int(max(30, min(96, round(float(m)))))


def build_phrases(score: dict, py2ph: dict) -> tuple[list[dict], float]:
    bpm = float(score.get("bpm") or 120)
    spb = 60.0 / bpm
    notes = sorted(score.get("notes") or [], key=lambda n: float(n["start"]))
    auto = str(score.get("octave", "auto")) == "auto"
    SHIFT[0] = int(round(float(score.get("shift") or 0)))
    if auto and notes:  # porta la melodia (in ottave intere, senza deformarla) nel registro in cui il modello canta bene
        pairs = sorted((float(q["midi"]), max(0.05, float(q["len"]))) for q in notes)
        half, acc, med = sum(w for _, w in pairs) / 2.0, 0.0, pairs[-1][0]
        for m, w in pairs:
            acc += w
            if acc >= half:
                med = m
                break
        SHIFT[0] = 0 if 57.0 <= med <= 76.0 else int(max(-24, min(24, 12 * round((66.0 - med) / 12.0))))
    phrases: list[dict] = []
    cur = None
    cursor = 0.0
    last_final = "a"
    last_word = "la"
    last_midi = 60
    n_in_phrase = 0

    def new_phrase(t0: float) -> dict:
        return {"start": t0, "ph": [], "midi": [], "dur": [], "slur": [], "len": 0.0, "f0c": [], "pn": []}

    for n in notes:
        s = float(n["start"]) * spb
        d = max(0.08, float(n["len"]) * spb)
        if cur is not None and s < cursor:  # sovrapposizione: accorcia
            s = cursor
        gap = s - cursor
        if cur is not None and (gap >= 0.3 or n_in_phrase >= 16):
            phrases.append(cur)
            cur = None
        if cur is None:
            cur = new_phrase(s)
            n_in_phrase = 0
        elif gap >= 0.08:  # pausa breve dentro la frase
            cur["ph"].append("SP")
            cur["midi"].append(0)
            cur["dur"].append(round(gap, 4))
            cur["slur"].append(0)
            cur["pn"].append(-1)
        raw_lyric = (n.get("lyric") or "la").strip()
        phones, melisma = lyric_to_phones(raw_lyric, py2ph, str(score.get("lang") or "it"))
        midi = fit_range(n["midi"] + SHIFT[0], auto)
        if raw_lyric == "+":
            # OpenUtau: "+" assegna una NUOVA sillaba (ripete l'ultima parola), "+~" prolunga
            phones, melisma = lyric_to_phones(last_word or "la", py2ph, str(score.get("lang") or "it"))
        elif raw_lyric in ("+~", "-~", "~"):
            melisma = True
        if melisma:
            phones, slur = [last_final], 1
        else:
            slur = 0
            last_word = raw_lyric
        for p in phones:
            cur["ph"].append(p)
            cur["pn"].append(len(cur["f0c"]))
            cur["midi"].append(midi)
            cur["dur"].append(round(d, 4))
            cur["slur"].append(slur if p == phones[0] and melisma else 0)
        last_final = phones[-1]
        last_midi = midi
        cursor = s + d
        cur["len"] = round(cursor - cur["start"], 4)
        pts = n.get("f0") or []
        cur["f0c"].append({"t": round(s - cur["start"], 4), "d": round(d, 4), "midi": int(midi),
                           "pts": [[float(a), float(b)] for a, b in pts][:600],
                           "bri": n.get("bri"),
                           "dyn": [[float(a), float(b)] for a, b in (n.get("dyn") or [])][:600]})
        n_in_phrase += 1
    if cur is not None:
        phrases.append(cur)
    total = cursor
    return phrases, total


# ------------------------------------------------------------------ ambiente
def module_ok(name: str) -> str:
    try:
        __import__(name)
        return "ok"
    except Exception as e:  # noqa: BLE001
        return f"MANCA ({str(e)[:80]})"


def check_environment() -> dict:
    import ds_setup
    info = {
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "log_path": str(LOG_PATH),
    }
    try:
        import torch
        info["torch"] = torch.__version__
        info["cuda"] = bool(torch.cuda.is_available())
        if torch.cuda.is_available():
            info["gpu"] = torch.cuda.get_device_name(0)
    except Exception as e:  # noqa: BLE001
        info["torch_error"] = str(e)[:200]
    for m in ("numpy", "scipy", "librosa", "einops", "six", "yaml", "tqdm", "pyworld"):
        info["mod_" + m] = module_ok(m)
    info.update(ds_setup.status())
    return info


def missing_modules(info: dict) -> list[str]:
    need = ("numpy", "scipy", "librosa", "einops", "six", "yaml", "tqdm")
    return [m for m in need if str(info.get("mod_" + m, "")).startswith("MANCA")]


# ------------------------------------------------------------------ timbro voce
def apply_voice(wav_path: Path, formant: float) -> str:
    """Sposta i formanti (timbro) senza cambiare altezza/tempo. Richiede pyworld."""
    if abs(formant - 1.0) < 0.02:
        return "originale"
    try:
        import numpy as np
        import pyworld as pw
    except Exception as e:  # noqa: BLE001
        return f"timbro non applicato (pyworld mancante: {str(e)[:60]})"
    try:
        with wave.open(str(wav_path), "rb") as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768.0
        f0, t = pw.harvest(x, sr, f0_floor=70.0, f0_ceil=1100.0, frame_period=5.0)
        sp = pw.cheaptrick(x, f0, t, sr)
        ap = pw.d4c(x, f0, t, sr)
        n = sp.shape[1]
        src = np.arange(n) / formant
        grid = np.arange(n)
        sp2 = np.empty_like(sp)
        for k in range(sp.shape[0]):
            sp2[k] = np.interp(src, grid, sp[k])
        y = pw.synthesize(f0, np.ascontiguousarray(sp2), ap, sr, 5.0)
        m = float(np.max(np.abs(y))) or 1.0
        pcm = (np.clip(y / m * 0.9, -1, 1) * 32767).astype("<i2")
        with wave.open(str(wav_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm.tobytes())
        return f"timbro x{formant:.2f}"
    except Exception as e:  # noqa: BLE001
        return f"timbro non applicato ({str(e)[:80]})"


def apply_accent(wav_path: Path, score: dict, depth: float = 2.0, tau: float = 0.025) -> str:
    """Rende 'calcato' l'output neurale: picco di ampiezza su ogni attacco di nota."""
    try:
        import numpy as np
    except Exception:
        return "accento no (numpy)"
    try:
        bpm = float(score.get("bpm") or 120)
        spb = 60.0 / bpm
        notes = score.get("notes") or []
        if not notes:
            return "accento no (note)"
        with wave.open(str(wav_path), "rb") as w:
            sr = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float64) / 32768.0
        n = len(x)
        tt = np.arange(n, dtype=np.float64) / sr
        curve = np.ones(n, dtype=np.float64)
        depth, tau = float(depth), float(tau)
        for nd in notes:
            onset = max(0.0, float(nd.get("start", 0.0)) * spb)
            dur = max(0.05, float(nd.get("len", 0.5)) * spb)
            i0 = int(onset * sr)
            i1 = min(n, int((onset + dur) * sr))
            if i1 <= i0:
                continue
            seg = 1.0 + depth * np.exp(-(tt[i0:i1] - onset) / tau)
            curve[i0:i1] = np.maximum(curve[i0:i1], seg)
        y = x * curve
        m = float(np.max(np.abs(y))) or 1.0
        if m > 0.95:
            y = y * (0.95 / m)
        pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
        with wave.open(str(wav_path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes(pcm.tobytes())
        return "accento ok"
    except Exception as e:  # noqa: BLE001
        return f"accento no ({str(e)[:60]})"


# ------------------------------------------------------------------ fallback acustico (solo se richiesto)
def acoustic_fallback(score: dict, out_wav: Path) -> None:
    sr = 44100
    bpm = float(score.get("bpm") or 120)
    spb = 60.0 / bpm
    notes = score.get("notes") or []
    total = 0.5
    for n in notes:
        total = max(total, (float(n["start"]) + float(n["len"])) * spb + 0.3)
    samples = [0.0] * int(total * sr)
    for n in notes:
        f0 = 440.0 * (2 ** ((int(n["midi"]) - 69) / 12))
        t0 = int(float(n["start"]) * spb * sr)
        dur = max(0.05, float(n["len"]) * spb)
        for i in range(int(dur * sr)):
            if t0 + i >= len(samples):
                break
            t = i / sr
            env = min(1.0, t / 0.02) * min(1.0, (dur - t) / 0.05)
            sig = sum(a * math.sin(2 * math.pi * f0 * h * t) for h, a in ((1, .55), (2, .22), (3, .12), (4, .06)))
            samples[t0 + i] += env * sig * 0.25
    peak = max(1e-6, max(abs(x) for x in samples))
    with wave.open(str(out_wav), "w") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        for x in samples:
            w.writeframes(struct.pack("<h", int(max(-1, min(1, x / peak)) * 32767)))


# ------------------------------------------------------------------ rendering neurale
class NeuralError(Exception):
    pass


def _render_english(score: dict, out_wav: Path) -> str:
    """Canto inglese con DiffSinger ONNX (catena completa) + g2p cmudict.

    Seleziona il motore dal bank: 'lem' -> Lem DS 2.5 (runner dedicato,
    vocoder nsf_hifigan); altrimenti Chiaki.
    """
    import os
    home = os.path.expanduser("~")
    bank = str((score.get("voice") or {}).get("id") or "").lower()
    is_lem = "lem" in bank
    if is_lem:
        base = os.environ.get("BB_LEM_MODEL") or os.path.join(
            home, "Downloads", "BlackboneModels", "diffsinger_en", "LemDS25",
            "Lem-the-Shapeshifter-DS-2.5-dur26", "lem_v2_5")
        vocoder = os.environ.get("BB_LEM_VOCODER") or os.path.join(
            home, "Downloads", "BlackboneModels", "diffsinger_en", "vocoder", "onnx",
            "nsf_hifigan_44.1k_hop512_128bin_2024.02.onnx")
        emb = os.environ.get("BB_LEM_EMB") or os.path.join(base, "Civet.emb")
        runner = HERE / "ds_lem_runner.py"
        label = "Lem DS 2.5"
        if not os.path.isdir(base) or not os.path.isfile(vocoder) or not os.path.isfile(emb):
            raise NeuralError(
                "Modello Lem non trovato. Serve BlackboneModels/diffsinger_en/LemDS25/"
                "(lem_v2_5 con acoustic_lem_25.onnx, dsdur/, dsvariance/) e il vocoder "
                "nsf_hifigan in diffsinger_en/vocoder/onnx.")
    else:
        base = os.environ.get("BB_DS_EN_MODEL") or os.path.join(
            home, "Downloads", "BlackboneModels", "diffsinger_en", "Chiaki", "Chiaki")
        vocoder = os.environ.get("BB_DS_EN_VOCODER") or os.path.join(
            base, "dsvocoder", "chiaki_vocoder_2026.11.onnx")
        emb = os.environ.get("BB_DS_EN_EMB") or os.path.join(base, "embeds", "chiaki.emb")
        runner = HERE / "ds_chiaki_runner.py"
        label = "Chiaki"
        if not os.path.isdir(base) or not os.path.isfile(vocoder) or not os.path.isfile(emb):
            raise NeuralError(
                "Modello inglese non trovato. Scarica Chiaki in BlackboneModels/diffsinger_en "
                "(cartella Chiaki/Chiaki con files/, dsvocoder/, embeds/).")
    log({"status": "infer", "message": f"Motore inglese ({label} ONNX, catena completa)…", "progress": 0.3})
    _base_tr = int(score.get("transpose", 0) or 0)
    _harm = score.get("harmony")
    try:
        _harm = float(_harm) if _harm is not None else 0.0
    except Exception:
        _harm = 0.0
    _harm = int(round(_harm))

    def _do_render(extra_tr: int, out_path: Path) -> None:
        with tempfile.TemporaryDirectory(prefix="bb-dsen-") as td:
            inp = Path(td) / "score.json"
            inp.write_text(json.dumps({"bpm": score.get("bpm") or 120,
                                       "notes": score.get("notes") or [],
                                       "expr": str(score.get("expr") or "light")}), encoding="utf-8")
            _steps = score.get("steps")
            try:
                _steps = int(_steps) if _steps is not None else 64
            except Exception:
                _steps = 64
            _steps = max(8, min(128, _steps))
            cmd = [sys.executable, str(runner), "--model", base,
                   "--vocoder", vocoder, "--emb", emb, "--in", str(inp),
                   "--out", str(out_path), "--steps", str(_steps), "--depth", "0.5",
                   "--anticrackle", "--lp", "7000"]
            _port = score.get("port")
            if _port is not None:
                cmd += ["--port", str(_port)]
            _gl = score.get("g2pLang") or score.get("lang") or "en"
            cmd += ["--g2p-lang", str(_gl)]
            _octave = str(score.get("octave") or "auto")
            cmd += ["--octave", _octave]
            if score.get("vibrato") is False:
                cmd += ["--no-vibrato"]
            _tr = _base_tr + extra_tr
            if _tr:
                cmd += ["--transpose", str(_tr)]
            align_path = score.get("alignPath")
            if align_path and os.path.isfile(str(align_path)):
                cmd += ["--align", str(align_path)]
                log({"status": "infer", "message": "Allineamento fonematico (audio reale)…", "progress": 0.4})
            env = os.environ.copy()
            env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})
            proc = subprocess.Popen(cmd, cwd=str(HERE), env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace")
            tail = []
            import re as _re
            for line in proc.stdout:  # type: ignore[union-attr]
                line = line.rstrip()
                if line:
                    tail.append(line)
                    log_file("dsen> " + line)
                    _m = _re.search(r"\[dsdbg\] BLOCK (\d+)/(\d+)", line)
                    if _m:
                        _bi, _bt = int(_m.group(1)), int(_m.group(2))
                        log({"status": "infer",
                             "message": f"Render neurale: blocco {_bi}/{_bt}…",
                             "progress": round(0.3 + 0.6 * _bi / max(1, _bt), 3)})
            proc.wait()
            if proc.returncode != 0 or not out_path.is_file():
                dbg = [ln for ln in tail if "[dsdbg]" in ln]
                raise NeuralError("Motore inglese fallito: " + " | ".join((dbg + tail)[-8:]))

    _do_render(0, out_wav)
    if _harm:
        # armonia: seconda voce trasposta di _harm semitoni, mixata alla principale
        import soundfile as _sf
        import numpy as _np
        with tempfile.TemporaryDirectory(prefix="bb-hharm-") as hd:
            harm_wav = Path(hd) / "harm.wav"
            log({"status": "infer", "message": f"Armonia: seconda voce ({_harm:+d} semitoni)…", "progress": 0.6})
            _do_render(_harm, harm_wav)
            a, sra = _sf.read(str(out_wav), dtype="float32")
            b, srb = _sf.read(str(harm_wav), dtype="float32")
            if a.ndim > 1:
                a = a.mean(axis=1)
            if b.ndim > 1:
                b = b.mean(axis=1)
            n = max(len(a), len(b))
            a = _np.pad(a, (0, n - len(a)))
            b = _np.pad(b, (0, n - len(b)))
            mix = a * 0.75 + b * 0.35
            pk = float(_np.max(_np.abs(mix))) or 1.0
            if pk > 0.99:
                mix = mix * (0.99 / pk)
            _sf.write(str(out_wav), mix.astype("float32"), sra)
    return str(out_wav)


def render_neural(score: dict, out_wav: Path) -> str:
    # Motore unico: DiffSinger inglese (Chiaki ONNX, catena completa).
    return _render_english(score, out_wav)
    import ds_setup  # noqa: unreachable (mantenuto per compatibilità)

    def cb(msg: str, pct=None):
        prog = 0.1 + (0.3 * pct / 100.0 if pct is not None else 0.0)
        log({"status": "infer", "message": msg, "progress": round(prog, 3)})

    log({"status": "infer", "message": "Controllo motore e modelli…", "progress": 0.08})
    try:
        ds_setup.ensure_all(cb)
    except Exception as e:  # noqa: BLE001
        raise NeuralError(f"Preparazione motore fallita: {e}")

    repo = ds_setup.REPO
    py2ph = load_py2ph(repo)
    phrases, total = build_phrases(score, py2ph)
    voice = str((score.get("voice") or {}).get("ds") or "").strip()
    if voice:
        log({"status": "infer", "message": "Voce allenata: %s" % voice, "progress": 0.2})
        with tempfile.TemporaryDirectory(prefix="bb-dsv-") as td:
            v_in = Path(td) / "score.json"
            v_in.write_text(json.dumps({"phrases": phrases}), encoding="utf-8")
            cmd = [sys.executable, str(HERE / "ds_voice_runner.py"), "--exp", voice,
                   "--in", str(v_in), "--out", str(out_wav)]
            env = os.environ.copy()
            env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"})
            proc = subprocess.Popen(cmd, cwd=str(HERE), env=env, stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                    errors="replace")
            err = None
            for line in proc.stdout:  # type: ignore[union-attr]
                line = line.rstrip()
                if not line:
                    continue
                if line.startswith("{"):
                    try:
                        evt = json.loads(line)
                    except Exception:
                        evt = None
                    if evt:
                        if evt.get("status") == "error":
                            err = evt
                        elif evt.get("status") == "info":
                            log({"status": "infer", "message": evt["message"], "progress": 0.7})
                        continue
                log_file("dsvoice> " + line)
            proc.wait()
        if err:
            raise NeuralError("[%s] %s" % (err.get("stage", "v"), err.get("message", "")))
        if proc.returncode != 0 or not out_wav.is_file():
            raise NeuralError("La voce allenata non ha prodotto audio (codice %s)" % proc.returncode)
        log_file("accento: " + apply_accent(out_wav, score))
        return out_wav
    if SHIFT[0]:
        log_file(f"Melodia trasposta di {SHIFT[0] // 12:+d} ottave per il registro del modello")
    if not phrases:
        raise NeuralError("Nessuna nota da sintetizzare")
    n_ph = sum(len(p["ph"]) for p in phrases)
    log_file(f"{len(phrases)} frasi, {n_ph} fonemi: " + " | ".join(" ".join(p["ph"]) for p in phrases[:6]))

    with tempfile.TemporaryDirectory(prefix="bb-ds-") as td:
        inp = Path(td) / "score.json"
        inp.write_text(json.dumps({"phrases": phrases, "min_len": total, "expr": str(score.get("expr") or "light"), "speedup": int(score.get("speedup") or 0)}), encoding="utf-8")
        cmd = [sys.executable, str(HERE / "ds_runner.py"), "--repo", str(repo),
               "--exp", ds_setup.MODELS["acoustic"]["exp"], "--in", str(inp), "--out", str(out_wav)]
        log_file("CMD " + " ".join(cmd))
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONUTF8"] = "1"  # il codice DiffSinger apre i file senza encoding: su Windows sarebbe cp1252
        proc = subprocess.Popen(cmd, cwd=str(repo), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace")
        tail: list[str] = []
        err_evt = None
        done_evt = None
        for line in proc.stdout:  # type: ignore[union-attr]
            line = line.rstrip()
            if not line:
                continue
            if line.startswith("{"):
                try:
                    evt = json.loads(line)
                except Exception:
                    evt = None
                if evt:
                    st = evt.get("status")
                    if st == "stage":
                        log({"status": "infer", "message": "Neurale: " + evt["stage"], "progress": 0.5})
                    elif st == "progress":
                        pr = 0.5 + 0.45 * (evt["done"] / max(1, evt["total"]))
                        log({"status": "infer", "message": f"Sintesi frase {evt['done'] + 1}/{evt['total']}…",
                             "progress": round(pr, 3)})
                    elif st == "error":
                        err_evt = evt
                    elif st == "done":
                        done_evt = evt
                    elif st == "info" and evt.get("message"):
                        log({"status": "infer", "message": evt["message"], "progress": 0.5})
                    else:
                        log_file("runner: " + line)
                    continue
            tail.append(line)
            tail = tail[-25:]
            log_file("runner> " + line)
        proc.wait()
        if err_evt:
            log_file("TRACE " + err_evt.get("trace", ""))
            raise NeuralError(f"[{err_evt.get('stage')}] {err_evt.get('message')}\n{err_evt.get('trace', '')[-700:]}")
        if proc.returncode != 0 or not done_evt:
            raise NeuralError(f"Il motore e' uscito con codice {proc.returncode}.\n" + "\n".join(tail[-8:]))
    if not out_wav.is_file() or out_wav.stat().st_size < 1000:
        raise NeuralError("Il motore non ha scritto il WAV")
    fx = apply_voice(out_wav, float((score.get("voice") or {}).get("formant", 1.0)))
    log_file("accento: " + apply_accent(out_wav, score))
    return fx


# ------------------------------------------------------------------ main
def main() -> int:
    global PLAIN
    ap = argparse.ArgumentParser()
    ap.add_argument("--score", default="")
    ap.add_argument("--out", default="")
    ap.add_argument("--allow-fallback", action="store_true")
    ap.add_argument("--status-only", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    PLAIN = args.selftest

    log_file("===== neural_sing start =====")
    env = check_environment()
    log({"status": "env", "message": "Ambiente controllato", "progress": 0.05, "env": env})

    if args.status_only:
        log({"status": "done", "message": "status only", "progress": 1.0, "env": env})
        return 0

    if args.selftest:
        print(json.dumps(env, indent=2, ensure_ascii=False))
        score = {"bpm": 100, "voice": {"formant": 1.0}, "notes": [
            {"start": 0, "len": 1, "midi": 64, "lyric": "la"},
            {"start": 1, "len": 1, "midi": 67, "lyric": "mi"},
            {"start": 2, "len": 2, "midi": 72, "lyric": "ku"}]}
        args.out = str(Path(tempfile.gettempdir()) / "blackbone_selftest.wav")
    elif args.score:
        score = json.loads(Path(args.score).read_text(encoding="utf-8-sig"))
    else:
        score = json.loads(sys.stdin.read())

    if not (score.get("notes") or []):
        log({"status": "error", "message": "Nessuna nota nello spartito"})
        return 1
    out = Path(args.out or score.get("out") or "blackbone_neural.wav").resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    problem = None
    miss = missing_modules(env)
    if "torch_error" in env:
        problem = "PyTorch non importa: " + env["torch_error"]
    elif miss:
        problem = ("Mancano pacchetti Python: " + ", ".join(miss) +
                   ". Chiudi l'app e rilancia start.bat (li installa).")
    if problem is None:
        try:
            fx = render_neural(score, out)
            log({"status": "done", "message": "DiffSinger OK (" + fx + ")", "progress": 1.0,
                 "wav": str(out), "engine": "diffsinger", "log": str(LOG_PATH)})
            return 0
        except NeuralError as e:
            problem = str(e)
        except Exception as e:  # noqa: BLE001
            import traceback
            problem = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-600:]}"

    log_file("ERRORE: " + problem)
    if args.allow_fallback or os.environ.get("BB_NEURAL_FALLBACK") == "1":
        acoustic_fallback(score, out)
        log({"status": "done", "message": "FALLBACK (non AI): " + problem, "progress": 1.0, "wav": str(out),
             "engine": "fallback", "reasons": [problem], "log": str(LOG_PATH)})
        return 0
    log({"status": "error", "message": problem, "reasons": [problem], "log": str(LOG_PATH)})
    return 2


if __name__ == "__main__":
    sys.exit(main())
