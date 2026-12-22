"""
BlackBone Live - singing.py
Turns SPOKEN audio (a text-to-speech phrase) into SUNG audio that follows the melody, rhythm and dynamics of the
original singer. Pure numpy / scipy: no GPU and nothing extra to install. Used by song_translate.py.

  count_syllables(text, lang)     how many notes a line has
  track_f0(x, sr)                 melody of a voice: f0 (Hz), voiced mask, rms (5 ms frames)
  melody_fill(f0, voiced)         continuous melody (no holes), so every vowel gets a note
  build_warp(...)                 time map spoken -> sung: vowels stretch, consonants stay short
  pitch_marks / psola             re-pitch + re-time with TD-PSOLA
  sing_phrase(...)                all of the above in one call
"""
import math
import re

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import medfilt, resample_poly

SR = 48000
HOP_S = 0.005                      # analysis frame step (5 ms)
_H16 = 80                          # same step in samples at 16 kHz
_V = "aeiouyàáâãäåæèéêëìíîïòóôõöøœùúûüýÿąęőűıаеёиоуыэюя"
_CJK = r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"


# ------------------------------------------------------------------ syllables
def _word_syl(w, lang):
    w = w.lower()
    n = len(re.findall(f"[{_V}]+", w))
    if n > 1:
        if lang == "en":
            if w.endswith("e") and not w.endswith("le"): n -= 1
            elif w.endswith("es") and w[-3:-2] not in "sxzcgh": n -= 1
            elif w.endswith("ed") and w[-3:-2] not in "td": n -= 1
        elif lang == "fr":
            if w.endswith(("e", "es")) or w.endswith("ent"): n -= 1
    return max(1, n)


def count_syllables(text, lang="en"):
    """Approximate number of sung syllables (notes) in a line. Good enough to compare translations of the same line."""
    text = text or ""
    if lang in ("ar", "hi"):
        return max(1, round(len(re.sub(r"\s+", "", text)) / 2.5)) if text.strip() else 0
    n = 0
    for tok in re.findall(_CJK + r"|[^\W\d_]+(?:['’][^\W\d_]+)*", text):
        if re.fullmatch(_CJK, tok):
            n += 2 if (lang == "ja" and "\u3400" <= tok <= "\u9fff") else 1
        else:
            n += _word_syl(tok.replace("'", "").replace("’", ""), lang)
    return n


