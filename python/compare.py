#!/usr/bin/env python3
"""Blackbone compare: confronta due canzoni (solo voce) senza base musicale.

Per ogni file: trascrizione Whisper con timestamp per parola, durata di ogni
parola, f0 mediano per parola, stats di pitch (espressivita'), rapporto
voiced/unvoiced, RMS. Poi un punteggio di similarita' fra i due brani.

Uso:
  python compare.py --a branoA.wav --b branoB.wav [--json out.json] [--model base]
"""
import argparse
import json
import os
import sys

import numpy as np

try:
    import soundfile as sf
except Exception:  # pragma: no cover
    sf = None

try:
    import pyworld as pw
except Exception:  # pragma: no cover
    pw = None

try:
    import whisper
except Exception:  # pragma: no cover
    whisper = None


def load(path):
    if sf is not None:
        y, sr = sf.read(path, dtype="float32", always_2d=False)
        if y.ndim > 1:
            y = y.mean(axis=1)
        return y, sr
    import wave
    w = wave.open(path, "rb")
    n = w.getnframes()
    ch = w.getnchannels()
    sw = w.getsampwidth()
    raw = w.readframes(n)
    if sw == 2:
        y = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 4:
        y = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        y = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
    if ch > 1:
        y = y.reshape(-1, ch).mean(axis=1)
    return y, w.getframerate()


def f0_stats(y, sr):
    if pw is None or len(y) < sr // 4:
        return {}
    hop = 256
    f0, t = pw.harvest(np.ascontiguousarray(y, dtype=np.float64), sr,
                       f0_floor=60.0, f0_ceil=1100.0,
                       frame_period=hop * 1000.0 / sr)
    v = f0[f0 > 0]
    if not len(v):
        return {"voiced_ratio": 0.0}
    midi = 69.0 + 12.0 * np.log2(v / 440.0)
    return {
        "voiced_ratio": round(float(len(v) / max(1, len(f0))), 3),
        "f0_median_hz": round(float(np.median(v)), 1),
        "f0_std_hz": round(float(np.std(v)), 1),
        "midi_std": round(float(np.std(midi)), 2),
        "midi_min": round(float(np.min(midi)), 1),
        "midi_max": round(float(np.max(midi)), 1),
        "frames": len(v),
    }


def f0_series(y, sr, hop=256):
    if pw is None or len(y) < sr // 4:
        return np.array([]), np.array([])
    f0, t = pw.harvest(np.ascontiguousarray(y, dtype=np.float64), sr,
                       f0_floor=60.0, f0_ceil=1100.0,
                       frame_period=hop * 1000.0 / sr)
    return f0, t


def transcribe(path, model_name="base", lang=None):
    if whisper is None:
        return {"error": "whisper non disponibile"}
    m = whisper.load_model(model_name)
    kw = {"word_timestamps": True}
    if lang:
        kw["language"] = lang
    r = m.transcribe(path, **kw)
    words = []
    for seg in r.get("segments", []):
        for w in seg.get("words", []) or []:
            words.append({
                "w": (w.get("word") or "").strip(),
                "start": round(float(w.get("start", 0.0)), 2),
                "end": round(float(w.get("end", 0.0)), 2),
                "dur": round(float(w.get("end", 0.0)) - float(w.get("start", 0.0)), 2),
            })
    return {"text": (r.get("text") or "").strip(), "words": words,
            "language": r.get("language")}


def per_word_f0(words, f0, t):
    if not len(f0) or not len(t):
        return
    for w in words:
        m = (t >= w["start"]) & (t <= w["end"])
        v = f0[m]
        v = v[v > 0]
        w["f0_med"] = round(float(np.median(v)), 1) if len(v) else None
        w["midi_med"] = round(float(69 + 12 * np.log2(np.median(v) / 440.0)), 1) if len(v) else None


