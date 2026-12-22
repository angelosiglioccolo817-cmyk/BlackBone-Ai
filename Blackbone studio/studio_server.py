"""
BlackBone Studio - server di analisi audio (locale).

Fa tre cose quando importi un audio:
  1. Demucs separa voce / basso / batteria / altro
  2. torchcrepe (o pYIN) estrae le note di voce, melodia e basso, la batteria viene divisa in kick/snare/hat
  3. "altro" (chitarre, piano, synth) -> note con Basic Pitch se installato, altrimenti accordi

Avvio:   python studio_server.py          (apre da solo il browser, porta 47821)
Serve anche index.html, quindi basta aprire quell'indirizzo.
Indipendente da BlackBone AI: 'Avvia Studio.cmd' crea un ambiente tutto suo (.venv-studio) con Demucs e le librerie.
"""
import os, sys, re, json, time, uuid, shutil, subprocess, tempfile, threading, traceback
from pathlib import Path

import numpy as np
import librosa
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

HERE = Path(__file__).resolve().parent
PORT = int(os.environ.get("STUDIO_PORT", "47821"))   # porta tutta sua: non va in conflitto con BlackBone AI
SR = 22050
FAKE = os.environ.get("STUDIO_FAKE_SEPARATE") == "1"   # solo per test senza Demucs

app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
JOBS = {}


# ───────────────────────── utilita ─────────────────────────
def set_job(jid, **kw):
    JOBS[jid].update(kw)


def hz_to_midi(f):
    return 69 + 12 * np.log2(f / 440.0)


# ───────────────────────── pitch tracking (qualita) ─────────────────────────
CREPE = {"ok": None, "dev": "cpu"}


def _crepe_available():
    if CREPE["ok"] is None:
        try:
            import torch, torchcrepe  # noqa: F401
            CREPE["dev"] = "cuda" if torch.cuda.is_available() else "cpu"
            CREPE["ok"] = True
            print(f"Pitch tracker: torchcrepe su {CREPE['dev'].upper()}")
        except Exception as e:
            print("torchcrepe non disponibile, uso pYIN (meno preciso):", e)
            CREPE["ok"] = False
    return CREPE["ok"]


def norm_audio(y):
    """Porta lo stem a livello costante, cosi le soglie valgono per ogni brano."""
    if len(y) == 0:
        return y
    peak = float(np.max(np.abs(y)))
    return y / peak * 0.9 if peak > 1e-4 else y


def stem_energy(y):
    return float(np.sqrt(np.mean(y ** 2))) if len(y) else 0.0


def track_pitch(y, sr, fmin, fmax, periodicity_thr=0.2):
    """Ritorna (midi float con NaN dove non c'e pitch, durata di un frame in secondi)."""
    if _crepe_available():
        try:
            import torch, torchcrepe
            y16 = librosa.resample(y, orig_sr=sr, target_sr=16000) if sr != 16000 else y
            audio = torch.tensor(y16, dtype=torch.float32)[None]
            hop, dev = 160, CREPE["dev"]
            model = "full" if dev == "cuda" else "tiny"
            f0, per = torchcrepe.predict(audio, 16000, hop, max(fmin, 32.0), fmax, model,
                                         batch_size=512, device=dev, return_periodicity=True)
            per = torchcrepe.filter.median(per, 3)
            per = torchcrepe.threshold.Silence(-60.0)(per, audio, 16000, hop)
            f0 = torchcrepe.filter.mean(f0, 3)
            f0 = torchcrepe.threshold.At(periodicity_thr)(f0, per)
            f0 = f0[0].cpu().numpy()
            midi = np.where(np.isnan(f0) | (f0 <= 0), np.nan,
                            69 + 12 * np.log2(np.maximum(f0, 1e-3) / 440.0))
            return midi, hop / 16000.0
        except Exception as e:
            print("torchcrepe fallito, uso pYIN:", e)
            CREPE["ok"] = False
    hop = 220
    f0, voiced, _ = librosa.pyin(y, fmin=fmin, fmax=fmax, sr=sr, frame_length=2048, hop_length=hop)
    midi = np.where(voiced & ~np.isnan(f0), 69 + 12 * np.log2(np.nan_to_num(f0, nan=440.0) / 440.0), np.nan)
    return midi, hop / float(sr)