# ------------------------------------------------------------------ pitch tracking (YIN)
def _to16(x, sr):
    x = np.asarray(x, np.float32)
    if int(sr) == 16000:
        return x
    g = math.gcd(int(sr), 16000)
    return resample_poly(x, 16000 // g, int(sr) // g).astype(np.float32)


def track_f0(x, sr, fmin=70.0, fmax=1000.0, thr=0.18):
    """Returns dict(f0 Hz (0 = unvoiced), voiced bool, rms) with one value every 5 ms."""
    x16 = _to16(x, sr)
    W = 480                                        # 30 ms integration window
    tmax = int(16000 / fmin) + 2
    tmin = max(2, int(16000 / fmax))
    L = W + tmax
    pad = (W + 100) // 2                           # puts the frame centre close to i * 5 ms
    nf = len(x16) // _H16 + 1
    xp = np.pad(x16, (pad, L + _H16))
    F = xp[np.arange(nf)[:, None] * _H16 + np.arange(L)[None, :]]
    nfft = 1 << (L - 1).bit_length()
    A = np.fft.rfft(F[:, :W], nfft)
    B = np.fft.rfft(F, nfft)
    r = np.fft.irfft(np.conj(A) * B, nfft)[:, : tmax + 1]
    cs = np.concatenate([np.zeros((nf, 1), np.float32), np.cumsum(F.astype(np.float64) ** 2, axis=1)], 1)
    e0 = cs[:, W]
    et = cs[:, W: W + tmax + 1] - cs[:, : tmax + 1]
    d = e0[:, None] + et - 2 * r
    d[:, 0] = 0
    d = np.maximum(d, 0)
    run = np.cumsum(d[:, 1:], axis=1)
    dn = np.ones_like(d)
    dn[:, 1:] = d[:, 1:] * np.arange(1, tmax + 1) / np.maximum(run, 1e-9)
    sub = dn[:, tmin: tmax + 1]
    below = sub < thr
    tau = np.where(below.any(1), below.argmax(1), sub.argmin(1)) + tmin
    for i in range(nf):                            # slide down to the bottom of the dip
        t = tau[i]
        while t + 1 <= tmax and dn[i, t + 1] < dn[i, t]:
            t += 1
        tau[i] = t
    rows = np.arange(nf)
    t0 = np.clip(tau, 1, tmax - 1)
    a, b, c = dn[rows, t0 - 1], dn[rows, t0], dn[rows, t0 + 1]
    den = a - 2 * b + c
    off = np.where(np.abs(den) > 1e-9, 0.5 * (a - c) / np.where(den == 0, 1, den), 0.0)
    tf = t0 + np.clip(off, -1, 1)
    conf = dn[rows, t0]
    rms = np.sqrt(np.mean(F[:, :W].astype(np.float64) ** 2, axis=1)).astype(np.float32)
    floor = max(1e-4, 0.03 * float(np.percentile(rms, 95)))
    voiced = (conf < thr + 0.08) & (rms > floor)
    f0 = np.where(voiced, 16000.0 / tf, 0.0)
    f0, voiced = _clean(f0, voiced)
    return dict(f0=f0.astype(np.float32), voiced=voiced, rms=rms)


def _clean(f0, voiced):
    """Removes octave jumps and isolated outliers."""
    v = np.where(voiced & (f0 > 0))[0]
    if len(v) < 5:
        return f0, voiced
    st = 12 * np.log2(f0[v] / 55.0)
    med = medfilt(st, 7)
    dev = st - med
    st2 = st.copy()
    drop = np.zeros(len(v), bool)
    for i in np.where(np.abs(dev) > 5.0)[0]:
        k = round((med[i] - st[i]) / 12)
        if k != 0 and abs(st[i] + 12 * k - med[i]) < 2.5:
            st2[i] = st[i] + 12 * k
        else:
            drop[i] = True
    f0 = f0.copy(); voiced = voiced.copy()
    f0[v] = 55.0 * 2 ** (st2 / 12)
    f0[v[drop]] = 0.0
    voiced[v[drop]] = False
    return f0, voiced


def melody_fill(f0, voiced, short_gap=24):
    """A melody with no holes: short gaps are interpolated (in semitones), long gaps hold the last note. None if there is no melody."""
    v = voiced & (f0 > 0)
    if v.sum() < 5:
        return None
    st = np.where(v, 12 * np.log2(np.maximum(f0, 1.0) / 55.0), np.nan)
    idx = np.where(v)[0]
    out = np.interp(np.arange(len(f0)), idx, st[idx])           # linear everywhere...
    gaps = np.diff(idx)
    for g in np.where(gaps > short_gap)[0]:                      # ...except long gaps: hold the note before the gap
        out[idx[g] + 1: idx[g + 1]] = st[idx[g]]
    return 55.0 * 2 ** (out / 12)


# ------------------------------------------------------------------ time alignment
def voiced_runs(mask, min_len, fill_gap):
    m = np.asarray(mask, bool).copy()
    d = np.diff(np.concatenate([[0], m.view(np.int8), [0]]))
    st, en = np.where(d == 1)[0], np.where(d == -1)[0]
    runs = [[int(a), int(b)] for a, b in zip(st, en)]
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] <= fill_gap:
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return [(a, b) for a, b in merged if b - a >= min_len]



def note_runs(f0, voiced, min_len=6, fill_gap=6, split_st=1.0):
    """Notes of a sung line: voiced stretches, split again where the pitch moves to a new note (legato singing has no pauses)."""
    out = []
    for a, b in voiced_runs(voiced, 3, fill_gap):
        ok = f0[a:b] > 0
        idx = np.where(ok)[0]
        if len(idx) < 8:
            out.append((a, b)); continue
        st = 12 * np.log2(np.maximum(f0[a:b], 1.0) / 55.0)
        st = medfilt(np.interp(np.arange(b - a), idx, st[idx]), 5)
        start, center, cand = 0, float(np.median(st[:4])), None
        for i in range(len(st)):
            if abs(st[i] - center) >= split_st:
                if cand is None: cand = i
                elif i - cand >= 4:                                  # the new pitch lasted: a new note began at 'cand'
                    if cand - start >= 3: out.append((a + start, a + cand))
                    start, center, cand = cand, float(np.median(st[cand:i + 1])), None
            else:
                cand = None; center = 0.9 * center + 0.1 * st[i]    # slow follow: vibrato and slides do not split notes
        out.append((a + start, b))
    return [(x, y) for x, y in out if y - x >= min_len]


def stabilize(mel, f0, voiced, vib=0.6, glide=6):
    """Steadier melody: every note is held on its own centre pitch (small tracking errors disappear), notes are joined by a
    short glide, and only a part of the natural vibrato / drift inside the note is kept."""
    st = 12 * np.log2(np.maximum(mel, 1.0) / 55.0)
    slow = uniform_filter1d(medfilt(st, 5), 9, mode="nearest")
    notes = note_runs(f0, voiced)
    if not notes:
        return (55.0 * 2 ** (slow / 12)).astype(np.float32)
    ctr = np.full(len(st), np.nan)
    for a, b in notes:
        ctr[a:b] = np.median(st[a:b])
    ok = np.where(~np.isnan(ctr))[0]
    nearest = ok[np.abs(np.arange(len(st))[:, None] - ok[None, :]).argmin(1)] if len(ok) * len(st) < 4_000_000 else ok[np.clip(np.searchsorted(ok, np.arange(len(st))), 0, len(ok) - 1)]
    ctr = ctr[nearest]
    dev = np.clip(slow - ctr, -1.5, 1.5)
    out = uniform_filter1d(ctr, glide, mode="nearest") + vib * dev
    return (55.0 * 2 ** (out / 12)).astype(np.float32)


