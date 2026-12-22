"""Runner ONNX DiffSinger inglese (SPORE / OpenVPI) per Blackbone Vocals.

Canta un testo inglese da un score JSON (note con start,len,midi,lyric).
Catena: g2p cmudict -> fonemi arpabet -> acoustic.onnx (mel) -> nsf_hifigan.onnx (waveform).

Uso:
  python ds_en_runner.py --model <cartella_personaggio> --vocoder <onnx> --in score.json --out out.wav
"""
import argparse
import json
import sys
import wave
from pathlib import Path

import numpy as np

VOWELS = {
    "aa", "ae", "ah", "ao", "aw", "ax", "ay", "eh", "er", "ey",
    "ih", "iy", "ow", "oy", "uh", "uw",
}


def load_phonemes(model_dir: Path):
    data = json.loads((model_dir / "dsmain" / "phonemes.json").read_text(encoding="utf-8"))
    name2token = {k: int(v) for k, v in data.items()}
    return name2token


def g2p_word(word: str):
    import cmudict
    d = cmudict.dict()
    w = word.lower().strip()
    if w in d:
        return [p.rstrip("0123456789") for p in d[w][0]]
    return ["ah"]


def split_durations(phonemes, note_dur):
    weights = [2.0 if p in VOWELS else 1.0 for p in phonemes]
    tot = sum(weights) or 1.0
    return [note_dur * w / tot for w in weights]


def shape_f0(f0, spans, sr=44100, hop=512, vib_cents=18.0, vib_rate=5.4):
    """Rende il contorno f0 naturale: vibrato sulle note tenute, portamento
    tra note (invece di gradini netti) e lieve declinazione di frase.
    f0 resta in Hz, stessa lunghezza (frame)."""
    f = np.asarray(f0, dtype=np.float64).copy()
    n = len(f)
    if n == 0:
        return f.astype(np.float32)
    ft = hop / sr  # durata di un frame
    # 1) vibrato con fade-in sulle note tenute (>0.20 s)
    for a, b, hz in spans:
        L = b - a
        if L <= 1:
            continue
        t = np.arange(L) * ft
        ramp = np.clip((t - 0.16) / 0.22, 0.0, 1.0)
        cents = vib_cents * ramp * np.sin(2.0 * np.pi * vib_rate * t)
        f[a:b] = hz * (2.0 ** (cents / 1200.0))
    # 2) portamento: smorza i gradini tra note con media mobile breve (~35 ms)
    k = max(1, int(0.035 / ft))
    if k > 1 and n > k:
        ker = np.ones(k) / k
        f = np.convolve(f, ker, mode="same")
    # 3) declinazione: lieve calo verso fine frase (~-4%)
    if n > 4:
        f *= np.linspace(1.0, 0.96, n)
    return f.astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--vocoder", required=True)
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=8)
    ap.add_argument("--depth", type=float, default=0.6)
    ap.add_argument("--lp", type=int, default=8000)
    ap.add_argument("--vib", type=float, default=18.0)
    ap.add_argument("--f0log", type=int, default=1)
    args = ap.parse_args()

    import onnxruntime as ort

    model_dir = Path(args.model)
    name2token = load_phonemes(model_dir)
    acoustic_path = model_dir / "dsmain" / "acoustic.onnx"

    score = json.loads(Path(args.inp).read_text(encoding="utf-8-sig"))
    bpm = float(score.get("bpm") or 120)
    spb = 60.0 / bpm
    notes = sorted(score.get("notes") or [], key=lambda n: float(n.get("start", 0.0)))
    if not notes:
        raise SystemExit("Nessuna nota")

    sr = 44100
    hop = 512
    frame_len = hop / sr

    tokens = []
    ph_dur = []
    f0_frames = []
    spans = []  # (start_frame, end_frame, hz) per nota, per il contorno f0
    for n in notes:
        lyric = str(n.get("lyric") or "ah")
        midi = float(n.get("midi", 60.0))
        dur = max(0.05, float(n.get("len", 0.5)) * spb)
        ph = g2p_word(lyric)
        ph = [p if p in name2token else "ah" for p in ph] or ["ah"]
        durs = split_durations(ph, dur)
        hz = 440.0 * (2.0 ** ((midi - 69.0) / 12.0))
        start_f = len(f0_frames)
        for p, d in zip(ph, durs):
            nf = max(1, int(round(d / frame_len)))
            tokens.append(name2token[p])
            ph_dur.append(nf)
            f0_frames.extend([hz] * nf)
        spans.append((start_f, len(f0_frames), hz))

    tokens = np.array(tokens, dtype=np.int64)[None]
    durations = np.array(ph_dur, dtype=np.int64)[None]
    n_frames = int(durations.sum())
    f0 = np.array(f0_frames[:n_frames], dtype=np.float32)
    if f0.shape[0] < n_frames:
        f0 = np.concatenate([f0, np.full((n_frames - f0.shape[0],), f0[-1], dtype=np.float32)])
    f0 = shape_f0(f0, spans, sr, hop, vib_cents=args.vib)
    f0 = f0[None]

    steps = np.array(args.steps, dtype=np.int64)
    depth = np.array(args.depth, dtype=np.float32)
    zeros = np.zeros((1, n_frames), dtype=np.float32)
    ones = np.ones((1, n_frames), dtype=np.float32)

    # 3) acoustic: mel. L'acustico vuole f0 in log2 (scala normalizzata), non Hz.
    f0_hz = f0  # (1, n_frames) in Hz -> per il vocoder
    f0_log = np.log2(np.maximum(f0, 1e-3)).astype(np.float32) if args.f0log else f0  # acustico
    sess = ort.InferenceSession(str(acoustic_path), providers=["CPUExecutionProvider"])
    mel = sess.run(
        ["mel"],
        {
            "tokens": tokens, "durations": durations, "f0": f0_log,
            "energy": ones, "breathiness": zeros, "voicing": ones,
            "tension": zeros, "gender": zeros, "velocity": zeros,
            "depth": depth, "steps": steps,
        },
    )[0]

    # 4) vocoder: waveform (f0 in Hz)
    vsess = ort.InferenceSession(args.vocoder, providers=["CPUExecutionProvider"])
    wav = vsess.run(["waveform"], {"mel": mel, "f0": f0_hz})[0]
    y = np.asarray(wav[0], dtype=np.float32)
    try:
        from scipy.signal import butter, lfilter
        if args.lp:
            b, a = butter(2, args.lp / (sr / 2.0), btype="low")
            y = lfilter(b, a, y).astype(np.float32)
    except Exception:
        pass
    m = float(np.max(np.abs(y))) or 1.0
    y = y * (0.7 / m)
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(args.out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(json.dumps({"ok": True, "wav": args.out, "seconds": round(len(y) / sr, 2), "frames": n_frames}))


if __name__ == "__main__":
    main()