def segment_notes(midi, hop_sec, y, sr, min_dur=0.06, gap_fill=0.08):
    """Curva di pitch -> note. Gestisce vibrato, buchi brevi e pitch che balla."""
    n = len(midi)
    if n == 0:
        return []
    sm = np.full(n, np.nan)
    for i in range(n):
        if np.isnan(midi[i]):
            continue
        w = midi[max(0, i - 2): i + 3]
        w = w[~np.isnan(w)]
        if len(w) >= 3:
            sm[i] = np.median(w)
    q = np.round(sm)
    runs, i = [], 0
    while i < n:
        if np.isnan(q[i]):
            i += 1
            continue
        j = i
        while j + 1 < n and not np.isnan(q[j + 1]) and q[j + 1] == q[i]:
            j += 1
        runs.append([int(q[i]), i, j])
        i = j + 1
    gf = max(1, int(round(gap_fill / hop_sec)))
    minf = max(1, int(round(min_dur / hop_sec)))
    hl = max(1, int(round(hop_sec * sr)))
    rms = librosa.feature.rms(y=y, frame_length=max(1024, hl * 2), hop_length=hl)[0]

    def reattack(a, b):
        """Stessa nota ripetuta: l'energia scende e poi risale tra a e b."""
        if len(rms) < 4:
            return False
        a, b = min(a, len(rms) - 1), min(max(b, a), len(rms) - 1)
        dip = float(rms[a:b + 1].min())
        pre = float(rms[max(0, a - 6):a + 1].max())
        post = float(rms[b:b + 8].max())
        return dip <= 0.8 * pre and post >= 1.35 * max(dip, 1e-9)

    changed = True
    while changed:
        changed, out, k = False, [], 0
        while k < len(runs):
            r = runs[k]
            if out and out[-1][0] == r[0] and r[1] - out[-1][2] - 1 <= gf and not reattack(out[-1][2], r[1]):
                out[-1][2] = r[2]
                changed = True
            elif (out and k + 1 < len(runs) and (r[2] - r[1] + 1) <= max(2, minf // 2)
                  and out[-1][0] == runs[k + 1][0] and runs[k + 1][1] - out[-1][2] - 1 <= gf * 2
                  and not reattack(out[-1][2], runs[k + 1][1])):
                out[-1][2] = runs[k + 1][2]
                k += 1
                changed = True
            else:
                out.append(r)
            k += 1
        runs = out
    split = []
    for p, a, b in runs:
        start = a
        k = a + 3
        while k < b - 3:
            if (rms[min(k, len(rms) - 1)] <= rms[max(0, k - 2):k + 3].min() + 1e-12
                    and (k - start) * hop_sec >= min_dur and reattack(k, k + 1)
                    and (b - k) * hop_sec >= min_dur):
                split.append([p, start, k - 1])
                start = k
                k += 3
            k += 1
        split.append([p, start, b])
    runs = split
    ref = float(np.percentile(rms, 95)) + 1e-9 if len(rms) else 1.0
    notes = []
    for p, a, b in runs:
        if (b - a + 1) * hop_sec < min_dur:
            continue
        seg = rms[min(a, len(rms) - 1): min(b + 1, len(rms))]
        if len(seg) and float(seg.mean()) < 0.10 * ref:      # nota quasi muta = probabile errore
            continue
        vel = float(np.clip((seg.mean() if len(seg) else ref) / ref, 0.35, 1.0))
        notes.append({"pitch": int(p), "start": float(a * hop_sec), "dur": float((b - a + 1) * hop_sec), "vel": vel})
    return notes


def extract_melody(y, sr, fmin, fmax, thr, min_dur, bpm=None):
    y = norm_audio(y)
    midi, hop_sec = track_pitch(y, sr, fmin, fmax, thr)
    notes = segment_notes(midi, hop_sec, y, sr, min_dur=min_dur)
    return quantize_notes(notes, bpm) if bpm else notes


def f0_to_notes(y, sr, fmin, fmax, min_dur=0.06, hop=256, bpm=None, is_vocal=False):
    """Compatibilita: stessa firma di prima."""
    return extract_melody(y, sr, fmin, fmax, 0.15 if is_vocal else 0.2, min_dur, bpm)


def drum_hits(y, sr):
    """Batteria -> kick / snare / hat (secondi) con classificazione migliorata."""
    hop = 256
    onset = librosa.onset.onset_detect(y=y, sr=sr, hop_length=hop, units="time", backtrack=False)
    out = {"kick": [], "snare": [], "hat": []}
    win = int(0.06 * sr)
    for t in onset:
        a = int(t * sr)
        seg = y[a:a + win]
        if len(seg) < 256:
            continue
        spec = np.abs(np.fft.rfft(seg * np.hanning(len(seg)))) ** 2
        fr = np.fft.rfftfreq(len(seg), 1 / sr)
        tot = spec.sum() + 1e-12
        low = spec[fr < 160].sum() / tot
        high = spec[fr > 5000].sum() / tot
        mid = spec[(fr >= 500) & (fr < 5000)].sum() / tot
        # classificazione piu robusta
        if low > 0.35 and low > mid and low > high * 0.5:
            out["kick"].append(float(t))
        elif high > 0.30 and high > mid * 0.8:
            out["hat"].append(float(t))
        else:
            out["snare"].append(float(t))
    return out


def chord_notes(y, sr, beats, bpm=None):
    """Fallback per 'altro': accordi per battuta/mezza battuta dal cromagramma."""
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=512)
    ft = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=512)
    notes = []
    if len(beats) < 2:
        return notes
    sd = 60.0 / bpm / 4.0 if bpm else (beats[1] - beats[0]) / 4.0
    seg = beats[::2]
    last, lastn = None, []
    for k in range(len(seg)):
        t0 = seg[k]
        t1 = seg[k + 1] if k + 1 < len(seg) else seg[k] + (seg[-1] - seg[-2])
        m = (ft >= t0) & (ft < t1)
        if not m.any():
            continue
        c = chroma[:, m].mean(axis=1)
        if c.max() < 0.15:
            last, lastn = None, []
            continue
        # prendi tutte le note con energia >= 0.55 del max
        pcs = sorted(int(p) for p in np.argsort(c)[::-1] if c[p] >= 0.55 * c.max())
        if pcs == last and lastn:
            for n in lastn:
                n["dur"] = t1 - n["start"]
        else:
            lastn = [{"pitch": 48 + pc, "start": float(t0), "dur": float(t1 - t0), "vel": 0.6} for pc in pcs]
            notes.extend(lastn)
            last = pcs
    # quantizzazione: inizio sulla griglia, durata invariata
    if bpm:
        for n in notes:
            n["start"] = round(n["start"] / sd) * sd
            if n["dur"] < sd:
                n["dur"] = max(sd, float(n["dur"]))
    return notes


# ───────────────────────── riconoscimento accordi ─────────────────────────
def _key_from_hist(hist):
    hist = np.asarray(hist, dtype=float)
    if hist.sum() <= 0:
        return None
    best = None
    for t in range(12):
        for mode, prof in (("maj", KS_MAJ), ("min", KS_MIN)):
            r = np.corrcoef(hist, np.roll(prof, t))[0, 1]
            if best is None or r > best[0]:
                best = (float(r), t, mode)
    r, t, mode = best
    steps = [0, 2, 4, 5, 7, 9, 11] if mode == "maj" else [0, 2, 3, 5, 7, 8, 10, 11]
    return {"tonic": t, "mode": mode, "scale": sorted((t + i) % 12 for i in steps), "score": r,
            "name": f"{NOTE_NAMES[t]} {'maggiore' if mode == 'maj' else 'minore'}"}


def _chord_templates():
    names, mats = [], []
    for root in range(12):
        for q, ivs, suffix in (("maj", (0, 4, 7), ""), ("min", (0, 3, 7), "m")):
            v = np.zeros(12)
            for k, iv in enumerate(ivs):
                v[(root + iv) % 12] = 1.0 if k != 1 else 0.9
            names.append((root, q, NOTE_NAMES[root] + suffix))
            mats.append(v / np.linalg.norm(v))
    return names, np.array(mats)


def _viterbi(emis, trans):
    """Viterbi in log-probabilita (indipendente dalla versione di librosa). emis: (stati, passi)."""
    n, T = emis.shape
    le, lt = np.log(emis + 1e-12), np.log(trans + 1e-12)
    dp = np.zeros((n, T))
    bp = np.zeros((n, T), dtype=int)
    dp[:, 0] = le[:, 0] - np.log(n)
    for t in range(1, T):
        cand = dp[:, t - 1][:, None] + lt                 # (da, a)
        bp[:, t] = np.argmax(cand, axis=0)
        dp[:, t] = cand[bp[:, t], np.arange(n)] + le[:, t]
    path = np.zeros(T, dtype=int)
    path[-1] = int(np.argmax(dp[:, -1]))
    for t in range(T - 1, 0, -1):
        path[t - 1] = bp[path[t], t]
    return path