def _merge_to(runs, k):
    runs = list(runs)
    while len(runs) > k > 0:
        cost = [(runs[i + 1][0] - runs[i][1]) + 0.3 * min(runs[i][1] - runs[i][0], runs[i + 1][1] - runs[i + 1][0])
                for i in range(len(runs) - 1)]
        i = int(np.argmin(cost))
        runs[i:i + 2] = [(runs[i][0], runs[i + 1][1])]
    return runs


def build_warp(sp_voiced, ref_voiced, out_frames, sp_frames, ref_f0=None):
    """For every OUTPUT frame, which frame of the SPOKEN audio plays there (float, monotonic) + a mask of frames to keep silent.
    Vowels (voiced stretches of the speech) are paired with the notes of the original singing and take the extra time.
    Consonants between them are NEVER stretched: they are played at natural speed right after / right before the vowels,
    and the rest of the gap is silence. That is what keeps the words understandable."""
    a = voiced_runs(sp_voiced, 3, 8)
    b = note_runs(ref_f0, ref_voiced) if ref_f0 is not None else voiced_runs(ref_voiced, 5, 16)
    k = min(len(a), len(b))
    a, b = (_merge_to(a, k), _merge_to(b, k)) if k else ([], [])
    xs, ys = [0.0], [0.0]
    mute = np.zeros(out_frames, bool)

    def add(o, s):
        if o > xs[-1] and s >= ys[-1]:
            xs.append(float(o)); ys.append(float(s))

    def gap(o_from, s_from, o_to, s_to):
        go, gs = o_to - o_from, s_to - s_from
        if gs >= 2 and go > 1.3 * gs and go - gs > 4:            # the singer waits longer than the speaker: consonants keep their speed
            h = gs / 2.0                                         # first half = closing consonants, second half = opening consonants
            add(o_from + h, s_from + h)
            add(o_to - (gs - h), s_from + h)                    # flat: nothing plays here
            mute[int(o_from + h): int(np.ceil(o_to - (gs - h)))] = True
        add(o_to, s_to)

    po, ps = 0.0, 0.0
    for (s0, s1), (o0, o1) in zip(a, b):
        gap(po, ps, o0, s0)
        add(o1, s1); po, ps = max(po, float(o1)), max(ps, float(s1))
    gap(po, ps, float(out_frames), float(sp_frames))
    if xs[-1] < out_frames:
        xs.append(float(out_frames)); ys.append(max(ys[-1], float(sp_frames)))
    return np.interp(np.arange(out_frames), xs, ys), mute



# ------------------------------------------------------------------ syllable-based alignment (v2)
def syllable_spans(rms, voiced, n_expected=None):
    """Syllables of a SPOKEN line: [(start, nuc_start, nuc_end, end)] in 5 ms frames. The vowel (nucleus) is the loud voiced part,
    the rest of the syllable are its consonants (onset before the vowel, coda after it). Syllables follow each other with no holes.
    n_expected (from the text) keeps only that many of the most prominent energy peaks, so one vowel is not cut in two."""
    from scipy.signal import find_peaks
    n = len(rms)
    if n < 12:
        return []
    db = 20.0 * np.log10(np.asarray(rms, np.float64) + 1e-5)
    sm = uniform_filter1d(db, 5, mode="nearest")
    act = np.asarray(rms) > max(1e-4, 0.03 * float(np.max(rms)))
    ix = np.where(act)[0]
    if len(ix) < 6:
        return []
    t0, t1 = int(ix[0]), int(ix[-1]) + 1
    vd = uniform_filter1d(np.asarray(voiced, np.float32), 5, mode="nearest") > 0.3
    pk, pr = find_peaks(sm, distance=8, prominence=0.5)
    keep = [(p, q) for p, q in zip(pk, pr["prominences"]) if vd[p] and t0 <= p < t1]
    if not keep:
        return []
    if n_expected and len(keep) > n_expected:
        keep = sorted(keep, key=lambda pq: -pq[1])[:int(n_expected)]
    elif not n_expected:
        keep = [pq for pq in keep if pq[1] >= 2.5] or keep[:1]
    peaks = sorted(int(p) for p, _ in keep)
    cut = [t0]
    for a, b in zip(peaks[:-1], peaks[1:]):
        cut.append(a + int(np.argmin(sm[a:b + 1])))
    cut.append(t1)
    out = []
    for i, p in enumerate(peaks):
        s, e = cut[i], cut[i + 1]
        thr = sm[p] - 9.0
        l = p
        while l - 1 >= s and sm[l - 1] >= thr and vd[l - 1]:
            l -= 1
        r = p
        while r + 1 < e and sm[r + 1] >= thr and vd[r + 1]:
            r += 1
        n0, n1 = l, r + 1
        while n1 - n0 < 3 and (n0 > s or n1 < e):
            if n0 > s: n0 -= 1
            if n1 - n0 < 3 and n1 < e: n1 += 1
        out.append((int(s), int(n0), int(n1), int(e)))
    return out


