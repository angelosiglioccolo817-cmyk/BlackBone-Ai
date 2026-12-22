#!/usr/bin/env python3
"""Blackbone WORLD sample renderer.

Stile UTAU/worldline: analisi WORLD del campione (f0, sp, ap), pitch-shift
che PRESERVA le formanti (si cambia solo f0), durata adattata con loop
crossfaded, vibrato/modulazione, inviluppo e overlap-add tra le note.

Uso:
  python world_render.py --bank <dir> --score <score.json> --out <wav>
"""
import argparse
import json
import os
import sys
import wave

import numpy as np

try:
    import pyworld as pw
except Exception:  # pragma: no cover
    pw = None


# ---------------------------------------------------------------- bank I/O
def load_bank(bank_dir, bin_path=None, man_path=None):
    man_path = man_path or os.path.join(bank_dir, "bank.json")
    bin_path = bin_path or os.path.join(bank_dir, "bank.bin")
    man = json.load(open(man_path, "r", encoding="utf-8"))
    raw = open(bin_path, "rb").read()
    pcm = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    out = []
    for s in man.get("samples", []):
        a = int(s.get("off", 0))
        b = int(s.get("end", a))
        y = pcm[a:b].copy()
        if not len(y):
            continue
        s = dict(s)
        s["pcm"] = y
        s["sr"] = int(s.get("sr") or 44100)
        oto = s.get("oto") or {}
        s["o0"] = _num(oto.get("offset"), 0.0)          # inizio vocale (s)
        s["cc"] = _num(oto.get("consonant"), 0.0)       # durata consonante (s)
        s["pre"] = _num(oto.get("preutter"), 0.0)       # preutterance (s)
        s["ov"] = _num(oto.get("overlap"), 0.0)         # overlap (s)
        s["cut"] = _num(oto.get("cutoff"), 0.0)         # cutoff (s)
        s["ls"] = _num(s.get("ls"), 0.0)
        s["le"] = _num(s.get("le"), 0.0)
        # normalizzazione RMS: tutte le note hanno lo stesso volume
        rms = float(np.sqrt(np.mean(y.astype(np.float64) ** 2))) or 1e-6
        s["gain"] = float(np.clip(0.12 / rms, 0.5, 2.2))
        out.append(s)
    return man, out


def hz(m):
    return 440.0 * (2.0 ** ((float(m) - 69.0) / 12.0))


def midi_of(f):
    return 69.0 + 12.0 * np.log2(np.maximum(f, 1e-6) / 440.0)


# ---------------------------------------------------------------- dsp utils
def loop_extend(x, sr, ls, le, dur):
    """Prolunga il campione fino a dur sec con loop crossfaded sulla parte stabile."""
    n = int(round(dur * sr))
    if n <= len(x):
        return x[:n]
    if le <= ls + 1e-3:
        return np.pad(x, (0, n - len(x)))
    seg = x[int(ls * sr):int(le * sr)]
    if len(seg) < 32:
        return np.pad(x, (0, n - len(x)))
    fade = min(len(seg) // 3, int(sr * 0.012))
    w = np.ones(len(seg), dtype=np.float32)
    if fade > 1:
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)
        w[:fade] = ramp
        w[-fade:] = ramp[::-1]
    out = np.zeros(n, dtype=np.float32)
    out[:len(x)] = x
    pos = len(x)
    while pos < n:
        k = min(len(seg), n - pos)
        out[pos:pos + k] += seg[:k] * w[:k]
        pos += max(1, k - fade)
    return out


def env_ar(n, sr, att, dec, sus=1.0):
    e = np.full(n, sus, dtype=np.float32)
    a = max(1, min(n, int(att * sr)))
    e[:a] *= np.linspace(0.0, 1.0, a, dtype=np.float32)
    d = max(1, min(n, int(dec * sr)))
    e[-d:] *= np.linspace(1.0, 0.0, d, dtype=np.float32)
    return e


def vibrato_f0(f0, t, depth_cents, rate=5.6, fade=0.35):
    if depth_cents <= 0.5 or len(t) < 4:
        return f0
    dur = float(t[-1] - t[0]) or 1.0
    ramp = np.clip((t - t[0]) / max(1e-3, fade * dur), 0.0, 1.0)
    cents = depth_cents * ramp * np.sin(2.0 * np.pi * rate * (t - t[0]))
    return f0 * (2.0 ** (cents / 1200.0))