def recognize_chords(yo, yb, ymix, sr, bpm, offset):
    """Accordi veri: cromagramma sincronizzato col tempo + template maggiore/minore + Viterbi + tonalita.
    Ritorna (note_accordi, lista_accordi, tonalita)."""
    hop = 512
    yh = librosa.effects.harmonic(yo) if stem_energy(yo) > 0.003 else np.zeros(1)
    chroma = None
    if len(yh) > sr:
        chroma = librosa.feature.chroma_cqt(y=yh, sr=sr, hop_length=hop, bins_per_octave=36)
    if stem_energy(yb) > 0.003:                                  # il basso suona quasi sempre la fondamentale
        bc = librosa.feature.chroma_cqt(y=yb, sr=sr, hop_length=hop, fmin=librosa.note_to_hz("C1"),
                                        n_octaves=4, bins_per_octave=36)
        chroma = bc * 0.9 if chroma is None else (chroma / (chroma.max() + 1e-9) + 0.9 * bc / (bc.max() + 1e-9))
    if chroma is None:
        return [], [], None
    # tonalita dal cromagramma di tutto il brano
    mc = librosa.feature.chroma_cqt(y=librosa.effects.harmonic(ymix), sr=sr, hop_length=hop, bins_per_octave=36)
    key = _key_from_hist(mc.mean(axis=1))
    # segmenti di 2 tempi sulla griglia di Studio
    beat = 60.0 / bpm
    seg_len = 2 * beat
    total = chroma.shape[1] * hop / sr
    nseg = int(max(1, (total - offset) // seg_len))
    ft = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=hop)
    segs = []
    for k in range(nseg):
        t0, t1 = offset + k * seg_len, offset + (k + 1) * seg_len
        m = (ft >= t0) & (ft < t1)
        if not m.any():
            segs.append(np.zeros(12))
            continue
        c = np.median(chroma[:, m], axis=1)
        n = np.linalg.norm(c)
        segs.append(c / n if n > 1e-6 else np.zeros(12))
    C = np.array(segs).T                                          # (12, nseg)
    names, T = _chord_templates()
    score = T @ C                                                  # (24, nseg) similarita coseno
    if key and key["score"] > 0.55:                                # i gradi della tonalita sono piu probabili
        for i, (root, q, _) in enumerate(names):
            tones = [(root + iv) % 12 for iv in ((0, 4, 7) if q == "maj" else (0, 3, 7))]
            if all(tn in key["scale"] for tn in tones):
                score[i] += 0.06
    # Viterbi: cambiare accordo costa, cosi non salta a caso
    nstate = len(names)
    emis = np.exp(6.0 * score)
    emis /= emis.sum(axis=0, keepdims=True)
    stay = 0.82
    trans = np.full((nstate, nstate), (1 - stay) / (nstate - 1))
    np.fill_diagonal(trans, stay)
    path = _viterbi(emis, trans)
    silent = np.linalg.norm(C, axis=0) < 1e-6
    chords, notes, prev_center = [], [], 62
    k = 0
    while k < nseg:
        if silent[k]:
            k += 1
            continue
        j = k
        while j + 1 < nseg and path[j + 1] == path[k] and not silent[j + 1]:
            j += 1
        root, q, nm = names[path[k]]
        t0 = offset + k * seg_len
        dur = (j - k + 1) * seg_len
        chords.append({"start": float(t0), "dur": float(dur), "name": nm})
        tones = [root, (root + (4 if q == "maj" else 3)) % 12, (root + 7) % 12]
        pitches = []
        for pc in tones:
            cands = [p for p in range(50, 74) if p % 12 == pc]
            pitches.append(min(cands, key=lambda p: abs(p - prev_center)))
        prev_center = float(np.mean(pitches))
        for p in pitches:
            notes.append({"pitch": int(p), "start": float(t0), "dur": float(dur), "vel": 0.6})
        k = j + 1
    return notes, chords, key


def basic_pitch_notes(path):
    try:
        from basic_pitch.inference import predict
    except Exception:
        return None
    try:
        _, _, events = predict(str(path))
        return [{"pitch": int(p), "start": float(s), "dur": float(e - s), "vel": float(np.clip(a, 0.3, 1.0)),
                 "t0": float(s), "t1": float(e)}
                for s, e, p, a, _ in events if e - s >= 0.06]
    except Exception:
        return None


def real_notes(path, bpm):
    """Note vere (polifoniche) di uno stem con Basic Pitch. None se non installato o se non trova nulla."""
    raw = basic_pitch_notes(path)
    if not raw:
        return None
    raw = [n for n in raw if 36 <= n["pitch"] <= 96 and n["vel"] >= 0.35 and n["dur"] >= 0.08]
    quantize_notes(raw, bpm)
    best = {}
    for n in raw:                                        # stessa nota allo stesso tempo: tengo la piu forte
        k = (n["pitch"], round(n["start"], 3))
        if k not in best or n["vel"] > best[k]["vel"]:
            best[k] = n
    groups = {}
    for n in best.values():
        groups.setdefault(round(n["start"], 3), []).append(n)
    out = []
    for g in groups.values():                            # al massimo 6 note insieme
        out.extend(sorted(g, key=lambda n: -n["vel"])[:6])
    out.sort(key=lambda n: (n["start"], n["pitch"]))
    return out if len(out) >= 6 else None


def quantize_notes(notes, bpm):
    """Quantizza gli inizi al grid del bpm, mantenendo le durate originali
    (le pause tra note restano quelle del brano)."""
    if not notes or not bpm:
        return notes
    sd = 60.0 / bpm / 4.0
    for n in notes:
        n.setdefault("t0", n["start"])
        n.setdefault("t1", n["start"] + n["dur"])
        dur = float(n["t1"] - n["t0"])
        n["start"] = round(n["start"] / sd) * sd
        n["t0"] = n["start"]
        if dur <= 0:
            dur = max(sd, 0.05)
        n["dur"] = float(dur)
        n["t1"] = float(n["t0"] + dur)
    return notes


# ───────────────────────── pipeline ─────────────────────────
def pick_model(quality="auto"):
    name = os.environ.get("STUDIO_MODEL")
    use_cuda = False
    try:
        import torch
        use_cuda = torch.cuda.is_available()
    except Exception:
        pass
    high = quality == "alta" or (quality == "auto" and use_cuda)
    if not name:
        if quality in ("auto", "strumenti"):
            name = "htdemucs_6s"                          # separa anche chitarra e piano
        else:
            name = "htdemucs_ft" if high else "htdemucs"   # _ft e piu preciso ma ~4x piu lento
    return name, use_cuda, high


def separate(src: Path, work: Path, jid, quality="auto"):
    """Ritorna dict nome->percorso wav dei 4 stem."""
    if FAKE:
        stems = {}
        for n in ("vocals", "bass", "drums", "other"):
            p = work / f"{n}.wav"
            shutil.copy(src, p)
            stems[n] = p
        return stems
    model, use_cuda, high = pick_model(quality)
    nmodels = 4 if model.endswith("_ft") else 1
    dev = "GPU" if use_cuda else "CPU (lento: conta 1-3 volte la durata del brano)"
    set_job(jid, status="separazione", progress=10, message=f"Demucs ({model}{', qualita alta' if high else ''}) avviato su {dev}...")
    if os.environ.get("STUDIO_DEMUCS_CMD"):
        cmd = json.loads(os.environ["STUDIO_DEMUCS_CMD"]) + [str(work / "demucs"), str(src)]
        model = "htdemucs"
        nmodels = 1
    else:
        cmd = [sys.executable, "-m", "demucs", "-n", model, "--out", str(work / "demucs"), "--float32"]
        if high or model.endswith("_6s"):
            cmd += ["--shifts", "2" if use_cuda else "1", "--overlap", "0.5"]       # piu passate = stem piu puliti
        if use_cuda:
            cmd += ["-d", "cuda"]
        cmd += [str(src)]
    print(f"[{jid}] avvio Demucs su {dev}: {' '.join(cmd)}")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0)
    state = {"last": time.time(), "pct": None, "passes": 0, "prev": -1, "tail": b""}

    def reader():
        buf = b""
        while True:
            chunk = proc.stdout.read(256)
            if not chunk:
                break
            state["last"] = time.time()
            sys.stdout.write(chunk.decode("utf-8", "ignore"))
            sys.stdout.flush()
            buf = (buf + chunk)[-400:]
            state["tail"] = buf
            m = re.findall(rb"(\d{1,3})%\|", buf)
            if m:
                p = min(100, int(m[-1]))
                if p < state["prev"] - 30:      # la barra e ripartita: passa al modello successivo
                    state["passes"] += 1
                state["prev"] = p
                state["pct"] = p
    threading.Thread(target=reader, daemon=True).start()
    t0 = time.time()
    while proc.poll() is None:
        time.sleep(1)
        waited = int(time.time() - t0)
        if state["pct"] is not None:
            frac = min(1.0, (state["passes"] + state["pct"] / 100.0) / nmodels)
            set_job(jid, progress=10 + int(frac * 33),
                    message=f"Demucs su {dev}: {int(frac * 100)}% ({waited}s)")
        else:
            set_job(jid, message=f"Demucs su {dev}: preparo/scarico il modello... ({waited}s)")
        if time.time() - state["last"] > 600:
            proc.kill()
            raise RuntimeError("Demucs e fermo da 10 minuti senza output (probabile download del modello bloccato). "
                               "Guarda la finestra nera del server e controlla la connessione.")
    if proc.returncode != 0:
        raise RuntimeError("Demucs non e riuscito:\n" + state["tail"].decode("utf-8", "ignore")[-600:])
    base = work / "demucs" / model / src.stem
    stems = {n: base / f"{n}.wav" for n in ("vocals", "bass", "drums", "other")}
    for n, p in stems.items():
        if not p.exists():
            raise RuntimeError(f"Stem mancante: {n}")
    for n in ("guitar", "piano"):                         # solo con il modello a 6 stem
        if (base / f"{n}.wav").exists():
            stems[n] = base / f"{n}.wav"
    return stems