def plan_slots(sy, notes):
    """Time slot (out frames) for the vowel of every syllable: one note per syllable; if the singer has more notes than there are
    syllables, the vowel covers several notes (melisma); if there are fewer notes, several syllables share a note."""
    S, M = len(sy), len(notes)
    if S == M:
        return [(float(a), float(b)) for a, b in notes]
    if S < M:
        return [(float(a), float(b)) for a, b in _merge_to(notes, S)]
    tot = np.array([max(1, e - s) for s, _, _, e in sy], np.float64)
    cen = (np.cumsum(tot) - tot / 2) / tot.sum()
    L = np.array([max(1, b - a) for a, b in notes], np.float64)
    cuts = np.cumsum(L) / L.sum()
    out, st = [], 0
    for j, (a, b) in enumerate(notes):
        en = S if j == M - 1 else int(np.clip(np.sum(cen <= cuts[j]), st + 1, S - (M - 1 - j)))
        w = tot[st:en]; cs = np.concatenate([[0.0], np.cumsum(w)]) / w.sum()
        for k in range(en - st):
            out.append((a + (b - a) * cs[k], a + (b - a) * cs[k + 1]))
        st = en
    return out


def build_warp_syl(sy, slots, out_frames, min_cons=0.6):
    """Time map for every OUTPUT frame -> frame of the spoken audio + mask of frames to keep silent.
    Like a real singer: the VOWEL of each syllable starts exactly on its note and lasts as long as the note;
    the consonants stay at (almost) natural speed: onset consonants just BEFORE the note, coda consonants just after it.
    Where two syllables are too close, consonants may shrink to 60 %, and only then the vowels give up time."""
    S = len(sy)
    on = [float(n0 - s) for s, n0, _, _ in sy]
    co = [float(e - n1) for _, _, n1, e in sy]
    nu = [float(n1 - n0) for _, n0, n1, _ in sy]
    b = [float(s0) for s0, _ in slots]; c = [float(s1) for _, s1 in slots]
    mn = [max(3.0, 0.4 * x) for x in nu]
    for i in range(S):
        c[i] = max(c[i], b[i] + mn[i])
    ol, cl = on[:], co[:]
    if b[0] < ol[0]:
        ol[0] = max(b[0], min_cons * on[0])
        if b[0] < ol[0]:
            b[0] = ol[0]; c[0] = max(c[0], b[0] + mn[0])
    for i in range(S - 1):
        gap = (b[i + 1] - ol[i + 1]) - (c[i] + cl[i])
        if gap >= 0:
            continue
        need = -gap; C = cl[i] + ol[i + 1]
        if C > 0:                                           # 1) consonants shrink (down to 60 %)
            rec = min(need, (1 - min_cons) * C); f = 1 - rec / C
            cl[i] *= f; ol[i + 1] *= f; need -= rec
        if need > 1e-6:                                     # 2) vowels give up time (never below 40 % of natural)
            ri = max(0.0, (c[i] - b[i]) - mn[i]); rn = max(0.0, (c[i + 1] - b[i + 1]) - mn[i + 1])
            tn = min(rn, need / 2); ti = min(ri, need - tn); tn = min(rn, need - ti)
            c[i] -= ti; b[i + 1] += tn; need -= ti + tn
        if need > 1e-6:                                     # 3) last resort: consonants shrink further, then the next syllable starts later
            C = cl[i] + ol[i + 1]
            if C > 0:
                rec = min(need, 0.75 * C); f = 1 - rec / C
                cl[i] *= f; ol[i + 1] *= f; need -= rec
            if need > 1e-6:
                b[i + 1] += need; c[i + 1] = max(c[i + 1], b[i + 1] + mn[i + 1])
    end = c[-1] + cl[-1]
    k = 1.0
    if end > out_frames:                                    # the whole line is longer than the original one: squeeze it evenly
        k = out_frames / end
    xs, ys = [0.0], [float(sy[0][0])]
    mute = np.zeros(out_frames, bool)

    def add(o, s):
        o = o * k
        if o <= xs[-1]: o = xs[-1] + 1e-3
        xs.append(float(o)); ys.append(max(float(s), ys[-1]))

    prev_end = 0.0
    for i, (s, n0, n1, e) in enumerate(sy):
        a = b[i] - ol[i]; d = c[i] + cl[i]
        if a * k > prev_end * k + 1e-6:
            mute[int(prev_end * k): int(np.ceil(a * k))] = True
        nl, ol_ = float(n1 - n0), float(c[i] - b[i])
        add(a, s); add(b[i], n0)
        if ol_ > 1.25 * nl and nl >= 6:                         # held vowel: its onset and offset glides keep their natural speed,
            la = 0.28 * nl                                       # only the steady middle is stretched (no smeared formant transitions)
            add(b[i] + la, n0 + la); add(c[i] - la, n1 - la)
        add(c[i], n1); add(d, e)
        prev_end = d
    if prev_end * k < out_frames:
        mute[int(prev_end * k):] = True
    if xs[-1] < out_frames:
        xs.append(float(out_frames)); ys.append(ys[-1])
    return np.interp(np.arange(out_frames), xs, ys), mute


