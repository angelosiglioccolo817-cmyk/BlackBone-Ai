"""Runner ONNX DiffSinger — Lem the Shapeshifter DS 2.5 (inglese).

Pipeline: g2p_en (ARPAbet) -> linguistic.onnx (condiviso) -> duration.onnx ->
SP head/tail -> linguistic.onnx -> variance (pitch MIDI, retake) -> acoustic
(f0 Hz, voicing) -> vocoder nsf_hifigan (f0 Hz).

Differenze vs Chiaki: linguistic.onnx unico, encoder/spk 256-dim, variance
produce voicing+tension (non breathiness), acoustic ha input `voicing`, e le
sessioni ONNX sono create con ottimizzazioni del grafo DISABILITATE (su questa
macchina l'ottimizzatore ONNX 1.22 va in access violation su questi modelli).
"""
import argparse
import json
import wave
from pathlib import Path

import numpy as np
from ds_expression import make_expression_profiles

SP = 2      # token di silenzio (phonemes.json "SP": 2)
HEAD = 8    # frame di silenzio a inizio (OpenUtau headFrames)
TAIL = 8    # frame di silenzio a fine (OpenUtau tailFrames)
VOWELS = {"aa", "ae", "ah", "ao", "aw", "ax", "ay", "eh", "er", "ey", "ih", "iy", "ow", "oy", "uh", "uw"}
VOWEL_HINTS = {"a": {"aa", "ah", "ae", "ao"}, "e": {"eh", "ey", "iy"},
               "i": {"ih", "iy"}, "o": {"ow", "ao", "aa", "ah"},
               "u": {"uw", "uh"}, "y": {"iy", "ih"}}

_G2P = None


def g2p(word):
    global _G2P
    w = word.lower().strip()
    if not w:
        return ["ah"]
    try:
        if _G2P is None:
            from g2p_en import G2p
            _G2P = G2p()
        out = [p.rstrip("0123456789").lower() for p in _G2P(w) if p.strip()]
        if out:
            return out
    except Exception:
        pass
    import cmudict
    d = cmudict.dict()
    return [p.rstrip("0123456789").lower() for p in d[w][0]] if w in d else ["ah"]


_IT_VOW = {"a": "aa", "e": "eh", "i": "iy", "o": "ow", "u": "uw"}


def g2p_it(word):
    w = str(word or "").lower().strip()
    ph, i, n = [], 0, len(w)
    while i < n:
        c, nx = w[i], w[i + 1] if i + 1 < n else ""
        if c in _IT_VOW:
            if c == "i" and nx in _IT_VOW:
                ph.append("iy"); i += 1; continue
            if c == "u" and nx in _IT_VOW:
                ph.append("w"); i += 1; continue
            ph.append(_IT_VOW[c]); i += 1; continue
        if c == "c" and nx in "ei":
            ph.append("ch"); i += 1; continue
        if c == "c": ph.append("k"); i += 1; continue
        if c == "g" and nx in "ei":
            ph.append("jh"); i += 1; continue
        if c == "g": ph.append("g"); i += 1; continue
        if c == "h": i += 1; continue
        if c == "s":
            if nx == "c" and i + 2 < n and w[i + 2] in "ei":
                ph.append("sh"); i += 2; continue
            ph.append("s"); i += 1; continue
        if c in ("z", "r", "l", "m", "n", "p", "b", "t", "d", "f", "v"):
            ph.append(c); i += 1; continue
        if c == "q": ph.append("k"); i += 1; continue
        i += 1
    return ph or ["ah"]


def midi_to_hz(midi):
    return 440.0 * (2.0 ** ((np.asarray(midi, np.float64) - 69.0) / 12.0))