# ───────────────────────── riconoscimento strumenti dal suono ─────────────────────────
def _timbre(y, sr):
    """Caratteristiche del timbro di uno stem (solo numpy). None se lo stem e quasi muto."""
    n_fft, hop = 2048, 512
    if len(y) < n_fft * 4:
        return None
    win = np.hanning(n_fft)
    idx = np.arange(0, len(y) - n_fft, hop)
    if len(idx) > 1500:                                   # limito il lavoro sui brani lunghi
        idx = idx[np.linspace(0, len(idx) - 1, 1500).astype(int)]
    fr = np.stack([y[i:i + n_fft] * win for i in idx])
    S = np.abs(np.fft.rfft(fr, axis=1)) + 1e-9
    f = np.fft.rfftfreq(n_fft, 1.0 / sr)
    rms = np.sqrt((fr ** 2).mean(axis=1))
    act = rms > 0.25 * np.percentile(rms, 90)
    if act.sum() < 10:
        return None
    A = S[act]
    P = A ** 2
    tot = P.sum(axis=1)
    cent = float(((P * f).sum(axis=1) / tot).mean())
    hf = float((P[:, f > 3000].sum(axis=1) / tot).mean())
    flat = float((np.exp(np.log(A).mean(axis=1)) / A.mean(axis=1)).mean())
    # quanto spesso il volume sale di colpo (strumenti che si spengono: piano, chitarra)
    jump = np.maximum(0, np.diff(np.log(rms + 1e-6)))
    punch = float(np.percentile(jump, 95) / (jump.mean() + 1e-6)) if len(jump) > 10 else 1.0
    r = rms[act]
    var = float(r.std() / (r.mean() + 1e-9))
    return {"cent": cent, "hf": hf, "flat": flat, "punch": punch, "var": var}


def guess_instrument(y, sr, role="chords"):
    """Sceglie lo strumento reale piu vicino al suono dello stem. Ritorna (id_strumento, descrizione)."""
    try:
        t = _timbre(y, sr)
    except Exception as e:
        print("timbro non calcolabile:", e)
        t = None
    if not t:
        return None, "non classificato"
    c, hf, fl, pu, va = t["cent"], t["hf"], t["flat"], t["punch"], t["var"]
    print(f"   timbro [{role}] centroide={c:.0f}Hz alte={hf:.2f} piattezza={fl:.3f} colpi={pu:.1f} variaz={va:.2f}")
    if role == "bass":
        if hf > 0.06 or c > 700:
            return "sf_bass2", "basso con plettro"
        if va > 0.55 and c < 300:
            return "sf_abass", "contrabbasso"
        return "sf_bass", "basso elettrico"
    if fl > 0.15 or (fl > 0.10 and hf > 0.22):                           # suono molto sporco e brillante
        return "sf_distgtr", "chitarra distorta"
    if fl > 0.05 and hf > 0.15:
        return "sf_odgtr", "chitarra overdrive"
    if va >= 0.30:                          # attacco netto e poi decade
        if c < 1500 and hf < 0.08:
            return "sf_piano", "piano"
        if hf < 0.15:
            return "sf_guitar2", "chitarra acustica"
        return "sf_eguitar", "chitarra elettrica"
    if c < 900 and hf < 0.03:                             # suono tenuto e scuro
        return "sf_organ16", "organo"
    if hf < 0.10:
        return "sf_warmpad", "pad / synth"
    return "sf_strings", "archi"


def _slug(t):
    return re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_") or "x"


def band_filter(y, sr, f_lo, f_hi):
    Y = np.fft.rfft(y)
    fr = np.fft.rfftfreq(len(y), 1.0 / sr)
    Y[(fr < f_lo) | (fr > f_hi)] = 0
    return np.fft.irfft(Y, len(y)).astype(np.float32)


def _save_sample(jid, name, seg, sr):
    import soundfile as sf
    d = STEM_DIR / jid
    d.mkdir(parents=True, exist_ok=True)
    sf.write(str(d / f"{name}.wav"), seg.astype(np.float32), sr, subtype="PCM_16")
    return f"/api/stem/{jid}/{name}.wav"