# ------------------------------------------------------------------ PSOLA
def pitch_marks(x, sr, f0, voiced):
    """Pitch marks (sample positions) of a voice. Voiced stretches get one mark per period; the rest a mark every 6 ms."""
    n = len(x)
    y = x if float(np.sum(x.astype(np.float64) ** 3)) >= 0 else -x
    fr = sr * HOP_S
    unv = int(0.006 * sr)
    marks, pers, vf = [], [], []
    p = 0.0
    nF = len(f0)
    while p < n:
        fi = min(int(p / fr), nF - 1)
        if voiced[fi] and f0[fi] > 0:
            T = sr / float(f0[fi])
            if vf and vf[-1]:
                c = marks[-1] + T
                lo, hi = int(c - 0.3 * T), int(c + 0.3 * T) + 1
            else:
                lo, hi = int(p), int(p + T) + 1
            lo, hi = max(lo, 0), min(hi, n)
            if hi <= lo:
                break
            m = lo + int(np.argmax(y[lo:hi]))
            if marks and m <= marks[-1]:
                m = marks[-1] + max(1, int(T * 0.7))
            marks.append(m); pers.append(T); vf.append(True)
        else:
            m = 0 if not marks else marks[-1] + unv
            if marks and m >= n:
                break
            marks.append(m); pers.append(float(unv)); vf.append(False)
        p = float(marks[-1]) + (1 if len(marks) == 1 and marks[-1] == 0 else 0)
    return np.asarray(marks), np.asarray(pers), np.asarray(vf, bool)


def psola(x, sr, marks, pers, vf, f0_tgt, map_in, n_out, mute=None):
    """x: speech. f0_tgt[k] / map_in[k]: target pitch (Hz) and spoken-audio frame for output frame k (5 ms steps)."""
    if len(marks) < 2:
        return np.zeros(n_out, np.float32)
    P = int(np.max(pers) * 1.3) + 16
    xp = np.pad(x.astype(np.float32), (P, P))
    out = np.zeros(n_out + 2 * P, np.float32)
    fr = sr * HOP_S
    nF = len(f0_tgt)
    wins = {}
    rng = np.random.default_rng(7)
    ts = 0.0
    while ts < n_out:
        k = min(int(ts / fr), nF - 1)
        a = map_in[k] * fr
        j = int(np.searchsorted(marks, a))
        if j >= len(marks): j = len(marks) - 1
        if j > 0 and abs(marks[j - 1] - a) <= abs(marks[j] - a): j -= 1
        if not vf[j]:                                  # consonants / breath: random neighbour + jittered spacing, so no 'buzz' at 1/period Hz
            j = int(np.clip(j + rng.integers(-1, 2), 0, len(marks) - 1))
        m = int(marks[j]); Ta = max(8, int(round(pers[j])))
        Ts = sr / float(f0_tgt[k]) if vf[j] else float(Ta) * float(rng.uniform(0.7, 1.3))
        w = wins.get(Ta)
        if w is None:
            w = wins[Ta] = np.hanning(2 * Ta + 1).astype(np.float32)
        seg = xp[P + m - Ta: P + m + Ta + 1]
        if len(seg) == len(w):
            g = float(np.clip(Ts / Ta, 0.4, 2.5)) if vf[j] else 1.0
            c = int(round(ts))
            out[P + c - Ta: P + c + Ta + 1] += seg * w * g
        ts += Ts
    out = out[P: P + n_out]
    if mute is not None and mute.any():
        g = uniform_filter1d((~mute).astype(np.float32), 3, mode="nearest")
        out = out * np.interp(np.arange(n_out), np.arange(len(g)) * fr, g).astype(np.float32)
    return out


def _have_world():
    try:
        import pyworld  # noqa: F401
        return True
    except Exception:
        return False


