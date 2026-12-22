"""Runner ONNX DiffSinger Chiaki (inglese).

g2p_en (ARPAbet) -> durata -> linguistic/variance -> acoustic -> vocoder.
Le curve PIT, il vibrato e le dinamiche di frase vengono applicati come
condizionamento al modello; il limiter anti-crackle resta un passaggio finale.
"""
import argparse
import json
import wave
from pathlib import Path

import numpy as np
from ds_expression import make_expression_profiles

VOWELS = {"aa", "ae", "ah", "ao", "aw", "ax", "ay", "eh", "er", "ey", "ih", "iy", "ow", "oy", "uh", "uw"}
VOWEL_HINTS = {"a": {"aa", "ah", "ae", "ao"}, "e": {"eh", "ey", "iy"},
               "i": {"ih", "iy"}, "o": {"ow", "ao", "aa", "ah"},
               "u": {"uw", "uh"}, "y": {"iy", "ih"}}
SP = 2      # token di silenzio (phonemes.json "SP": 2)
HEAD = 8    # frame di silenzio a inizio (OpenUtau headFrames)
TAIL = 8    # frame di silenzio a fine (OpenUtau tailFrames)

_G2P = None


def g2p(word):
    """ARPAbet via g2p_en (cmudict + fallback neurale per parole OOV)."""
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


# g2p italiano approssimato -> ARPAbet (set fonemi inglese di Chiaki).
# Si usa come fallback per la lingua 'it' al posto del fallback neurale inglese
# (che "sminchiava" le parole italiane tipo "e fa" -> "fau/fai").
_IT_VOW = {"a": "aa", "e": "eh", "i": "iy", "o": "ow", "u": "uw"}


def g2p_it(word):
    w = word.lower().strip()
    if not w:
        return ["ah"]
    ph, i, n = [], 0, len(w)
    while i < n:
        c = w[i]
        nx = w[i + 1] if i + 1 < n else ""
        if c in _IT_VOW:
            # dittonghi semplici: "ie"->ie, "uo"->wo, etc. (approssimato)
            if c == "i" and nx in _IT_VOW:
                ph.append("iy"); i += 1; continue
            if c == "u" and nx in _IT_VOW:
                ph.append("w"); i += 1; continue
            ph.append(_IT_VOW[c]); i += 1; continue
        if c == "c" and nx in "ei":
            ph.append("ch"); i += 1; continue
        if c == "c":
            ph.append("k"); i += 1; continue
        if c == "g" and nx in "ei":
            ph.append("jh"); i += 1; continue
        if c == "g":
            ph.append("g"); i += 1; continue
        if c == "h":
            i += 1; continue  # h muta in italiano
        if c == "s":
            if nx == "c" and i + 2 < n and w[i + 2] in "ei":
                ph.append("sh"); i += 2; continue
            ph.append("s"); i += 1; continue
        if c == "z":
            ph.append("z"); i += 1; continue
        if c == "r":
            ph.append("r"); i += 1; continue
        if c == "l":
            ph.append("l"); i += 1; continue
        if c == "m":
            ph.append("m"); i += 1; continue
        if c == "n":
            ph.append("n"); i += 1; continue
        if c == "p":
            ph.append("p"); i += 1; continue
        if c == "b":
            ph.append("b"); i += 1; continue
        if c == "t":
            ph.append("t"); i += 1; continue
        if c == "d":
            ph.append("d"); i += 1; continue
        if c == "f":
            ph.append("f"); i += 1; continue
        if c == "v":
            ph.append("v"); i += 1; continue
        if c == "q":
            ph.append("k"); i += 1; continue
        i += 1
    return ph or ["ah"]


def midi_to_hz(midi):
    return 440.0 * (2.0 ** ((np.asarray(midi, np.float64) - 69.0) / 12.0))


def portamento_f0(note_midi, note_dur, total, ft):
    """f0 per frame dalla nota (nessun vibrato), con portamento di 30 ms ai confini."""
    f = np.empty(total, np.float64)
    acc = 0
    for m, d in zip(note_midi, note_dur):
        L = int(d)
        f[acc:acc + L] = m
        acc += L
    if acc < total:
        f[acc:] = note_midi[-1] if note_midi else 60.0
    k = max(1, int(0.030 / ft))
    if k > 1 and total > k:
        f = np.convolve(f, np.ones(k) / k, mode="same")
    return f.astype(np.float32)


