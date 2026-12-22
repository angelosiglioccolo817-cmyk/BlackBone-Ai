"""Import pitch: estrae la curva f0 da un audio e la scrive come punti di
controllo [frazione, semitoni] per ogni nota dello score (relativi al midi).

Uso:
  python pitch_import.py --in score.json --audio voice.wav --out score_out.json
"""
import argparse, json, math
from pathlib import Path
import numpy as np


def extract_f0(wav_path, sr_target=44100):
    import soundfile as sf
    import pyworld as pw
    y, sr = sf.read(str(wav_path))
    if y.ndim > 1:
        y = y.mean(1)
    y = y.astype(np.float64)
    if sr != sr_target:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=sr_target)
        sr = sr_target
    f0, t = pw.harvest(y, sr, f0_floor=60.0, f0_ceil=1100.0)
    f0 = pw.stonemask(y, f0, t, sr)
    return f0, t, sr


def apply_pitch_contours(score, f0, t, points=0):
    spb = 60.0 / float(score.get("bpm") or 120)
    notes = sorted(score.get("notes") or [], key=lambda n: float(n.get("start", 0.0)))
    voiced = np.isfinite(f0) & (f0 > 1e-3)
    prepared = []
    octave_errors = []
    for n in notes:
        midi = float(n.get("midi", 60.0))
        t0 = float(n.get("start", 0.0)) * spb
        t1 = t0 + max(0.05, float(n.get("len", 0.5)) * spb)
        mask = voiced & (t >= t0) & (t < t1)
        if not np.any(mask):
            prepared.append((n, None, None))
            continue
        voiced_midi = 69.0 + 12.0 * np.log2(f0[mask] / 440.0)
        if voiced_midi.size >= 3:
            clean_midi = voiced_midi.copy()
            for k in range(1, len(clean_midi) - 1):
                if (abs(clean_midi[k] - clean_midi[k - 1]) >= 7.0
                        and abs(clean_midi[k] - clean_midi[k + 1]) >= 7.0
                        and abs(clean_midi[k - 1] - clean_midi[k + 1]) < 2.0):
                    clean_midi[k] = (clean_midi[k - 1] + clean_midi[k + 1]) / 2.0
            voiced_midi = clean_midi
        octave_errors.append(midi - float(np.median(voiced_midi)))
        prepared.append((n, t[mask], voiced_midi))

    median_error = float(np.median(octave_errors)) if octave_errors else 0.0
    octave_candidate = 12.0 * round(median_error / 12.0)
    octave_shift = octave_candidate if abs(median_error - octave_candidate) <= 2.0 else 0.0
    point_counts = []
    for n, voiced_times, voiced_midi in prepared:
        if voiced_times is None:
            continue
        midi = float(n.get("midi", 60.0))
        t0 = float(n.get("start", 0.0)) * spb
        t1 = t0 + max(0.05, float(n.get("len", 0.5)) * spb)
        voiced_midi = voiced_midi + octave_shift
        npts = max(3, min(256, int(math.ceil((t1 - t0) / 0.02)) + 1))
        if points > 0:
            npts = max(2, min(256, points))
        fr = np.linspace(t0, t1, npts)
        offs = (np.interp(fr, voiced_times, voiced_midi) - midi).tolist()
        pts = [[round(i / (npts - 1), 4), round(float(max(-12.0, min(12.0, o))), 2)]
               for i, o in enumerate(offs)]
        n["f0"] = pts
        point_counts.append(npts)
    return max(point_counts, default=0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--points", type=int, default=0,
                    help="Punti per nota; 0 usa una curva densa (circa un punto ogni 20 ms)")
    args = ap.parse_args()

    score = json.loads(Path(args.inp).read_text(encoding="utf-8-sig"))
    notes = sorted(score.get("notes") or [], key=lambda n: float(n.get("start", 0.0)))
    if not notes:
        raise SystemExit("Nessuna nota")

    f0, t, sr = extract_f0(args.audio)
    if len(f0) == 0 or len(t) == 0:
        raise ValueError("Nessun frame pitch rilevato nell'audio")
    npts = apply_pitch_contours(score, f0, t, args.points)

    Path(args.out).write_text(json.dumps(score, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"ok": True, "out": args.out, "notes": len(notes), "points": npts}))


if __name__ == "__main__":
    main()