def world_sing(x, sr, warp, tgt, mute, n_out, sp_f0=None, sp_voiced=None):
    """Cleaner than PSOLA: WORLD vocoder. Timbre (formants) and consonants of the speech stay as they are, only pitch and timing change.
    sp_f0 / sp_voiced: the other pitch tracker (YIN) of the same speech; it fills the holes WORLD leaves inside vowels
    (a hole = noisy, crackling vowel once it is stretched)."""
    import pyworld as pw
    x = np.ascontiguousarray(x, np.float64)
    f0, tt = pw.dio(x, sr, f0_floor=60.0, f0_ceil=500.0, frame_period=5.0)
    f0 = pw.stonemask(x, f0, tt, sr)
    if sp_f0 is not None and sp_voiced is not None:
        m = min(len(f0), len(sp_f0))
        yf = np.zeros(len(f0)); yv = np.zeros(len(f0), bool)
        yf[:m] = sp_f0[:m]; yv[:m] = np.asarray(sp_voiced[:m], bool)
        f0 = np.where(yv & (f0 <= 0) & (yf > 0), yf, f0)
    sp = pw.cheaptrick(x, f0, tt, sr)
    ap = pw.d4c(x, f0, tt, sr)
    N = len(f0)
    u = np.clip(warp[:len(tgt)], 0, N - 1)
    i0 = np.floor(u).astype(int); i1 = np.minimum(i0 + 1, N - 1); fr = (u - i0)[:, None]
    lsp = np.log(np.maximum(sp, 1e-16))
    sp_o = np.exp((1 - fr) * lsp[i0] + fr * lsp[i1])
    ap_o = np.clip((1 - fr) * ap[i0] + fr * ap[i1], 0.001, 0.999)
    near = np.clip(np.round(u).astype(int), 0, N - 1)
    voiced = f0[near] > 0
    ap_o[voiced] = np.clip(ap_o[voiced] * 0.85, 0.001, 0.999)       # a sung vowel is a bit less breathy than a spoken one
    f0_o = np.where(voiced, np.asarray(tgt[:len(u)], np.float64), 0.0)
    g = uniform_filter1d((~mute[:len(u)]).astype(np.float64), 3, mode="nearest")
    sp_o = sp_o * (g ** 2)[:, None]
    y = pw.synthesize(np.ascontiguousarray(f0_o, np.float64), np.ascontiguousarray(sp_o, np.float64), np.ascontiguousarray(ap_o, np.float64), sr, 5.0)
    y = _resample(np.asarray(y, np.float32), sr, SR)
    y = y[:n_out] if len(y) >= n_out else np.pad(y, (0, n_out - len(y)))
    return y, voiced


# ------------------------------------------------------------------ "clear" renderer (v3): consonants copied, vowels re-pitched
def local_voicing(x, sr, f0, voiced, nuc=None):
    """Soft voicing strength (0..1) per 5 ms frame, measured on ONE pitch period around the frame (YIN looks at 30 ms and smears
    the edges of a vowel into the neighbouring consonants). 1 = clean periodic vowel, 0 = noise / burst / silence.
    nuc: frames that are known vowel nuclei: they are never treated as noise."""
    nF = len(f0)
    out = np.zeros(nF, np.float32)
    fr = sr * HOP_S
    xx = np.asarray(x, np.float64)
    n = len(xx)
    for i in np.where(voiced & (f0 > 0))[0]:
        T = int(round(sr / float(f0[i])))
        c = int(i * fr)
        a0, a1, b1 = c - T // 2, c + T // 2, c + T // 2 + T
        if a0 < 0 or b1 > n or T < 8:
            out[i] = 0.5
            continue
        a, b = xx[a0:a1], xx[a1:a1 + len(xx[a0:a1])]
        den = math.sqrt(float(np.dot(a, a) * np.dot(b, b))) + 1e-12
        out[i] = float(np.clip((float(np.dot(a, b)) / den - 0.30) / 0.30, 0.0, 1.0))
    out = np.maximum(out, np.minimum(np.roll(out, 1), np.roll(out, -1)))      # one-frame dropouts inside a vowel are not noise
    if nuc is not None:
        m = min(len(nuc), nF)
        out[:m] = np.where(nuc[:m] & voiced[:m], 1.0, out[:m])
    return out.astype(np.float32)