def deess(y, sr, hop, f0_hz, head, f_lo=200.0, f_hi=430.0, fc=5500.0, max_db=-9.0):
    import scipy.signal as sg
    f0 = np.asarray(f0_hz, np.float64)
    n = len(y)
    frames = head + (np.arange(n) // hop)
    frames = np.clip(frames, 0, len(f0) - 1)
    f0s = f0[frames]
    h = np.clip((f0s - f_lo) / max(1.0, (f_hi - f_lo)), 0.0, 1.0)
    g_min = 10.0 ** (max_db / 20.0)
    g = 1.0 + h * (g_min - 1.0)
    sos = sg.butter(4, fc / (sr / 2.0), btype="highpass", output="sos")
    hf = sg.sosfiltfilt(sos, y).astype(np.float32)
    return (y - (1.0 - g) * hf).astype(np.float32)


def note_lyric(note):
    lyric = str(note.get("lyric") or "").strip()
    full_word = str(note.get("fullWord") or "").strip()
    if lyric in ("-", "+", "~", "ー", "_", "—"):
        return full_word or lyric or "ah"
    if not lyric or (lyric.lower() == "la" and full_word and full_word.lower() != "la"):
        return full_word or lyric or "ah"
    return lyric


def parse_elongation(lyric):
    import re as _re
    runs = list(_re.finditer(r"([A-Za-z])\1{2,}", lyric))
    n = max(1, len(lyric))
    elong = []
    for m in runs:
        center = (m.start() + m.end()) / 2.0
        prefix, suffix = lyric[:m.start()], lyric[m.end():]
        has_prefix = any(c.isalpha() for c in prefix)
        has_suffix = any(c.isalpha() for c in suffix)
        edge = "only" if not has_prefix and not has_suffix else "start" if not has_prefix else "end" if not has_suffix else "middle"
        elong.append((center / n, min(len(m.group(0)), 8), m.group(1).lower() in "aeiouy", edge, m.group(1).lower()))
    collapsed = _re.sub(r"([A-Za-z])\1{2,}", r"\1", lyric)
    return collapsed, elong


def apply_elongation_weights(weights, elong, phonemes):
    count = len(weights)
    if not count:
        return weights
    for frac, strength, is_vowel, edge, letter in elong:
        target = [i for i, phone in enumerate(phonemes)
                  if phone.split("/", 1)[-1].lower() != "sp"
                  and (phone.split("/", 1)[-1].lower() in VOWELS) == is_vowel]
        if is_vowel:
            hinted = [i for i in target if phonemes[i].split("/", 1)[-1].lower() in VOWEL_HINTS.get(letter, set())]
            if hinted:
                target = hinted
        if target:
            rank = int(round(frac * (len(target) - 1)))
            idx = target[0] if edge == "start" else target[-1] if edge == "end" else target[rank]
        else:
            idx = int(round(frac * max(0, count - 1)))
        idx = max(0, min(count - 1, idx))
        weights[idx] *= 1.0 + float(strength)
    return weights


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--vocoder", required=True)
    ap.add_argument("--emb", required=True)
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=64)
    ap.add_argument("--depth", type=float, default=0.5)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--transpose", type=int, default=0)
    ap.add_argument("--deess", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--vibrato", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--lp", type=int, default=7000)
    ap.add_argument("--octave", choices=["auto", "off"], default="auto")
    ap.add_argument("--g2p-lang", choices=["en", "it"], default="en")
    args = ap.parse_args()

    import onnxruntime as ort
    import sys as _sys

    def _dbg(msg):
        print("[dsdbg] " + msg, file=_sys.stderr, flush=True)

    def _run(stage, sess, out_names, feed):
        try:
            return sess.run(out_names, feed)
        except Exception as e:
            _dbg(f"FAIL {stage} :: {type(e).__name__}: {e}")
            raise

    # provider GPU (CUDA) con fallback CPU; carica cuDNN/cuBLAS da torch/lib
    import os as _os0
    try:
        import torch as _torch
        _tdir = _os0.path.join(_os0.path.dirname(_torch.__file__), "lib")
        if hasattr(_os0, "add_dll_directory") and _os0.path.isdir(_tdir):
            _os0.add_dll_directory(_tdir)
    except Exception:
        pass
    _avail = ort.get_available_providers()
    _PROVS = []
    if "CUDAExecutionProvider" in _avail:
        _PROVS.append(("CUDAExecutionProvider", {"device_id": 0}))
    _PROVS.append("CPUExecutionProvider")
    _dbg("PROVIDERS " + str([p[0] if isinstance(p, tuple) else p for p in _PROVS]))

    def _mk(path):
        # ottimizzazioni del grafo DISABILITATE: evita l'access violation di ORT 1.22
        so = ort.SessionOptions()
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        try:
            return ort.InferenceSession(str(path), so, providers=_PROVS)
        except Exception as e:
            _dbg(f"GPU non disponibile ({type(e).__name__}); CPU per {Path(path).name}")
            return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])

    md = Path(args.model)
    n2t = json.loads((md / "phonemes.json").read_text(encoding="utf-8"))
    langs = json.loads((md / "languages.json").read_text(encoding="utf-8"))
    lang_id = int(langs.get(args.lang, 1))
    score = json.loads(Path(args.inp).read_text(encoding="utf-8-sig"))
    bpm = float(score.get("bpm", 120.0))
    spb = 60.0 / max(1.0, bpm)
    notes = sorted(score.get("notes") or [], key=lambda n: float(n.get("start", 0.0)))
    if not notes:
        raise SystemExit("nessuna nota nello score")
    expr_mode = str(score.get("expr") or "light").strip().lower()
    expression_profiles = make_expression_profiles(notes, expr_mode, bpm)
    if args.octave == "auto":
        weighted = sorted((float(n.get("midi", 60.0)), max(0.05, float(n.get("len", 0.5)) * spb)) for n in notes)
        acc = 0.0
        half = sum(w for _, w in weighted) / 2.0
        median = weighted[-1][0]
        for midi, weight in weighted:
            acc += weight
            if acc >= half:
                median = midi
                break
        oct_shift = 0 if 57.0 <= median <= 76.0 else int(max(-24, min(24, 12 * round((66.0 - median) / 12.0))))
        if oct_shift:
            for n in notes:
                n["midi"] = float(n.get("midi", 60.0)) + oct_shift
    sr, hop, frame, ft = 44100, 512, 512 / 44100, 512 / 44100

    note_ph = []
    for n in notes:
        lyric = note_lyric(n)
        collapsed, elong = parse_elongation(lyric)
        raw_ph = n.get("ph")
        if isinstance(raw_ph, (list, tuple)) and len(raw_ph) > 0:
            ph = [str(p).strip() for p in raw_ph if str(p).strip()]
            ph = ["en/" + p if "/" not in p else p for p in ph]
        else:
            gp = g2p_it(collapsed or lyric) if args.g2p_lang == "it" else g2p(collapsed or lyric)
            for letter in reversed([run[4] for run in elong if run[3] == "start" and run[2]]):
                gp = (g2p_it(letter) if args.g2p_lang == "it" else g2p(letter)) + gp
            ph = ["en/" + p for p in gp]
        ph = [p if p in n2t else (p.split("/", 1)[-1] if p.split("/", 1)[-1] in n2t else "en/ah") for p in ph] or ["en/ah"]
        note_ph.append((ph, elong))

    MAX_TOK = 400
    segments, cur, cur_tok = [], [], 0
    for i, (ph, _e) in enumerate(note_ph):
        if cur and cur_tok + len(ph) > MAX_TOK:
            segments.append(cur); cur, cur_tok = [], 0
        cur.append(i); cur_tok += len(ph)
    if cur:
        segments.append(cur)
    _dbg(f"SEGMENTS {len(segments)} (budget {MAX_TOK} token/blocco, note {len(notes)})")

    steps = np.array(args.steps, np.int64)
    depth = np.array(args.depth, np.float32)
    emb = np.fromfile(args.emb, dtype=np.float32)

    ling = _mk(md / "dsdur" / "linguistic.onnx")
    dm = _mk(md / "dsdur" / "duration_lem_26v.dur.onnx")
    vs = _mk(md / "dsvariance" / "pitch_variance_lem_25.variance.onnx")
    ac = _mk(md / "acoustic_lem_25.onnx")
    vs2 = _mk(args.vocoder)

    def render_segment(seg_idx):
        tokens, langs_seq, word_div, word_dur, tok_midi = [], [], [], [], []
        note_midi, note_elong, note_f0, note_vel = [], [], [], []
        note_exprcurve, note_pitchcurve = [], []
        for ni in seg_idx:
            n = notes[ni]
            ph, elong = note_ph[ni]
            midi = float(n.get("midi", 60.0))
            dur = max(0.05, float(n.get("len", 0.5)) * spb)
            note_f0.append(n.get("f0")); note_elong.append(elong)
            profile = expression_profiles[ni] if ni < len(expression_profiles) else None
            note_exprcurve.append(profile["velocity"] if profile else None)
            note_pitchcurve.append(profile["pitch"] if profile else None)
            try:
                _v = n.get("vel", n.get("dyn", 1.0))
                _v = float(_v) if _v is not None else 1.0
            except Exception:
                _v = 1.0
            note_vel.append(min(1.0, max(0.25, _v)))
            wd_frames = max(1, int(round(dur / frame)))
            word_div.append(len(ph)); word_dur.append(wd_frames); note_midi.append(midi)
            for p in ph:
                tokens.append(n2t[p]); langs_seq.append(lang_id); tok_midi.append(int(round(midi)))

        tokens_a = np.array(tokens, np.int64)[None]
        langs_a = np.array(langs_seq, np.int64)[None]
        word_div_a = np.array(word_div, np.int64)[None]
        word_dur_a = np.array(word_dur, np.int64)[None]
        tok_midi_a = np.array(tok_midi, np.int64)[None]

        enc_d, xmasks_d = _run("linguistic(dur)", ling, ["encoder_out", "x_masks"],
                               {"tokens": tokens_a, "languages": langs_a,
                                "word_div": word_div_a, "word_dur": word_dur_a})
        spk_tok = np.tile(emb.reshape(1, 1, -1), (1, len(tokens), 1)).astype(np.float32)
        ph_dur_pred = _run("dur", dm, ["ph_dur_pred"], {
            "encoder_out": enc_d, "x_masks": xmasks_d,
            "ph_midi": tok_midi_a, "spk_embed": spk_tok})[0][0]
        ph_dur = []
        acc_tok = 0
        for ni, (cnt, wd) in enumerate(zip(word_div, word_dur)):
            seg = np.asarray(ph_dur_pred[acc_tok:acc_tok + cnt], np.float64)
            s = float(seg.sum())
            if s <= 1e-6:
                seg = np.ones(cnt); s = float(seg.sum())
            apply_elongation_weights(seg, note_elong[ni], note_ph[seg_idx[ni]][0])
            s = float(seg.sum()) or 1.0
            ints = [max(1, int(round(x * wd / s))) for x in seg]
            ints[-1] = max(1, ints[-1] + (wd - sum(ints)))
            ph_dur.extend(ints)
            acc_tok += cnt
        note_dur = [max(1, int(wd)) for wd in word_dur]
        if args.transpose:
            note_midi = [m + args.transpose for m in note_midi]

        tokens_p = np.array([SP] + list(tokens) + [SP], np.int64)[None]
        langs_p = np.array([0] + list(langs_seq) + [0], np.int64)[None]
        durations = np.array([HEAD] + list(ph_dur) + [TAIL], np.int64)[None]
        nf = int(durations.sum())
        assert tokens_p.shape[1] == durations.shape[1], "tokens_p vs durations mismatch"

        VIB_RATE, VIB_DEPTH, VIB_MIN = 5.5, 0.22, int(0.35 / ft)
        DEV_CLIP = 12.0
        body = int(sum(ph_dur))
        parts = []
        for ni, (m, d) in enumerate(zip(note_midi, note_dur)):
            seg = np.full(d, m, np.float64)
            vd = float(notes[ni].get("vd", 0.0)) if ni < len(notes) else 0.0
            vr = float(notes[ni].get("vr", 5.6)) if ni < len(notes) else 5.6
            vdl = float(notes[ni].get("vdl", 0.28)) if ni < len(notes) else 0.28
            vt = str(notes[ni].get("vt") or "sin") if ni < len(notes) else "sin"
            bend = float(notes[ni].get("bend", 0.0)) if ni < len(notes) else 0.0
            bend = bend / 100.0
            if d > 0:
                tt = np.arange(d) * ft
                seg = seg + bend * np.exp(-tt / 0.12)
            cp = note_f0[ni] if ni < len(note_f0) else None
            if cp:
                pts = sorted([(float(p[0]), float(p[1])) for p in cp if len(p) >= 2])
                if pts:
                    ts = np.array([p[0] for p in pts], np.float64)
                    ss = np.clip(np.array([p[1] for p in pts], np.float64), -DEV_CLIP, DEV_CLIP)
                    fr = np.linspace(0.0, 1.0, d) if d > 1 else np.zeros(1)
                    seg = seg + np.interp(fr, ts, ss)
            else:
                expr_pts = note_pitchcurve[ni] if ni < len(note_pitchcurve) else None
                if expr_pts:
                    ts = np.array([float(p[0]) for p in expr_pts], np.float64)
                    ss = np.array([float(p[1]) for p in expr_pts], np.float64)
                    fr = np.linspace(0.0, 1.0, d) if d > 1 else np.zeros(1)
                    seg = seg + np.interp(fr, ts, ss)
            if args.vibrato and d >= VIB_MIN:
                t = np.arange(d) * ft
                fade = np.clip((t - vdl) / 0.15, 0.0, 1.0)
                phase = 2.0 * np.pi * max(2.0, min(9.0, vr)) * np.maximum(0.0, t - vdl)
                if vt == "tri":
                    wave = 2.0 * np.abs(2.0 * (phase / (2.0 * np.pi) - np.floor(phase / (2.0 * np.pi) + 0.5))) - 1.0
                elif vt == "sq":
                    wave = np.where(np.sin(phase) >= 0.0, 1.0, -1.0)
                else:
                    wave = np.sin(phase)
                seg = seg + (max(0.0, min(100.0, vd)) / 100.0) * VIB_DEPTH * wave * fade
            parts.append(seg)
        f0_body = np.concatenate(parts)[:body] if parts else np.zeros(body, np.float64)
        if len(f0_body) < body:
            f0_body = np.concatenate([f0_body, np.full(body - len(f0_body), note_midi[-1], np.float64)])
        if body > 4:
            from scipy.signal import medfilt
            f0_body = medfilt(f0_body, kernel_size=5)
        k = max(1, int(0.030 / ft))
        if k > 1 and body > k:
            from scipy.ndimage import uniform_filter1d
            f0_body = uniform_filter1d(f0_body, size=k, mode="nearest")
        f0_midi = np.concatenate([
            np.full(HEAD, note_midi[0], np.float64),
            f0_body,
            np.full(TAIL, note_midi[-1], np.float64),
        ])[:nf]
        if len(f0_midi) < nf:
            f0_midi = np.concatenate([f0_midi, np.full(nf - len(f0_midi), note_midi[-1], np.float64)])
        f0_midi = f0_midi.astype(np.float32)
        f0_hz = midi_to_hz(f0_midi).astype(np.float32)[None]

        spk_frames = np.tile(emb.reshape(1, 1, -1), (1, nf, 1)).astype(np.float32)
        zeros = np.zeros((1, nf), np.float32)

        _vb = np.concatenate([np.full(d, v, np.float64) for v, d in zip(note_vel, note_dur)]) if note_dur else np.zeros(0)
        if len(_vb) < body:
            _vb = np.concatenate([_vb, np.full(body - len(_vb), note_vel[-1] if note_vel else 1.0)])
        _vb = _vb[:body]
        if expr_mode != "off":
            expr_parts = []
            for curve, duration in zip(note_exprcurve, note_dur):
                if curve:
                    pts = sorted((float(p[0]), float(p[1])) for p in curve if len(p) >= 2)
                    ts = np.array([p[0] for p in pts], np.float64)
                    values = np.clip(np.array([p[1] for p in pts], np.float64), 0.25, 1.0)
                    fr = np.linspace(0.0, 1.0, duration) if duration > 1 else np.zeros(1)
                    expr_parts.append(np.interp(fr, ts, values))
                else:
                    expr_parts.append(np.ones(duration, np.float64))
            expr_body = np.concatenate(expr_parts) if expr_parts else np.ones(0, np.float64)
            if len(expr_body) < body:
                expr_body = np.concatenate([expr_body, np.ones(body - len(expr_body), np.float64)])
            _vb = np.clip(_vb * expr_body[:body], 0.0, 1.0)
        velocity = np.concatenate([
            np.full(HEAD, note_vel[0] if note_vel else 1.0),
            _vb,
            np.full(TAIL, note_vel[-1] if note_vel else 1.0),
        ])[:nf]
        if len(velocity) < nf:
            velocity = np.concatenate([velocity, np.full(nf - len(velocity), note_vel[-1] if note_vel else 1.0)])
        velocity = velocity.astype(np.float32)[None]

        enc, xmasks = _run("linguistic(var)", ling, ["encoder_out", "x_masks"],
                           {"tokens": tokens_p, "languages": langs_p,
                            "word_div": np.array([1] * tokens_p.shape[1], np.int64)[None],
                            "word_dur": durations})
        # variance Lem: in ingresso voicing/tension (RETTA) -> predette
        voicing, tens = _run("variance", vs, ["voicing_pred", "tension_pred"], {
            "encoder_out": enc, "ph_dur": durations, "pitch": f0_midi[None],
            "voicing": zeros, "tension": zeros,
            "retake": np.ones((1, nf, 2), bool), "spk_embed": spk_frames, "steps": steps})
        mel = _run("acoustic", ac, ["mel"], {
            "tokens": tokens_p, "languages": langs_p, "durations": durations, "f0": f0_hz,
            "voicing": voicing, "tension": tens, "gender": zeros, "velocity": velocity,
            "spk_embed": spk_frames, "depth": depth, "steps": steps})[0]

        _T = int(mel.shape[1]); _VB = 300
        if _T > _VB:
            _ov = 8; _segs, _i = [], 0
            while _i < _T:
                _j = min(_T, _i + _VB); _a = max(0, _i - _ov)
                _ys = np.asarray(vs2.run(["waveform"], {"mel": mel[:, _a:_j], "f0": f0_hz[:, _a:_j]})[0][0], np.float32)
                _skip = (_i - _a) * hop; _take = (_j - _i) * hop
                _segs.append(_ys[_skip:_skip + _take]); _i = _j
            y = np.concatenate(_segs) if _segs else np.zeros(0, np.float32)
        else:
            y = np.asarray(vs2.run(["waveform"], {"mel": mel, "f0": f0_hz})[0][0], np.float32)
        cut = HEAD * hop
        if len(y) > cut + TAIL * hop:
            y = y[cut:len(y) - TAIL * hop]
        if args.deess:
            y = deess(y, sr, hop, f0_hz[0], HEAD)
        # anti-gracchio bilanciato: high-shelf + low-pass dolce
        try:
            import scipy.signal as _sg
            _sos_hp = _sg.butter(2, 6500.0 / (sr / 2.0), btype="highpass", output="sos")
            _hf = _sg.sosfiltfilt(_sos_hp, y).astype(np.float32)
            y = (y - 0.5 * _hf).astype(np.float32)
            _sos_lp = _sg.butter(2, min(9000.0, sr * 0.45) / (sr / 2.0), btype="lowpass", output="sos")
            y = _sg.sosfiltfilt(_sos_lp, y).astype(np.float32)
        except Exception:
            pass
        return y.astype(np.float32), nf, f0_midi

    import os as _os
    chunks, total_nf, all_f0 = [], 0, []
    for si, seg in enumerate(segments):
        _dbg(f"BLOCK {si + 1}/{len(segments)} note={len(seg)}")
        y_seg, nf, f0m = render_segment(seg)
        chunks.append(y_seg); total_nf += nf; all_f0.append(f0m)
    y = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    f0_midi_all = np.concatenate(all_f0) if all_f0 else np.zeros(1, np.float32)
    m = float(np.max(np.abs(y))) or 1.0
    y = (y * (0.7 / m)).astype(np.float32)
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(args.out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
    print(json.dumps({"ok": True, "wav": args.out, "seconds": round(len(y) / sr, 2),
                      "frames": total_nf, "blocks": len(segments),
                      "f0_midi_std": round(float(np.std(f0_midi_all)), 2),
                      "f0_hz_mean": round(float(np.mean(midi_to_hz(f0_midi_all))), 1)}))


if __name__ == "__main__":
    main()