def similarity(a, b):
    out = {}
    if a.get("f0_stats", {}).get("voiced_ratio") and b.get("f0_stats", {}).get("voiced_ratio"):
        va = a["f0_stats"]["voiced_ratio"]
        vb = b["f0_stats"]["voiced_ratio"]
        out["voiced_ratio_delta"] = round(abs(va - vb), 3)
    if a.get("f0_stats", {}).get("midi_std") and b.get("f0_stats", {}).get("midi_std"):
        sa = a["f0_stats"]["midi_std"]
        sb = b["f0_stats"]["midi_std"]
        out["expressiveness_ratio"] = round(min(sa, sb) / max(1e-6, max(sa, sb)), 3)
    if a.get("duration") and b.get("duration"):
        out["duration_ratio"] = round(min(a["duration"], b["duration"]) / max(0.01, max(a["duration"], b["duration"])), 3)
    wa = [w["w"].lower() for w in a.get("words", [])]
    wb = [w["w"].lower() for w in b.get("words", [])]
    if wa and wb:
        sa, sb = set(wa), set(wb)
        out["shared_words"] = len(sa & sb)
        out["jaccard"] = round(len(sa & sb) / max(1, len(sa | sb)), 3)
    return out


def analyze(path, model_name, lang):
    y, sr = load(path)
    dur = len(y) / sr
    f0, t = f0_series(y, sr)
    tr = transcribe(path, model_name, lang)
    per_word_f0(tr.get("words", []), f0, t)
    return {
        "file": os.path.basename(path),
        "duration": round(dur, 2),
        "sample_rate": sr,
        "rms": round(float(np.sqrt(np.mean(y ** 2))), 4),
        "peak": round(float(np.max(np.abs(y))), 4),
        "f0_stats": f0_stats(y, sr),
        "text": tr.get("text", ""),
        "language": tr.get("language"),
        "words": tr.get("words", []),
        "transcribe_error": tr.get("error"),
    }


def write_ust(res, path, bpm=120.0, tick=480):
    """Scrive un UST (importabile da Blackbone/UTAU) con melodia e testo del brano."""
    notes = [w for w in res.get("words", []) if w.get("dur", 0) >= 0.08]
    if not notes:
        return 0
    lines = ["[#VERSION]", "OUTPUT=BlackboneCompare", "[#TRACKEND]"]
    for i, w in enumerate(notes):
        midi = w.get("midi_med") or 60
        m = int(round(float(midi)))
        while m < 55:          # registro vocale (il mix abbassa l'ottava)
            m += 12
        while m > 79:
            m -= 12
        ln = max(1, int(round(w["dur"] * bpm / 60.0 * tick)))
        lines += ["[#%04d]" % i, "Length=%d" % ln, "Lyric=%s" % w["w"].replace("\n", " "),
                  "NoteNum=%d" % m, "PBS=-0;2", "PBSt=0", "P=0",
                  "Vel=100", "Mod=50", "Intensity=100", "Pan=0"]
    open(path, "w", encoding="utf-8", newline="\r\n").write("\n".join(lines))
    return len(notes)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True)
    ap.add_argument("--b", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--model", default="base")
    ap.add_argument("--lang", default=None)
    ap.add_argument("--score", default=None, help="scrive un UST con testo+melodia del brano A")
    ap.add_argument("--bpm", type=float, default=120.0)
    a = ap.parse_args()
    ra = analyze(a.a, a.model, a.lang)
    rb = analyze(a.b, a.model, a.lang) if a.b else None
    res = {"a": ra, "b": rb, "similarity": similarity(ra, rb) if rb else {}}
    if a.json:
        json.dump(res, open(a.json, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if a.score:
        n = write_ust(ra, a.score, a.bpm)
        print("UST:", a.score, "note", n)
    print("=== A:", ra["file"], "dur", ra["duration"], "s ===")
    print("testo:", ra["text"][:300])
    print("pitch:", ra["f0_stats"])
    for w in ra["words"]:
        print("  %6.2f-%6.2f (%4.2fs) %-14s f0=%s" % (w["start"], w["end"], w["dur"], w["w"], w.get("f0_med")))
    if rb:
        print("=== B:", rb["file"], "dur", rb["duration"], "s ===")
        print("testo:", rb["text"][:300])
        print("pitch:", rb["f0_stats"])
        for w in rb["words"]:
            print("  %6.2f-%6.2f (%4.2fs) %-14s f0=%s" % (w["start"], w["end"], w["dur"], w["w"], w.get("f0_med")))
        print("=== similarita ===", json.dumps(res["similarity"], ensure_ascii=False))
    if a.json:
        print("JSON:", a.json)


if __name__ == "__main__":
    main()