def clear_sing(x, sr, f0s, voiced_s, nuc, warp, tgt, mute, n_out):
    """Sung version of the spoken phrase x (mono, sr).
    - consonants, bursts, breaths: copied from the speech sample by sample (20 ms Hann grains at 50 % overlap = an exact copy when
      the time map runs at natural speed), so the words keep every detail they have;
    - vowels: TD-PSOLA on real pitch periods, moved to the melody; a held vowel walks back and forth over neighbouring periods
      instead of freezing one of them (no buzz); the two layers cross-fade on a 5 ms-per-frame voicing strength.
    Returns (audio at sr, voicing strength per 5 ms output frame)."""
    fr = sr * HOP_S
    nF = len(tgt)
    nS = len(f0s)
    x = np.asarray(x, np.float32)
    wv_src = local_voicing(x, sr, f0s, voiced_s, nuc)
    u = np.clip(np.asarray(warp[:nF], np.float64), 0, nS - 1)
    i0 = np.floor(u).astype(int); i1 = np.minimum(i0 + 1, nS - 1)
    wv = np.maximum(wv_src[i0], wv_src[i1]).astype(np.float32)               # frame-resolution output weight
    keep = ~np.asarray(mute[:nF], bool)
    # ---- unvoiced layer
    N = int(0.02 * sr) // 2 * 2; H = N // 2
    xp = np.pad(x, (N, N + int(sr * 0.1)))
    ng = n_out // H + 2
    oc = np.arange(ng) * H
    kk = np.clip(oc / fr, 0, nF - 1.001)
    k0 = np.floor(kk).astype(int)
    src = ((1 - (kk - k0)) * u[k0] + (kk - k0) * u[np.minimum(k0 + 1, nF - 1)]) * fr
    s0 = np.round(src).astype(int) - H
    idx = np.clip(s0[:, None] + np.arange(N)[None, :], -N, len(x) + N - 1) + N
    G = xp[idx] * np.hanning(N + 1)[:-1].astype(np.float32)[None, :]
    lay_u = np.zeros(n_out + 2 * N, np.float32)
    pos = oc - H + N
    np.add.at(lay_u, pos[:, None] + np.arange(N)[None, :], G)
    lay_u = lay_u[N:N + n_out]
    # ---- voiced layer
    marks, pers, vf = pitch_marks(x, sr, f0s, wv_src > 0.35)
    lay_v = np.zeros(n_out, np.float32)
    if vf.any():
        P = int(np.max(pers) * 1.3) + 16
        xq = np.pad(x, (P, P))
        outv = np.zeros(n_out + 2 * P, np.float32)
        vidx = np.where(vf)[0]
        wins = {}
        ts, last_j, last_a = 0.0, -1, -1e9
        rng = np.random.default_rng(11)
        while ts < n_out:
            k = min(int(ts / fr), nF - 1)
            Ts = sr / float(max(tgt[k], 40.0))
            if wv[k] > 0.02:
                a = u[k] * fr
                q = int(np.searchsorted(marks[vidx], a))
                q = min(max(q, 0), len(vidx) - 1)
                if q > 0 and abs(marks[vidx[q - 1]] - a) <= abs(marks[vidx[q]] - a): q -= 1
                j = int(vidx[q])
                if last_j >= 0 and abs(a - last_a) < 0.6 * pers[j]:      # the source barely moves (held vowel): use a random neighbouring period
                    jn = j + int(rng.integers(-1, 2))                    # (no fixed cycle, so no sub-harmonic buzz, and no frozen period)
                    if 0 <= jn < len(marks) and vf[jn] and abs(marks[jn] - marks[j]) < 1.6 * pers[j]: j = jn
                last_j, last_a = j, a
                m = int(marks[j]); Ta = max(8, int(round(pers[j])))
                w = wins.get(Ta)
                if w is None:
                    w = wins[Ta] = np.hanning(2 * Ta + 1).astype(np.float32)
                seg = xq[P + m - Ta: P + m + Ta + 1]
                if len(seg) == len(w):
                    g = float(np.clip(Ts / Ta, 0.4, 2.5))
                    c = int(round(ts))
                    outv[P + c - Ta: P + c + Ta + 1] += seg * w * g
            ts += Ts
        lay_v = outv[P:P + n_out]
    # ---- mix: sample-resolution cross-fade
    t = np.arange(n_out) / fr
    W = np.interp(t, np.arange(nF), wv).astype(np.float32)
    K = np.interp(t, np.arange(nF), uniform_filter1d(keep.astype(np.float32), 3, mode="nearest")).astype(np.float32)
    y = (lay_v * W + lay_u * (1.0 - W)) * K
    return y.astype(np.float32), wv