def est_cents(seg, sr, midi):
    """Di quanto e calante/crescente il campione rispetto alla nota scritta (in centesimi), cosi la riproduzione resta intonata."""
    try:
        n = min(len(seg), int(0.5 * sr))
        a = len(seg) // 2 - n // 2
        w = seg[a:a + n] * np.hanning(n)
        nfft = 1 << 17
        S = np.abs(np.fft.rfft(w, nfft))
        f = np.fft.rfftfreq(nfft, 1.0 / sr)
        fe = 440 * 2 ** ((midi - 69) / 12)
        m = (f > fe * 2 ** (-1 / 12)) & (f < fe * 2 ** (1 / 12))
        if not m.any() or S[m].max() < 3 * np.median(S[(f > fe * 0.5) & (f < fe * 4)] + 1e-9):
            return 0
        fp = f[m][S[m].argmax()]
        return int(np.clip(round(1200 * np.log2(fp / fe)), -60, 60))
    except Exception:
        return 0


def make_samples(jid, key, y, notes, sr, max_zones=16, sustain=False):
    """Ritaglia dallo stem le note vere piu pulite, una ogni poche altezze: diventano i campioni dello strumento."""
    cands = []
    for n in notes:
        if "t0" not in n:
            continue
        dur = n["t1"] - n["t0"]
        if dur < 0.25:
            continue
        over = sum(1 for m in notes if m is not n and m["t0"] < n["t1"] and m["t1"] > n["t0"])
        cands.append((n, dur, over))
    if len(cands) < 2:
        return None
    best = {}
    for maxover in (0, 1, 3):
        best = {}
        for n, dur, over in cands:
            if over > maxover:
                continue
            b = n["pitch"] // 3
            sc = n["vel"] * min(dur, 1.5) - 2 * over
            if b not in best or sc > best[b][0]:
                best[b] = (sc, n, dur)
        if len(best) >= 3:
            break
    if len(best) < 2:
        return None
    picks = sorted(best.values(), key=lambda q: -q[0])[:max_zones]
    zones = []
    for _, n, dur in sorted(picks, key=lambda q: q[1]["pitch"]):
        a = max(0, int((n["t0"] - 0.01) * sr))
        b = min(len(y), int((n["t0"] + min(dur, 2.6 if sustain else 2.0) + 0.12) * sr))
        seg = y[a:b].copy()
        if len(seg) < sr * 0.2:
            continue
        pk = float(np.abs(seg).max())
        if pk < 1e-4:
            continue
        seg *= 0.85 / pk
        cents = est_cents(seg, sr, n["pitch"])
        loop = None
        if sustain and len(seg) > sr * 0.9:
            # loop senza click: la coda sfuma dentro l'inizio del loop
            ls, le = int(len(seg) * 0.35), int(len(seg) * 0.92)
            xf = max(64, int((le - ls) * 0.25))
            body = seg[ls:le].copy()
            ramp = np.linspace(0, 1, xf)
            body[-xf:] = body[-xf:] * (1 - ramp) + seg[ls - xf:ls] * ramp
            seg = np.concatenate([seg[:ls], body])
            loop = [int(ls), int(len(seg))]
        else:
            fo = min(len(seg), int(0.1 * sr))
            seg[-fo:] *= np.linspace(1, 0, fo)
        url = _save_sample(jid, f"smp_{_slug(key)}_{n['pitch']}", seg, sr)
        z = {"pitch": int(n["pitch"]), "url": url, "cents": cents}
        if loop:
            z["loop"] = loop
        zones.append(z)
    return zones if len(zones) >= 2 else None