def resample_f0(f0, t, n_out, sr):
    """Interpola f0 sul nuovo numero di frame (durata cambiata)."""
    if len(t) < 2:
        return np.full(n_out, float(f0[0]) if len(f0) else 0.0)
    return np.interp(np.linspace(0.0, 1.0, n_out), np.linspace(0.0, 1.0, len(t)), f0)


# ---------------------------------------------------------------- core
def render_sample(s, target_midi, dur, mod=0.85, vib_cents=0.0, gain=1.0):
    """-> (y, sr). Pitch-shift formant-preserving + durata = dur.

    Analisi WORLD sul campione ORIGINALE (nessun loop nel dominio tempo):
    la durata si ottiene ripetendo i FRAME stabili con crossfade spettrale,
    cosi' non si sentono parole ripetute ne' click.
    """
    x = s["pcm"].astype(np.float64)
    sr = s["sr"]
    if s["cut"] > 0:
        x = x[:max(64, int(s["cut"] * sr))]
    hop = 256
    fps = hop / float(sr)          # secondi per frame
    fp = fps * 1000.0              # millisecondi per frame (API pyworld)
    if pw is None:
        r = hz(target_midi) / max(1e-6, float(np.median(f0_of(x, sr))))
        idx = np.arange(0, max(1, len(x) - 1), r)
        y = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
        return y * gain, sr

    f0, t = pw.harvest(x, sr, f0_floor=60.0, f0_ceil=1100.0, frame_period=fp)
    if len(f0) < 3:
        f0 = np.full(max(3, len(x) // hop), hz(target_midi), dtype=np.float64)
        t = np.arange(len(f0)) * fp
    sp = pw.cheaptrick(x, f0, t, sr)
    ap = pw.d4c(x, f0, t, sr)
    nf = len(f0)

    # frame di attacco (offset + consonante) e blocco stabile da ripetere
    i_head = int(round((s["o0"] + s["cc"]) / fps))
    i_head = max(1, min(nf - 2, i_head))
    i0, i1 = i_head, nf
    if s["ls"] > 0:
        i0 = max(i_head, int(round(s["ls"] / fps)))
    if s["le"] > 0:
        i1 = min(nf, int(round(s["le"] / fps)))
    if i1 <= i0 + 1:
        i0, i1 = i_head, nf
    block = max(1, i1 - i0)

    need = int(round(dur / fps)) + 1
    n_head = min(i_head, max(1, need - 2))
    n_st = max(1, need - n_head)
    # time-stretch per interpolazione dei frame: nessuna ripetizione udibile
    src = i0 + np.linspace(0.0, max(0.0, block - 1), n_st)
    idx = np.concatenate([np.arange(n_head), src])

    def _interp(arr, xi):
        a0 = np.clip(np.floor(xi).astype(int), 0, len(arr) - 1)
        a1 = np.minimum(a0 + 1, len(arr) - 1)
        fr = (xi - a0)[:, None] if arr.ndim > 1 else (xi - a0)
        return arr[a0] * (1.0 - fr) + arr[a1] * fr

    sps = _interp(sp, idx)
    aps = _interp(ap, idx)
    f0s = _interp(f0, idx)

    voiced = f0s > 0
    mean = float(np.mean(f0s[voiced])) if voiced.any() else hz(target_midi)
    base = f0s
    if voiced.any() and mod > 0.001:
        base = np.where(voiced, mean * (f0s / mean) ** (1.0 - mod), f0s)
    tgt = hz(target_midi)
    f0_new = np.where(voiced, tgt * (base / max(1e-6, mean)), 0.0)
    if vib_cents > 0.5:
        tt = np.arange(len(f0_new)) * fps
        f0_new = np.where(voiced, vibrato_f0(np.maximum(f0_new, 1e-6), tt, vib_cents), 0.0)
    y = pw.synthesize(f0_new, sps, aps, sr, frame_period=fp)
    n = int(round(dur * sr))
    if len(y) < n:
        y = np.pad(y, (0, n - len(y)))
    y = y[:n]
    e = env_ar(len(y), sr, 0.0012, 0.015)
    tt = np.arange(len(y), dtype=np.float64) / sr
    accent = 1.0 + 1.0 * np.exp(-tt / 0.03)
    y = y * e * accent
    pk = float(np.max(np.abs(y))) if len(y) else 0.0
    if pk > 0.97:
        y = y * (0.97 / pk)
    return (y * gain).astype(np.float32), sr


def f0_of(x, sr):
    if pw is None:
        return np.array([440.0])
    f0, _ = pw.harvest(x, sr)
    v = f0[f0 > 0]
    return v if len(v) else np.array([440.0])


# ---------------------------------------------------------------- song
def _closest_sample(bank, label, midi, preferred_kind):
    key = str(label or "").strip().lower()
    pool = [s for s in bank if str(s.get("label", "")).strip().lower() == key]
    if not pool:
        return None
    pool.sort(key=lambda s: (
        0 if str(s.get("kind", "")) == preferred_kind else 1,
        abs((_num(s.get("midi"), 60.0) + _num(s.get("cents"), 0.0) / 100.0) - midi),
    ))
    return pool[0]


def _part_weight(label):
    text = str(label or "")
    return 0.6 + sum(ch.lower() in "aeiou" for ch in text) * 0.4 + len(text) * 0.05


def pick_sample_sequence(bank, midi, lyric, syllables=None):
    label = str(lyric or "").strip().lower()
    if not label:
        return None
    direct = _closest_sample(bank, label, midi, "word")
    if direct is not None:
        return [(direct, 1.0)]
    labels = [str(x).strip().lower() for x in (syllables or [label]) if str(x).strip()]
    if not labels:
        return None
    parts = []
    for syllable in labels:
        sample = _closest_sample(bank, syllable, midi, "syl")
        if sample is None:
            return None
        parts.append((sample, _part_weight(syllable)))
    return parts


def _num(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d


def render_song(bank, score, out_wav):
    sr = 44100
    spb = 60.0 / _num(score.get("bpm"), 120.0)
    notes = sorted(score.get("notes") or [], key=lambda n: _num(n.get("start"), 0.0))
    total = max([_num(n.get("start"), 0.0) + _num(n.get("len"), 0.5) for n in notes] + [0.0])
    n_samp = int(round((total * spb + 0.35) * sr))
    mix = np.zeros(n_samp, dtype=np.float32)
    shift = _num(score.get("shift"), 0.0)
    mod_lane = _num(score.get("mod"), 0.85) if score.get("mod") is not None else 0.85
    used = 0
    missing = []
    prev = None
    for n in notes:
        st = _num(n.get("start"), 0.0) * spb
        dur = max(0.05, _num(n.get("len"), 0.5) * spb)
        midi = _num(n.get("midi"), 60.0) + shift
        parts = pick_sample_sequence(bank, midi, n.get("lyric"), n.get("syllables"))
        if not parts:
            L = str(n.get("lyric") or "").strip()
            if L and L not in missing:
                missing.append(L)
            continue
        s = parts[0][0]
        if prev is not None and s["pre"] > 0:   # preutterance: attacco in anticipo (legato)
            st = max(0.0, st - s["pre"])
        if prev is not None and s["ov"] > 0:    # overlap: attacca prima, il mix fonde
            st = max(0.0, st - s["ov"] * 0.5)
        vib = _num(n.get("vd"), _num(score.get("vib"), 0.0))
        weight_sum = sum(weight for _, weight in parts) or len(parts)
        elapsed = 0.0
        for i, (sample, weight) in enumerate(parts):
            part_dur = dur - elapsed if i == len(parts) - 1 else dur * weight / weight_sum
            g = 0.9 * (_num(n.get("dyn"), 100.0) / 100.0) * _num(sample.get("gain"), 1.0)
            y, _ = render_sample(sample, midi, part_dur, mod=mod_lane, vib_cents=vib * 0.6, gain=g)
            a = int(round((st + elapsed) * sr))
            b = min(len(mix), a + len(y))
            if b > a:
                mix[a:b] += y[:b - a]
            elapsed += part_dur
        used += 1
        prev = s
    peak = float(np.max(np.abs(mix))) or 1.0
    if peak > 0.98:
        mix *= 0.98 / peak
    pcm = np.clip(mix, -1.0, 1.0)
    pcm = (pcm * 32767.0).astype("<i2")
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return {"ok": True, "wav": out_wav, "notes": used, "missing": missing,
            "seconds": round(len(mix) / sr, 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bank", required=True)
    ap.add_argument("--bin", default=None)
    ap.add_argument("--man", default=None)
    ap.add_argument("--score", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    man, bank = load_bank(a.bank, a.bin, a.man)
    score = json.load(open(a.score, "r", encoding="utf-8"))
    r = render_song(bank, score, a.out)
    r["engine"] = "world"
    r["samples"] = len(bank)
    print(json.dumps({"status": "done", **r}), flush=True)


if __name__ == "__main__":
    main()