def deess(y, sr, hop, f0_hz, head, f_lo=200.0, f_hi=430.0, fc=5500.0, max_db=-9.0):
    """De-esser adattivo time-domain: y_out = y - (1-g)*highpass(y).
    g=1 (identità esatta) dove f0<=f_lo; g=g_min dove f0>=f_hi. Melodia invariata."""
    import scipy.signal as sg
    f0 = np.asarray(f0_hz, np.float64)
    n = len(y)
    frames = head + (np.arange(n) // hop)
    frames = np.clip(frames, 0, len(f0) - 1)
    f0s = f0[frames]
    h = np.clip((f0s - f_lo) / max(1.0, (f_hi - f_lo)), 0.0, 1.0)
    g_min = 10.0 ** (max_db / 20.0)
    g = 1.0 + h * (g_min - 1.0)  # per-sample, 1=low, g_min=high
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
    """Collassa lettere ripetute per il G2P e conserva posizione, forza e classe."""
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
    # lingua del g2p (it = g2p italiano approssimato, en = g2p_en/cmudict)
    ap.add_argument("--g2p-lang", default="en")
    ap.add_argument("--transpose", type=int, default=0)
    ap.add_argument("--deess", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--vibrato", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--lp", type=int, default=7000)
    ap.add_argument("--align", default="")
    ap.add_argument("--auto-intonation", action=argparse.BooleanOptionalAction, default=False)
    ap.add_argument("--anticrackle", action=argparse.BooleanOptionalAction, default=False)
    ap.add_argument("--octave", choices=["auto", "off"], default="auto")
    # portamento: tempo di scivolamento del pitch tra una nota e l'altra (ms).
    # 0 = nessuno (salto netto). Default 90 ms come Portamento di VOCALOID.
    ap.add_argument("--port", type=float, default=90.0)
    args = ap.parse_args()

    import onnxruntime as ort

    import sys as _sys
    def _dbg(msg):
        print("[dsdbg] " + msg, file=_sys.stderr, flush=True)
    def _run(stage, sess, out_names, feed):
        try:
            _dbg(f"RUN {stage} in=" + ", ".join(f"{k}:{tuple(np.shape(v))}" for k, v in feed.items()))
            return sess.run(out_names, feed)
        except Exception as e:
            _dbg(f"FAIL {stage} :: {type(e).__name__}: {e}")
            raise

    # --- provider GPU (CUDA) con fallback CPU; carica cuDNN/cuBLAS da torch/lib ---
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
    _dbg("PROVIDERS " + str([p[0] if isinstance(p, tuple) else p for p in _PROVS]) + " avail=" + str(_avail))
    def _mk(path):
        try:
            return ort.InferenceSession(str(path), providers=_PROVS)
        except Exception as e:
            _dbg(f"GPU non disponibile ({type(e).__name__}); uso CPU per {Path(path).name}")
            return ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])

    md = Path(args.model)
    raw = json.loads((md / "files" / "phonemes.json").read_text(encoding="utf-8"))
    n2t = {k: int(v) for k, v in raw.items() if isinstance(v, int)}
    langs = json.loads((md / "files" / "languages.json").read_text(encoding="utf-8"))
    lang_id = int(langs.get(args.lang, 3))

    # --- depth: rispetta max_depth del config (come OpenUtau: depth=min(depth,maxDepth)) ---
    # un depth oltre il max_depth del modello = diffusione non convergente = artefatti
    max_depth = None
    try:
        import yaml as _yaml
        _cfg = _yaml.safe_load((md / "dsconfig.yaml").read_text(encoding="utf-8"))
        if isinstance(_cfg, dict) and _cfg.get("max_depth") is not None:
            max_depth = float(_cfg["max_depth"])
    except Exception:
        max_depth = None
    if max_depth is not None and args.depth > max_depth:
        _dbg(f"depth {args.depth} > max_depth {max_depth}: limito a {max_depth}")
        args.depth = max_depth

    score = json.loads(Path(args.inp).read_text(encoding="utf-8-sig"))
    bpm = float(score.get("bpm") or 120)
    spb = 60.0 / bpm
    notes = sorted(score.get("notes") or [], key=lambda n: float(n.get("start", 0.0)))
    if not notes:
        raise SystemExit("Nessuna nota")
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

    sr, hop = 44100, 512
    frame = hop / sr
    ft = frame

    # --- allineamento forzato (opzionale): durate reali dall'audio ---
    align_words = None
    if args.align and Path(args.align).is_file():
        try:
            ad = json.loads(Path(args.align).read_text(encoding="utf-8"))
            if ad.get("ok"):
                align_words = ad.get("words") or []
        except Exception:
            align_words = None

    # --- fonemi per nota (g2p_en) precalcolati una sola volta ---
    # (necessari sia per lo split in blocchi sia per il render)
    note_ph = []  # lista di (phonemes, elong)
    for n in notes:
        lyric = note_lyric(n)
        collapsed, elong = parse_elongation(lyric)
        raw_ph = n.get("ph")
        if isinstance(raw_ph, (list, tuple)) and len(raw_ph) > 0:
            # fonemi espliciti per nota (lock): sovrascrivono il g2p
            ph = [str(p).strip() for p in raw_ph if str(p).strip()]
            ph = ["en/" + p if "/" not in p else p for p in ph]
        else:
            _gp = g2p_it(collapsed or lyric) if args.g2p_lang == "it" else g2p(collapsed or lyric)
            for letter in reversed([run[4] for run in elong if run[3] == "start" and run[2]]):
                _gp = (g2p_it(letter) if args.g2p_lang == "it" else g2p(letter)) + _gp
            ph = ["en/" + p for p in _gp]
        ph = [p if p in n2t else (p.split("/", 1)[-1] if p.split("/", 1)[-1] in n2t else "en/ah") for p in ph] or ["en/ah"]
        note_ph.append((ph, elong))

    # --- split in blocchi al confine nota: evita sequenze > MAX_TOK che rompono
    #     l'Expand dell'attenzione O(T^2) negli encoder (es. canzone intera) ---
    MAX_TOK = 400
    segments, cur, cur_tok = [], [], 0
    for i, (ph, _e) in enumerate(note_ph):
        if cur and cur_tok + len(ph) > MAX_TOK:
            segments.append(cur); cur, cur_tok = [], 0
        cur.append(i); cur_tok += len(ph)
    if cur:
        segments.append(cur)
    _dbg(f"SEGMENTS {len(segments)} (budget {MAX_TOK} token/blocco, note totali {len(notes)})")

    steps = np.array(args.steps, np.int64)
    depth = np.array(args.depth, np.float32)
    emb = np.fromfile(args.emb, dtype=np.float32)

    # sessioni ONNX create UNA volta, riusate per tutti i blocchi
    ld = _mk(md / "files" / "linguistic-dur.onnx")
    dm = _mk(md / "files" / "dur.onnx")
    lv = _mk(md / "files" / "linguistic-variance.onnx")
    varp = md / "files" / "variance.onnx"
    vs = _mk(varp) if varp.is_file() else None
    ac = _mk(md / "files" / "acoustic.onnx")
    vs2 = _mk(args.vocoder)

    def render_segment(seg_idx):
        """Renderizza un blocco di note -> (audio float32 post-vocoder SP-trimmed, nf, f0_midi)."""
        tokens, langs_seq, word_div, word_dur, tok_midi = [], [], [], [], []
        note_midi, align_char, note_elong, note_f0, note_vel = [], [], [], [], []
        note_bre, note_bri, note_cv, note_port = [], [], [], []
        note_vd, note_vr, note_vdl, note_vt, note_bend = [], [], [], [], []
        note_dyncurve, note_brecurve, note_gen, note_style = [], [], [], []
        note_exprcurve, note_pitchcurve = [], []
        note_briCurve = []
        for ni in seg_idx:
            n = notes[ni]
            ph, elong = note_ph[ni]
            ph = list(ph)
            midi = float(n.get("midi", 60.0))
            midi = max(36.0, min(84.0, midi))
            dur = max(0.05, float(n.get("len", 0.5)) * spb)
            gap = 0.0
            if ni + 1 < len(notes):
                next_n = notes[ni + 1]
                next_start = float(next_n.get("start", 0.0)) * spb
                end = float(n.get("start", 0.0)) * spb + dur
                gap = max(0.0, next_start - end)
            if gap > 0.03 and "SP" in n2t:
                ph = ph + ["SP"]
            # gate: allunga/accorcia la durata reale del suono rispetto alla griglia
            # (VOCALOID "allunga il suono dove vuoi"). 1.0 = durata griglia; >1 = più lungo.
            try:
                _gate = n.get("gate"); _gate = float(_gate) if _gate is not None else 1.0
            except Exception:
                _gate = 1.0
            dur = max(0.05, dur * max(0.25, min(3.0, _gate)))
            # nStyle: staccato accorcia, legato allunga leggermente (l'accent e' gestito nel f0)
            _style0 = n.get("style")
            if _style0 == "staccato":
                dur = max(0.05, dur * 0.6)
            elif _style0 == "legato":
                dur = max(0.05, dur * 1.08)
            note_f0.append(n.get("f0")); note_elong.append(elong)
            try:
                _vd = float(n.get("vd", 0.0)); _vd = max(0.0, min(100.0, _vd))
            except Exception:
                _vd = 0.0
            try:
                _vr = float(n.get("vr", 5.6)); _vr = max(2.0, min(9.0, _vr))
            except Exception:
                _vr = 5.6
            try:
                _vdl = float(n.get("vdl", 0.28)); _vdl = max(0.0, min(1.5, _vdl))
            except Exception:
                _vdl = 0.28
            note_vd.append(_vd); note_vr.append(_vr); note_vdl.append(_vdl)
            note_vt.append(str(n.get("vt") or "sin"))
            try:
                _bend = float(n.get("bend", 0.0)); _bend = max(-200.0, min(200.0, _bend)) / 100.0
            except Exception:
                _bend = 0.0
            note_bend.append(_bend)
            # velocita' espressiva per nota (0..1): usa "vel" o la dinamica audio "dyn"
            try:
                _v = n.get("vel", n.get("dyn", 1.0))
                _v = float(_v) if _v is not None else 1.0
            except Exception:
                _v = 1.0
            note_vel.append(min(1.0, max(0.25, _v)))
            # CC per nota: BRE breathiness (0..1), BRI brightness (-1..1), CV consonant velocity (0..1)
            try:
                _bre = n.get("bre"); _bre = float(_bre) if _bre is not None else None
            except Exception:
                _bre = None
            try:
                _bri = n.get("bri"); _bri = float(_bri) if _bri is not None else 0.0
            except Exception:
                _bri = 0.0
            try:
                _cv = n.get("cv"); _cv = float(_cv) if _cv is not None else None
            except Exception:
                _cv = None
            note_bre.append(_bre); note_bri.append(max(-1.0, min(1.0, _bri))); note_cv.append(_cv)
            # portamento per nota (ms): override "port" della nota, altrimenti default globale
            try:
                _port = n.get("port"); _port = float(_port) if _port is not None else None
            except Exception:
                _port = None
            note_port.append(_port)
            # curve continue per nota (VOCALOID CC): DYN dinamica, BRE breathiness
            note_dyncurve.append(n.get("dynCurve")); note_brecurve.append(n.get("breCurve"))
            # gender per nota (-1..1) e stile attacco (nStyle)
            try:
                _gen = n.get("gen"); _gen = float(_gen) if _gen is not None else None
            except Exception:
                _gen = None
            note_gen.append(_gen); note_style.append(n.get("style"))
            profile = expression_profiles[ni] if ni < len(expression_profiles) else None
            note_exprcurve.append(profile["velocity"] if profile else None)
            note_pitchcurve.append(profile["pitch"] if profile else None)
            note_briCurve.append(n.get("briCurve"))
            if align_words and ni < len(align_words):
                aw = align_words[ni]
                wd_frames = max(1, int(round((float(aw["end"]) - float(aw["start"]) + gap) / frame)))
                align_char.append([max(1e-3, float(c["end"]) - float(c["start"])) for c in aw.get("chars") or []])
            else:
                wd_frames = max(1, int(round((dur + gap) / frame)))
                align_char.append(None)
            word_div.append(len(ph)); word_dur.append(wd_frames); note_midi.append(midi)
            for p in ph:
                tokens.append(n2t[p]); langs_seq.append(lang_id); tok_midi.append(int(round(midi)))

        tokens_a = np.array(tokens, np.int64)[None]
        langs_a = np.array(langs_seq, np.int64)[None]
        word_div_a = np.array(word_div, np.int64)[None]
        word_dur_a = np.array(word_dur, np.int64)[None]
        tok_midi_a = np.array(tok_midi, np.int64)[None]

        # modello di durata (vincolato al budget di frame di ogni nota)
        enc_d, xmasks_d = _run("linguistic-dur", ld, ["encoder_out", "x_masks"],
                               {"tokens": tokens_a, "languages": langs_a,
                                "word_div": word_div_a, "word_dur": word_dur_a})
        spk_tok = np.tile(emb.reshape(1, 1, -1), (1, len(tokens), 1)).astype(np.float32)
        ph_dur_pred = _run("dur", dm, ["ph_dur_pred"], {
            "encoder_out": enc_d, "x_masks": xmasks_d,
            "ph_midi": tok_midi_a, "spk_embed": spk_tok})[0][0]
        ph_dur = []
        acc_tok = 0
        for ni, (cnt, wd) in enumerate(zip(word_div, word_dur)):
            cds = align_char[ni] if align_char else None
            if cds:
                seg = np.asarray(cds, np.float64)
                if seg.size != cnt:
                    seg = np.resize(seg, cnt)
                s = float(seg.sum())
                if s <= 1e-6:
                    seg = np.ones(cnt); s = float(seg.sum())
            else:
                seg = np.asarray(ph_dur_pred[acc_tok:acc_tok + cnt], np.float64)
                s = float(seg.sum())
                if s <= 1e-6:
                    seg = np.ones(cnt); s = float(seg.sum())
            apply_elongation_weights(seg, note_elong[ni], note_ph[seg_idx[ni]][0])
            # consonant velocity: allunga/accorcia il primo fonema (attacco consonantico)
            if ni < len(note_cv) and note_cv[ni] is not None and cnt > 0:
                seg[0] *= (0.5 + float(note_cv[ni]))
            s = float(seg.sum()) or 1.0
            ints = [max(1, int(round(x * wd / s))) for x in seg]
            ints[-1] = max(1, ints[-1] + (wd - sum(ints)))
            ph_dur.extend(ints)
            acc_tok += cnt
        note_dur = [max(1, int(wd)) for wd in word_dur]
        if args.transpose:
            note_midi = [m + args.transpose for m in note_midi]

        # padding SP head/tail come OpenUtau (1 token SP per lato)
        tokens_p = np.array([SP] + list(tokens) + [SP], np.int64)[None]
        langs_p = np.array([0] + list(langs_seq) + [0], np.int64)[None]
        durations = np.array([HEAD] + list(ph_dur) + [TAIL], np.int64)[None]
        nf = int(durations.sum())
        assert tokens_p.shape[1] == durations.shape[1], "tokens_p vs durations mismatch"

        # f0: curva di pitch con portamento + vibrato sulle note lunghe
        VIB_RATE, VIB_DEPTH, VIB_MIN = 5.5, 0.22, int(0.35 / ft)
        DEV_CLIP = 12.0  # allineato al range della curva PIT nell'editor (+-12 semitoni)
        body = int(sum(ph_dur))
        parts = []
        prev_end = None  # pitch (midi) a fine nota precedente, per il portamento
        for ni, (m, d) in enumerate(zip(note_midi, note_dur)):
            seg = np.full(d, m, np.float64)
            cp = note_f0[ni] if ni < len(note_f0) else None
            has_curve = False
            if cp:
                pts = sorted([(float(p[0]), float(p[1])) for p in cp if len(p) >= 2])
                if pts:
                    ts = np.array([p[0] for p in pts], np.float64)
                    ss = np.clip(np.array([p[1] for p in pts], np.float64), -DEV_CLIP, DEV_CLIP)
                    fr = np.linspace(0.0, 1.0, d) if d > 1 else np.zeros(1)
                    seg = seg + np.interp(fr, ts, ss)
                    has_curve = True
            else:
                # Mantieni il PIT esplicito; aggiungi fraseggio soltanto alle note piatte.
                expr_pts = note_pitchcurve[ni] if ni < len(note_pitchcurve) else None
                if expr_pts:
                    ts = np.array([float(p[0]) for p in expr_pts], np.float64)
                    ss = np.array([float(p[1]) for p in expr_pts], np.float64)
                    fr = np.linspace(0.0, 1.0, d) if d > 1 else np.zeros(1)
                    seg = seg + np.interp(fr, ts, ss)
                elif args.auto_intonation:
                    # Optional automatic contour when expression is disabled.
                    fr = np.linspace(0.0, 1.0, d) if d > 1 else np.zeros(1)
                    tt = np.arange(d) * ft
                    scoop = -0.25 * np.exp(-tt / 0.04)
                    arch = 0.15 * np.sin(np.pi * fr)
                    decl = -0.10 * (fr - 0.5)
                    seg = seg + scoop + arch + decl
            # portamento: scivola dal pitch finale della nota precedente al pitch
            # iniziale di questa nota sui primi pf frame (smoothstep). Si applica solo
            # alle note piatte (senza curva f0 esplicita): le note con curva mantengono
            # le proprie transizioni. 0 = salto netto.
            if ni > 0 and prev_end is not None and d > 0 and not has_curve:
                _pm = note_port[ni] if ni < len(note_port) and note_port[ni] is not None else args.port
                pf = int(max(0.0, float(_pm)) / 1000.0 / ft)
                if pf > 0:
                    pf = min(pf, d)
                    w = np.linspace(0.0, 1.0, pf)
                    w = w * w * (3.0 - 2.0 * w)  # smoothstep
                    seg[:pf] = prev_end * (1.0 - w) + seg[:pf] * w
            # nStyle accent: lieve scoop d'attacco (calo ~0.4 st che risale in ~60 ms)
            if ni < len(note_style) and note_style[ni] == "accent" and d > 0:
                _tt = np.arange(d) * ft
                seg = seg - 0.4 * np.exp(-_tt / 0.06)
            # scoop iniziale configurato nella nota (cent in UI -> semitoni)
            if ni < len(note_bend) and d > 0:
                _tt = np.arange(d) * ft
                seg = seg + note_bend[ni] * np.exp(-_tt / 0.12)
            clean_end = float(seg[-1]) if d > 0 else m
            if args.vibrato and d >= VIB_MIN:
                t = np.arange(d) * ft
                delay = note_vdl[ni] if ni < len(note_vdl) else 0.28
                fade = np.clip((t - delay) / 0.15, 0.0, 1.0)
                vib_depth = (note_vd[ni] / 100.0) * VIB_DEPTH if ni < len(note_vd) else VIB_DEPTH
                rate = note_vr[ni] if ni < len(note_vr) else VIB_RATE
                phase = 2.0 * np.pi * rate * np.maximum(0.0, t - delay)
                shape = str(note_vt[ni] if ni < len(note_vt) else "sin")
                if shape == "tri":
                    wave = 2.0 * np.abs(2.0 * (phase / (2.0 * np.pi) - np.floor(phase / (2.0 * np.pi) + 0.5))) - 1.0
                elif shape == "sq":
                    wave = np.where(np.sin(phase) >= 0.0, 1.0, -1.0)
                else:
                    wave = np.sin(phase)
                seg = seg + vib_depth * wave * fade
            parts.append(seg)
            prev_end = clean_end
        f0_body = np.concatenate(parts)[:body] if parts else np.zeros(body, np.float64)
        if len(f0_body) < body:
            f0_body = np.concatenate([f0_body, np.full(body - len(f0_body), note_midi[-1], np.float64)])
        # stabilizza: mediana (rimuove spike/ottave). Il portamento e' gia' applicato
        # per-confine nota; il filtro uniforme globale 30 ms si usa solo senza portamento.
        if body > 4:
            from scipy.signal import medfilt
            f0_body = medfilt(f0_body, kernel_size=5)
        if args.port <= 0:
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

        # espande una curva per-nota ([[frac,val],...]) in frame; fallback allo scalare
        def _expand(note_curves, note_scalars, default, lo, hi):
            out = []
            for i, d in enumerate(note_dur):
                cv = note_curves[i] if i < len(note_curves) else None
                pts = sorted([(float(p[0]), float(p[1])) for p in (cv or []) if len(p) >= 2])
                if pts:
                    ts = np.array([p[0] for p in pts], np.float64)
                    ss = np.clip(np.array([p[1] for p in pts], np.float64), lo, hi)
                    fr = np.linspace(0.0, 1.0, d) if d > 1 else np.zeros(1)
                    out.append(np.interp(fr, ts, ss))
                else:
                    sc = note_scalars[i] if i < len(note_scalars) else None
                    out.append(np.full(d, sc if sc is not None else default, np.float64))
            return np.concatenate(out) if out else np.zeros(0, np.float64)

        def _pad_body(arr, default):
            arr = np.asarray(arr, np.float64)[:body]
            if len(arr) < body:
                arr = np.concatenate([arr, np.full(body - len(arr), default, np.float64)])
            return arr

        def _with_headtail(body_arr, head_val, tail_val):
            v = np.concatenate([np.full(HEAD, head_val, np.float64), body_arr,
                                np.full(TAIL, tail_val, np.float64)])[:nf]
            if len(v) < nf:
                v = np.concatenate([v, np.full(nf - len(v), tail_val, np.float64)])
            return v.astype(np.float32)[None]

        # velocity per frame: dinamica (DYN) come curva continua, fallback vel scalare
        _vdef = note_vel[-1] if note_vel else 1.0
        _vb = _pad_body(_expand(note_dyncurve, note_vel, 1.0, 0.0, 1.0), _vdef)
        if expr_mode != "off":
            _expr = _pad_body(_expand(note_exprcurve, [None] * len(note_dur), 1.0, 0.25, 1.0), 1.0)
            _vb = np.clip(_vb * _expr, 0.0, 1.0)
        velocity = _with_headtail(_vb, note_vel[0] if note_vel else 1.0, _vdef)

        enc, xmasks = _run("linguistic-variance", lv, ["encoder_out", "x_masks"],
                           {"tokens": tokens_p, "languages": langs_p, "ph_dur": durations})
        breath = zeros; tens = zeros
        if vs is not None:
            breath, tens = _run("variance", vs, ["breathiness_pred", "tension_pred"], {
                "encoder_out": enc, "ph_dur": durations, "pitch": f0_midi[None],
                "breathiness": zeros, "tension": zeros,
                "retake": np.ones((1, nf, 2), bool), "spk_embed": spk_frames, "steps": steps})
        # BRE: breathiness (CC) come curva continua → offset per-frame sul predetto
        if any(b is not None for b in note_bre) or any(note_brecurve):
            _bb = _pad_body(_expand(note_brecurve, note_bre, 0.0, 0.0, 1.0), 0.0) - 0.5
            _bre_curve = np.concatenate([np.zeros(HEAD), _bb, np.zeros(TAIL)])[:nf]
            breath = (np.asarray(breath, np.float64) + _bre_curve[None] * 2.0).astype(np.float32)
        # gender per nota (CC): default 0 come OpenUtau
        _gdef = note_gen[-1] if note_gen and note_gen[-1] is not None else 0.0
        _gb = _pad_body(_expand([None] * len(note_dur), note_gen, 0.0, -1.0, 1.0), _gdef)
        gender = _with_headtail(_gb, note_gen[0] if note_gen and note_gen[0] is not None else 0.0, _gdef)
        mel = _run("acoustic", ac, ["mel"], {
            "tokens": tokens_p, "languages": langs_p, "durations": durations, "f0": f0_hz,
            "tension": tens, "breathiness": breath, "gender": gender, "velocity": velocity,
            "spk_embed": spk_frames, "depth": depth, "steps": steps})[0]

        # vocoder: chunking SOLO per render molto lunghi (le frasi normali girano
        # intere = pulite). Per i lunghi, overlap di contesto ampio (64 frame) per
        # dare storia al vocoder ed evitare artefatti ai confini.
        _T = int(mel.shape[1]); _VB = 4000
        if _T > _VB:
            _ov = 64; _segs, _i = [], 0
            while _i < _T:
                _j = min(_T, _i + _VB); _a = max(0, _i - _ov)
                _ys = np.asarray(vs2.run(["waveform"], {"mel": mel[:, _a:_j], "f0": f0_hz[:, _a:_j]})[0][0], np.float32)
                _skip = (_i - _a) * hop
                _segs.append(_ys[_skip:_skip + (_j - _i) * hop]); _i = _j
            y = np.concatenate(_segs) if _segs else np.zeros(0, np.float32)
        else:
            y = np.asarray(vs2.run(["waveform"], {"mel": mel, "f0": f0_hz})[0][0], np.float32)
        # taglia il silenzio SP di head/tail
        cut = HEAD * hop
        if len(y) > cut + TAIL * hop:
            y = y[cut:len(y) - TAIL * hop]
        # BRI: brightness per nota (CC) → high-shelf time-varying (gain = bri * highpass)
        if any(abs(b) > 1e-3 for b in note_bri) or any(note_briCurve):
            try:
                import scipy.signal as _sgb
                _fb = max(3000.0, min(8000.0, sr * 0.4))
                _sosb = _sgb.butter(2, _fb / (sr / 2.0), btype="highpass", output="sos")
                _hfb = _sgb.sosfiltfilt(_sosb, y).astype(np.float32)
                _cb = []
                for i, d in enumerate(note_dur):
                    ns = d * hop
                    cv = note_briCurve[i] if i < len(note_briCurve) else None
                    pts = sorted([(float(p[0]), float(p[1])) for p in (cv or []) if len(p) >= 2])
                    if pts:
                        ts = np.array([p[0] for p in pts], np.float64)
                        ss = np.clip(np.array([p[1] for p in pts], np.float64), -1.0, 1.0)
                        fr = np.linspace(0.0, 1.0, ns) if ns > 1 else np.zeros(1)
                        _cb.append(np.interp(fr, ts, ss))
                    else:
                        b = note_bri[i] if i < len(note_bri) and note_bri[i] is not None else 0.0
                        _cb.append(np.full(ns, b, np.float64))
                _cb = np.concatenate(_cb) if _cb else np.zeros(0)
                _cb = np.concatenate([np.zeros(HEAD * hop), _cb, np.zeros(TAIL * hop)])[:len(y)]
                if len(_cb) < len(y):
                    _cb = np.concatenate([_cb, np.zeros(len(y) - len(_cb))])
                y = (y + _cb * _hfb * 0.6).astype(np.float32)
            except Exception:
                pass
        if args.deess and args.anticrackle:
            y = deess(y, sr, hop, f0_hz[0], HEAD)
        # --- anti-gracchio BILANCIATO: high-shelf (invece di low-pass a muro) ---
        # toglie una frazione dell'HF sopra fc (banda del gracchio) mantenendo corpo e
        # brillantezza; poi un low-pass dolce a 9 kHz elimina solo il fischio ultra-acuto.
        if args.anticrackle:
            try:
                import scipy.signal as _sg
                fc = 6500.0
                _sos_hp = _sg.butter(2, fc / (sr / 2.0), btype="highpass", output="sos")
                _hf = _sg.sosfiltfilt(_sos_hp, y).astype(np.float32)
                y = (y - 0.5 * _hf).astype(np.float32)  # high-shelf ~ -6 dB sopra fc
                _sos_lp = _sg.butter(2, min(float(args.lp), sr * 0.45) / (sr / 2.0), btype="lowpass", output="sos")
                y = _sg.sosfiltfilt(_sos_lp, y).astype(np.float32)
            except Exception:
                pass
        return y.astype(np.float32), nf, f0_midi

    # --- render di tutti i blocchi + concatenazione (normalizzazione globale) ---
    import os as _os
    chunks, total_nf = [], 0
    all_f0 = []
    for si, seg in enumerate(segments):
        _dbg(f"BLOCK {si + 1}/{len(segments)} note={len(seg)}")
        y_seg, nf, f0m = render_segment(seg)
        chunks.append(y_seg); total_nf += nf; all_f0.append(f0m)
    y = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    f0_midi_all = np.concatenate(all_f0) if all_f0 else np.zeros(1, np.float32)
    if _os.environ.get("DS_DUMP"):
        np.save(_os.environ["DS_DUMP"] + "_raw.npy", y)
        np.save(_os.environ["DS_DUMP"] + "_midi.npy", f0_midi_all)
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