def drum_sample(jid, key, y, times, sr, lo, hi, length):
    """Un colpo di batteria preso dal brano: quello con energia mediana, filtrato sulla sua fascia."""
    segs = []
    for t in times[:200]:
        a = int(max(0, t - 0.005) * sr)
        seg = y[a:a + int(length * sr)]
        if len(seg) >= int(length * sr * 0.8):
            segs.append(seg)
    if len(segs) < 3:
        return None
    segs.sort(key=lambda q: float(np.sqrt((q ** 2).mean())))
    seg = band_filter(segs[len(segs) // 2], sr, lo, hi)
    pk = float(np.abs(seg).max())
    if pk < 1e-4:
        return None
    seg = seg * (0.9 / pk)
    fo = min(len(seg), int(0.03 * sr))
    seg[-fo:] *= np.linspace(1, 0, fo)
    return [{"pitch": 60, "url": _save_sample(jid, f"smp_{key}_60", seg, sr)}]


def guess_layer(y, sr, notes, label_no):
    """Strumento di un livello di note (stessa fascia di altezze): filtra lo stem su quella fascia e ne guarda il timbro."""
    ps = sorted(n["pitch"] for n in notes)
    med = ps[len(ps) // 2]
    f_lo = 440 * 2 ** ((ps[0] - 69) / 12) * 0.85
    f_hi = 440 * 2 ** ((ps[-1] - 69) / 12) * 6
    try:
        Y = np.fft.rfft(y)
        fr = np.fft.rfftfreq(len(y), 1.0 / sr)
        Y[(fr < f_lo) | (fr > f_hi)] = 0
        yb = np.fft.irfft(Y, len(y)).astype(np.float32)
        t = _timbre(yb, sr)
    except Exception:
        t = None
    if not t:
        return "sf_strings", "archi"
    f0 = 440 * 2 ** ((med - 69) / 12)
    bright = t["cent"] / f0
    print(f"   livello {label_no}: altezza media {med} luminosita {bright:.1f} alte={t['hf']:.2f} variaz={t['var']:.2f}")
    if t["var"] >= 0.30:                                   # si spegne dopo l'attacco
        if med >= 40 and t["hf"] > 0.12:
            return "sf_eguitar", "chitarra elettrica"
        return "sf_piano", "piano"
    if bright < 3:                                         # suono puro
        return ("sf_flute", "flauto") if med >= 72 else (("sf_clarinet", "clarinetto") if med >= 55 else ("sf_warmpad", "pad"))
    if bright < 6:
        return ("sf_violin", "violino") if med >= 72 else (("sf_sax", "sax") if med >= 55 else ("sf_cello", "violoncello"))
    if t["hf"] > 0.15:
        return "sf_strings", "archi"
    return ("sf_trumpet", "tromba") if med >= 60 else ("sf_trombone", "trombone")


def split_layers(notes, y, sr):
    """Divide le note degli 'altri strumenti' in livelli per altezza, uno strumento ciascuno."""
    edges = [0, 52, 64, 76, 128]
    out = []
    for i in range(4):
        part = [n for n in notes if edges[i] <= n["pitch"] < edges[i + 1]]
        if len(part) >= 10:
            gid, gdesc = guess_layer(y, sr, part, i + 1)
            out.append({"label": f"Strumento {len(out) + 1} ({gdesc})", "inst": gid, "name": gdesc,
                        "notes": part, "guess": gid, "desc": gdesc})
    return out


# ───────────────────────── pulizia musicale ─────────────────────────
STEM_DIR = Path(tempfile.gettempdir()) / "bbstudio_stems"
NOTE_NAMES = ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"]
KS_MAJ = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KS_MIN = [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]


def fix_octave_outliers(notes):
    """Una nota isolata un'ottava sopra/sotto le vicine e quasi sempre un errore del tracker."""
    if len(notes) < 5:
        return notes
    ps = [n["pitch"] for n in notes]
    for i, n in enumerate(notes):
        w = sorted(ps[max(0, i - 3):i] + ps[i + 1:i + 4])
        if not w:
            continue
        d = n["pitch"] - w[len(w) // 2]
        if abs(d) >= 10:
            n["pitch"] -= 12 * int(round(d / 12.0))
    return notes


def detect_key(note_lists):
    hist = np.zeros(12)
    for notes in note_lists:
        for n in notes:
            hist[n["pitch"] % 12] += n["dur"]
    if hist.sum() <= 0:
        return None
    best = None
    for t in range(12):
        for mode, prof in (("maj", KS_MAJ), ("min", KS_MIN)):
            r = np.corrcoef(hist, np.roll(prof, t))[0, 1]
            if best is None or r > best[0]:
                best = (float(r), t, mode)
    r, t, mode = best
    steps = [0, 2, 4, 5, 7, 9, 11] if mode == "maj" else [0, 2, 3, 5, 7, 8, 10, 11]
    return {"tonic": t, "mode": mode, "scale": sorted((t + i) % 12 for i in steps), "score": r,
            "name": f"{NOTE_NAMES[t]} {'maggiore' if mode == 'maj' else 'minore'}"}


def snap_to_key(notes, key):
    """Porta ogni nota fuori tonalita sulla nota della scala piu vicina (tutte le note)."""
    if not key or key["score"] < 0.6:
        return 0
    scale = set(key["scale"])
    cands = [p for p in range(24, 108) if p % 12 in scale]
    changed = 0
    for n in notes:
        if n["pitch"] % 12 in scale:
            continue
        n["pitch"] = min(cands, key=lambda c: abs(c - n["pitch"]))
        changed += 1
    return changed


def _note_bounds(n):
    """(t0, t1) di una nota, accettando sia start/dur che t0/t1."""
    t0 = n.get("t0")
    if t0 is None:
        t0 = n.get("start", 0.0)
    t1 = n.get("t1")
    if t1 is None:
        t1 = float(t0) + float(n.get("dur", 0.0))
    return float(t0), float(t1)


def align_note_grid(notes, bpm, offset, total=None):
    """Allinea gli inizi alla griglia del ritmo (offset + k*sd, sd = 60/bpm/4) mantenendo
    le durate originali: le pause tra note restano quelle del brano.
    total: durata totale di riferimento (se None si calcola dalle note date)."""
    if not notes or not bpm:
        return notes
    sd = 60.0 / bpm / 4.0
    if total is None:
        total = 0.0
        for n in notes:
            t0, t1 = _note_bounds(n)
            if t1 > total:
                total = t1
    if total <= offset:
        return notes
    nmax = max(0, int((total - offset) / sd))
    for n in notes:
        t0, t1 = _note_bounds(n)
        dur = t1 - t0
        if dur <= 0:
            continue
        k = int(round((t0 - offset) / sd))
        k = max(0, min(k, nmax))
        start = float(offset + k * sd)
        end = min(start + dur, total)
        if end <= start:
            continue
        n["start"] = start
        n["t0"] = start
        n["dur"] = float(end - start)
        n["t1"] = float(end)
    return notes


def clean_drums(drums, bpm, offset, min_freq=0.35):
    """Batteria ordinata come in FL: tengo i colpi che si ripetono nelle battute, tolgo quelli casuali."""
    sd = 60.0 / bpm / 4.0
    out = {}
    for k, times in drums.items():
        steps = sorted({max(0, int(round((t - offset) / sd))) for t in times})
        if not steps:
            out[k] = []
            continue
        bars = {}
        for st in steps:
            bars.setdefault(st // 16, set()).add(st % 16)
        freq = np.zeros(16)
        for b, ps in bars.items():
            for pp in ps:
                freq[pp] += 1
        freq /= max(1, len(bars))
        keep = set()
        lo, hi = min(bars), max(bars)
        for b in range(lo, hi + 1):
            ps = bars.get(b)
            if ps is None:                                  # battuta senza colpi: riempio solo i buchi piccoli
                near = any((b + d) in bars for d in (-2, -1, 1, 2))
                if not near:
                    continue
                for pp in range(16):
                    if freq[pp] >= 0.6:
                        keep.add(b * 16 + pp)
                continue
            for pp in range(16):
                if freq[pp] >= min_freq or (pp in ps and freq[pp] >= 0.15):
                    keep.add(b * 16 + pp)
        out[k] = [float(offset + st * sd) for st in sorted(keep)]
    return out


def clean_vocal(data, sr):
    """Toglie i residui di batteria/strumenti dallo stem vocale: passa-alto 70 Hz + noise gate morbido.
    data: (campioni,) o (campioni, canali)."""
    from scipy.signal import butter, sosfilt
    x = data if data.ndim > 1 else data[:, None]
    sos = butter(2, 70.0, btype="highpass", fs=sr, output="sos")
    x = np.stack([sosfilt(sos, x[:, c]) for c in range(x.shape[1])], axis=1).astype(np.float32)
    mono = np.abs(x).mean(axis=1)
    w = max(1, int(0.02 * sr))
    env = np.sqrt(np.convolve(mono ** 2, np.ones(w) / w, mode="same"))
    ref = float(np.percentile(env, 95)) + 1e-9
    gain = np.clip((env / ref - 0.04) / 0.06, 0.0, 1.0)            # sotto il 4% chiude, sopra il 10% apre
    a_att, a_rel = np.exp(-1.0 / (0.01 * sr)), np.exp(-1.0 / (0.15 * sr))
    g = np.zeros_like(gain)
    cur = 0.0
    step = max(1, int(0.005 * sr))
    for i in range(0, len(gain), step):                              # inviluppo a gradini da 5 ms
        tgt = float(gain[i:i + step].mean())
        cur = tgt + (cur - tgt) * (a_att if tgt > cur else a_rel) ** step
        g[i:i + step] = cur
    out = x * g[:, None]
    return out if data.ndim > 1 else out[:, 0]


def keep_stem(jid, stem_path, name="vocals"):
    import soundfile as sf
    d = STEM_DIR / jid
    d.mkdir(parents=True, exist_ok=True)
    data, sr = sf.read(str(stem_path), dtype="float32")
    if name == "vocals":
        try:
            data = clean_vocal(data, sr)
        except Exception as e:
            print("pulizia voce saltata:", e)
    sf.write(str(d / f"{name}.wav"), data, sr, subtype="PCM_16")
    olds = sorted([q for q in STEM_DIR.iterdir() if q.is_dir()], key=lambda q: q.stat().st_mtime)
    for q in olds[:-2]:
        shutil.rmtree(q, ignore_errors=True)
    return f"/api/stem/{jid}/{name}.wav"


def analyze(jid, src: Path, work: Path, quality="auto"):
    try:
        stems = separate(src, work, jid, quality)

        set_job(jid, status="analisi", progress=45, message="Tempo e batteria...")
        yd, _ = librosa.load(stems["drums"], sr=SR, mono=True)
        ymix, _ = librosa.load(src, sr=SR, mono=True)
        tempo, beats = librosa.beat.beat_track(y=ymix, sr=SR, units="time")
        bpm = float(np.atleast_1d(tempo)[0])
        while bpm < 70:
            bpm *= 2
        while bpm > 180:
            bpm /= 2
        offset = float(beats[0]) if len(beats) else 0.0
        raw_drums = drum_hits(yd, SR)
        drums = clean_drums(raw_drums, bpm, offset)

        set_job(jid, progress=58, message="Voce...")
        yv, _ = librosa.load(stems["vocals"], sr=SR, mono=True)
        try:
            yv = clean_vocal(yv, SR)
        except Exception as e:
            print("pulizia voce saltata:", e)
        vocals = []
        if stem_energy(yv) > 0.004:                       # nessun filtro "e voce?": decide l'energia dello stem
            vocals = extract_melody(yv, SR, librosa.note_to_hz("C2"), librosa.note_to_hz("C6"),
                                    thr=0.15, min_dur=0.06, bpm=bpm)
        print(f"[{jid}] voce: {len(vocals)} note")

        yo, _ = librosa.load(stems["other"], sr=SR, mono=True)

        set_job(jid, progress=68, message="Melodia...")
        lead = []
        if len(vocals) < 8:                               # voce assente o debole: cerco la melodia negli altri strumenti
            if stem_energy(yo) > 0.004:
                lead = extract_melody(yo, SR, librosa.note_to_hz("A2"), librosa.note_to_hz("C6"),
                                      thr=0.25, min_dur=0.07, bpm=bpm)
            if len(lead) < 8:                             # ultima spiaggia: il brano intero
                lead2 = extract_melody(ymix, SR, librosa.note_to_hz("A2"), librosa.note_to_hz("C6"),
                                       thr=0.3, min_dur=0.08, bpm=bpm)
                if len(lead2) > len(lead):
                    lead = lead2
            print(f"[{jid}] melodia di ripiego: {len(lead)} note")

        set_job(jid, progress=76, message="Basso...")
        yb, _ = librosa.load(stems["bass"], sr=SR, mono=True)
        bass = []
        if stem_energy(yb) > 0.003:
            bass = extract_melody(yb, SR, 32.0, 400.0, thr=0.25, min_dur=0.09, bpm=bpm)

        set_job(jid, progress=86, message="Accordi...")
        other, chords_list, ckey = [], [], None
        try:
            if stem_energy(yo) > 0.004 or "guitar" not in stems:
                other, chords_list, ckey = recognize_chords(yo, yb, ymix, SR, bpm, offset)
        except Exception as e:
            traceback.print_exc()
            print("riconoscimento accordi fallito, uso il metodo semplice:", e)
            other = chord_notes(yo, SR, beats, bpm=bpm) if stem_energy(yo) > 0.004 else []
        other_layers = []
        if other and stem_energy(yo) > 0.004 and "other" in stems:  # archi/synth/ottoni rimasti: note vere se possibile
            rn = real_notes(stems["other"], bpm)
            if rn:
                other = rn
                try:
                    other_layers = split_layers(rn, yo, SR)
                except Exception as e:
                    print("livelli non creati:", e)
        print(f"[{jid}] accordi: {len(chords_list)} segmenti: " + " ".join(c["name"] for c in chords_list[:16]))

        # chitarra e piano separati davvero da Demucs: strumento noto, accordi per ciascuno
        extra = []
        src_audio = {}
        for nm, label in (("guitar", "Chitarra"), ("piano", "Piano")):
            if nm not in stems:
                continue
            try:
                yx, _ = librosa.load(stems[nm], sr=SR, mono=True)
                if stem_energy(yx) < 0.006:
                    continue
                xn, xc, _k = recognize_chords(yx, yb, ymix, SR, bpm, offset)
                set_job(jid, message=f"Trascrivo le note: {label}...")
                rn = real_notes(stems[nm], bpm)
                if rn:
                    print(f"[{jid}] {label}: note vere con Basic Pitch ({len(rn)})")
                    xn = rn
                if len(xn) < 6:
                    continue
                if nm == "guitar":
                    gid, gdesc = guess_instrument(yx, SR, "chords")
                    if gid not in ("sf_guitar2", "sf_eguitar", "sf_odgtr", "sf_distgtr"):
                        gid, gdesc = "sf_guitar2", "chitarra acustica"
                else:
                    gid, gdesc = "sf_piano", "piano"
                src_audio[label] = yx
                extra.append({"label": label, "inst": gid, "name": gdesc, "notes": xn, "guess": gid, "desc": gdesc})
                print(f"[{jid}] {label}: {len(xn)} note ({gdesc})")
                if len(xn) > len(other) and xc:
                    chords_list = xc
            except Exception as e:
                traceback.print_exc()
                print(f"{label} saltato:", e)

        # tutte le liste di note (voce, melodia, basso, accordi, chitarra, piano, livelli):
        # prima alla griglia del ritmo, poi alla tonalita condivisa con la melodia
        all_lists = [vocals, lead, bass, other]
        for t in extra:
            if t.get("notes"):
                all_lists.append(t["notes"])
        for L in other_layers:
            if L.get("notes"):
                all_lists.append(L["notes"])
        total = 0.0
        for lst in all_lists:
            for n in lst:
                t0, t1 = _note_bounds(n)
                if t1 > total:
                    total = t1
        for lst in all_lists:
            align_note_grid(lst, bpm, offset, total=total)
        for lst in (vocals, lead, bass):
            fix_octave_outliers(lst)
        key = ckey if (ckey and ckey["score"] > 0.55) else detect_key([x for x in (vocals, lead, other) if x] or [bass])
        snapped = 0
        if key:
            for lst in all_lists:
                snapped += snap_to_key(lst, key)
        print(f"[{jid}] tonalita: {key['name'] if key else '?'} (nota fuori scala corrette: {snapped})")

        # strumenti riconosciuti dal suono di ogni stem (la pagina li usa se scegli "Automatico")
        g_chords, g_bass, g_lead = (None, ""), (None, ""), (None, "")
        try:
            if other:
                g_chords = guess_instrument(yo, SR, "chords")
            if bass:
                g_bass = guess_instrument(yb, SR, "bass")
            if lead:
                g_lead = guess_instrument(yo if stem_energy(yo) > 0.004 else ymix, SR, "chords")
        except Exception as e:
            print("riconoscimento strumenti saltato:", e)
        print(f"[{jid}] strumenti: accordi={g_chords[1]} melodia={g_lead[1]} basso={g_bass[1]}")

        tracks = []
        if vocals:
            tracks.append({"label": "Voce", "inst": "voice", "name": "Voce", "notes": vocals})
        if lead:
            tracks.append({"label": "Melodia", "inst": "piano", "name": "Piano", "notes": lead, "guess": g_lead[0], "desc": g_lead[1]})
        if bass:
            tracks.append({"label": "Basso", "inst": "bass", "name": "Basso", "notes": bass, "guess": g_bass[0], "desc": g_bass[1]})
        if other:
            tracks.append({"label": "Accordi", "inst": "strings", "name": "Accordi", "notes": other, "guess": g_chords[0], "desc": g_chords[1]})
        tracks.extend(extra)
        if len(other_layers) >= 2:                         # niente piu "Accordi" unico: uno strumento per livello
            tracks[:] = [t for t in tracks if t["label"] != "Accordi"] + other_layers
            print(f"[{jid}] strumenti separati: " + ", ".join(t["desc"] for t in other_layers))
        # --- campioni veri presi dal brano, per usare gli stessi suoni dell'originale ---
        samples = {}
        try:
            set_job(jid, message="Estraggo i suoni degli strumenti dal brano...")
            for t in tracks:
                lab = t["label"]
                ys = None
                if lab == "Voce":
                    ys = yv
                elif lab == "Basso":
                    ys = yb
                elif lab in src_audio:
                    ys = src_audio[lab]
                elif lab.startswith("Strumento "):
                    ps = [n["pitch"] for n in t["notes"]]
                    ys = band_filter(yo, SR, 440 * 2 ** ((min(ps) - 69) / 12) * 0.85, 440 * 2 ** ((max(ps) - 69) / 12) * 6)
                if ys is None or lab == "Accordi":
                    continue
                plucked = {"sf_piano", "sf_guitar2", "sf_eguitar", "sf_odgtr", "sf_distgtr", "sf_bass", "sf_bass2", "sf_abass", "sf_pianoegr", "piano", "bass"}
                gid_ = t.get("guess") or t.get("inst") or ""
                sustain = lab == "Voce" or (lab != "Basso" and gid_ not in plucked)
                zs = make_samples(jid, lab, ys, t["notes"], SR, sustain=sustain)
                if zs:
                    sid = "smp_" + _slug(lab)
                    samples[sid] = {"name": t.get("desc") or lab, "label": lab, "drum": False, "sustain": sustain, "zones": zs}
                    t["sample"] = sid
            dspec = {"kick": (30, 1500, 0.45), "snare": (120, 9000, 0.3), "hat": (4500, 11000, 0.12)}
            for k, (lo, hi, ln) in dspec.items():
                if raw_drums.get(k):
                    zs = drum_sample(jid, k, yd, raw_drums[k], SR, lo, hi, ln)
                    if zs:
                        samples["smp_" + k] = {"name": {"kick": "Cassa", "snare": "Rullante", "hat": "Hi-hat"}[k], "label": k, "drum": True, "zones": zs}
            print(f"[{jid}] suoni estratti: " + ", ".join(f"{v['label']}({len(v['zones'])})" for v in samples.values()))
        except Exception as e:
            traceback.print_exc()
            print("estrazione suoni saltata:", e)

        stems_out = {}
        if stem_energy(yv) > 0.004:
            try:
                stems_out["vocals"] = keep_stem(jid, stems["vocals"])
            except Exception as e:
                print("stem vocale non salvato:", e)
        for nm in ("bass", "drums", "other", "guitar", "piano"):      # strumenti originali come audio
            if nm in stems:
                try:
                    ye, _ = librosa.load(stems[nm], sr=SR, mono=True)
                    if stem_energy(ye) > 0.004:
                        stems_out[nm] = keep_stem(jid, stems[nm], nm)
                except Exception as e:
                    print(f"stem {nm} non salvato:", e)
        result = {"bpm": round(bpm, 1), "offset": offset, "tracks": tracks, "drums": drums,
                  "pitch_engine": "torchcrepe" if CREPE["ok"] else "pyin",
                  "key": key["name"] if key else None, "stems": stems_out, "chords": chords_list, "samples": samples}
        set_job(jid, status="finito", progress=100, message="Fatto", result=result)
    except Exception as e:
        traceback.print_exc()
        set_job(jid, status="errore", message=str(e))
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ───────────────────────── API ─────────────────────────
@app.get("/api/health")
def health():
    return {"ok": True, "app": "blackbone-studio", "fake": FAKE}


@app.post("/api/analyze")
async def api_analyze(file: UploadFile = File(...), quality: str = Form("auto")):
    jid = uuid.uuid4().hex[:10]
    work = Path(tempfile.mkdtemp(prefix="bbstudio_"))
    ext = Path(file.filename or "audio.wav").suffix or ".wav"
    src = work / f"input{ext}"
    with open(src, "wb") as f:
        f.write(await file.read())
    JOBS[jid] = {"status": "avvio", "progress": 3, "message": "Avvio...", "result": None}
    threading.Thread(target=analyze, args=(jid, src, work, quality), daemon=True).start()
    return {"job": jid}


@app.get("/api/job/{jid}")
def api_job(jid: str):
    if jid not in JOBS:
        raise HTTPException(404, "job sconosciuto")
    return JOBS[jid]


@app.get("/api/stem/{jid}/{name}")
def api_stem(jid: str, name: str):
    if not re.fullmatch(r"[a-f0-9]{10}", jid) or not re.fullmatch(r"(vocals|bass|drums|other|guitar|piano|smp_[a-z0-9_]+)\.wav", name):
        raise HTTPException(404, "stem non trovato")
    pth = STEM_DIR / jid / name
    if not pth.exists():
        raise HTTPException(404, "stem non trovato")
    return FileResponse(pth, media_type="audio/wav")


@app.get("/")
def index():
    return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store, max-age=0"})


def preload_model():
    if FAKE or os.environ.get("STUDIO_DEMUCS_CMD"):
        return
    try:
        name, _, _ = pick_model("auto")
        print(f"Controllo il modello Demucs '{name}' (la prima volta scarica i pesi, non chiudere)...")
        from demucs.pretrained import get_model
        get_model(name)
        print("Modello Demucs pronto.")
    except Exception as e:
        print("ATTENZIONE: impossibile caricare il modello Demucs:", e)
    _crepe_available()


if (HERE / "soundfonts").is_dir():
    app.mount("/soundfonts", StaticFiles(directory=str(HERE / "soundfonts")), name="soundfonts")


def find_port(start):
    import socket
    for p in range(start, start + 10):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sk:
            try:
                sk.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    raise RuntimeError("nessuna porta libera tra %d e %d" % (start, start + 9))


if __name__ == "__main__":
    preload_model()
    port = find_port(PORT)
    url = f"http://127.0.0.1:{port}"
    print(f"BlackBone Studio server su {url}")
    if os.environ.get("STUDIO_NO_BROWSER") != "1":
        import webbrowser
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