# ------------------------------------------------------------------ helpers
def frame_rms(x, sr, n_frames):
    fr = int(sr * HOP_S); win = int(sr * 0.02)
    xp = np.pad(np.asarray(x, np.float64), (win // 2, win + fr))
    cs = np.concatenate([[0.0], np.cumsum(xp * xp)])
    i0 = np.arange(n_frames) * fr
    return np.sqrt((cs[np.minimum(i0 + win, len(cs) - 1)] - cs[i0]) / win + 1e-12).astype(np.float32)


def _resample(x, sr_from, sr_to):
    x = np.asarray(x, np.float32)
    if sr_from == sr_to: return x
    g = math.gcd(int(sr_from), int(sr_to))
    return resample_poly(x, int(sr_to) // g, int(sr_from) // g).astype(np.float32)


def sing_phrase(speech, sr_sp, ref, sr_ref, transpose=0.0, voice_center=None, follow=0.5, fit_octave=True, octave=None, engine="auto", n_syl=None, align="syl"):
    """speech: mono spoken phrase (the translation). ref: mono ORIGINAL vocal of the same phrase (melody + rhythm to follow).
    Returns (mono float32 at 48 kHz, same length as ref, info dict). engine: 'auto' (WORLD if installed, else PSOLA) | 'world' | 'psola'."""
    sp = _resample(speech, sr_sp, SR)
    rf = _resample(ref, sr_ref, SR)
    n_out = len(rf)
    ts_ = track_f0(sp, SR, fmax=500.0)
    tr_ = track_f0(rf, SR)
    nfo = int(n_out / (SR * HOP_S)) + 1
    f0r = tr_["f0"][:nfo]; vr = tr_["voiced"][:nfo]
    if len(f0r) < nfo:
        f0r = np.pad(f0r, (0, nfo - len(f0r))); vr = np.pad(vr, (0, nfo - len(vr)))
    spk = ts_["f0"][ts_["voiced"]]
    spk_med = float(np.median(spk)) if len(spk) else 140.0
    mel = melody_fill(f0r, vr)
    info = dict(spk_hz=round(spk_med), voiced_ref=int(vr.sum()), octave=0)
    if mel is None:                                               # no melody to follow (spoken / whispered): sing on one note
        tgt = np.full(nfo, spk_med * 1.1, np.float32)
    else:
        mel = stabilize(mel, f0r, vr)
        ref_med = float(np.median(f0r[vr]))
        center = float(voice_center) if voice_center else spk_med * 1.2      # smallest shift = fewest artifacts
        octv = int(round(math.log2(center / ref_med))) if fit_octave else 0
        if octave is not None and fit_octave:                          # keep the register chosen for the song, unless this line would leave the range
            if 80.0 <= ref_med * 2.0 ** octave <= 800.0: octv = int(octave)
        tgt = np.clip(mel * 2.0 ** (octv + transpose / 12.0), 60.0, 1000.0).astype(np.float32)
        info["octave"] = octv
    nsp = len(ts_["f0"])
    warp = mute = None
    nuc = np.zeros(nsp, bool)
    if align == "syl":                                            # syllable by syllable: vowel on the note, consonants at natural speed
        try:
            sy = syllable_spans(frame_rms(sp, SR, nsp), ts_["voiced"], n_syl)
            nt = note_runs(f0r, vr)
            if sy and nt:
                warp, mute = build_warp_syl(sy, plan_slots(sy, nt), nfo)
                for _s, _n0, _n1, _e in sy: nuc[_n0:_n1] = True
                info["align"] = f"syl {len(sy)}/{len(nt)}"
        except Exception as e:
            info["align_error"] = f"{type(e).__name__}: {e}"[:100]; warp = None
    if warp is None:
        warp, mute = build_warp(ts_["voiced"], vr, nfo, nsp, f0r); info["align"] = "runs"
    out, vo, info["engine"] = None, None, "clear"
    if engine == "world" and _have_world():                       # optional, only when asked for (it smooths consonants)
        try:
            out, vo = world_sing(_resample(speech, sr_sp, 24000), 24000, warp, tgt, mute, n_out, ts_["f0"], ts_["voiced"]); info["engine"] = "world"
        except Exception as e:
            info["world_error"] = f"{type(e).__name__}: {e}"[:100]; out = None
    if out is None and engine != "legacy":
        out, wv = clear_sing(sp, SR, ts_["f0"], ts_["voiced"], nuc, warp, tgt, mute, n_out)
        vo = wv > 0.5
    if out is None:
        info["engine"] = "psola"
        marks, pers, vf = pitch_marks(sp, SR, ts_["f0"], ts_["voiced"])
        out = psola(sp, SR, marks, pers, vf, tgt, warp, n_out, mute)
        vo = ts_["voiced"][np.clip(np.round(warp).astype(int), 0, nsp - 1)]
    if follow > 0 and np.max(np.abs(out)) > 1e-5:                  # dynamics of the original singer, on the vowels only (consonants stay as they are)
        er = frame_rms(rf, SR, nfo); eo = frame_rms(out, SR, nfo)
        g = np.clip((er + 1e-4) / (eo + 1e-4), 0.25, 4.0) ** follow
        g = medfilt(g, 9).astype(np.float32)
        g = uniform_filter1d(np.where(vo[:nfo], g, 1.0).astype(np.float32), 5, mode="nearest")
        out = out * np.interp(np.arange(n_out), np.arange(nfo) * SR * HOP_S, g).astype(np.float32)
    f = int(0.012 * SR)
    if n_out > 2 * f:
        out[:f] *= np.linspace(0, 1, f, dtype=np.float32); out[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
    return np.nan_to_num(out).astype(np.float32), info
