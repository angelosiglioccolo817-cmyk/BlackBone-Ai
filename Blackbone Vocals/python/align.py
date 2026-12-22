"""Allineatore fonematico forzato (MMS_FA / torchaudio) per il canto.

Dato l'audio (vocale, 16 kHz) e il testo (parole), calcola i tempi REALI di
ogni parola e di ogni carattere/fonema. Sostituisce l'euristica delle durate
con confini fonematici misurati dall'audio -> niente salti mel ai confini ->
niente crackle (e' l'approccio di OpenUtau, ma con allineamento automatico).

Uso:
  python align.py --audio vocals.wav --text "hello world tonight" --out align.json
  python align.py --audio vocals.wav --score score.json --bpm 110 --out align.json

Output JSON:
  { "words": [ {"word","start","end","chars":[{"c","start","end"}...]} ... ],
    "sr": 16000, "frame_ms": 20.0 }
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np


def load_audio_16k(path):
    import soundfile as sf
    data, sr = sf.read(str(path), always_2d=False)
    data = np.asarray(data, dtype=np.float32)
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != 16000:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(int(sr), 16000)
        data = resample_poly(data, 16000 // g, int(sr) // g).astype(np.float32)
    peak = float(np.max(np.abs(data))) or 1.0
    return (data / peak).astype(np.float32), 16000


def align(audio, sr, transcript):
    import torch
    import torchaudio
    bundle = torchaudio.pipelines.MMS_FA
    model = bundle.get_model()
    labels = bundle.get_labels()  # 0 = blank, 1.. = chars
    # emission
    wav = torch.from_numpy(audio).unsqueeze(0)
    with torch.inference_mode():
        emission, _ = model(wav)  # [1, T, C]
    log_probs = torch.log_softmax(emission, dim=-1)
    # targets: indice di ogni carattere nel set di label del bundle (0 = blank)
    norm = transcript.lower()
    idx_of = {c: i for i, c in enumerate(labels)}
    tgt = [idx_of[c] for c in norm if c in idx_of and c != " "]
    targets = torch.tensor([tgt], dtype=torch.int32)
    aligned, scores = torchaudio.functional.forced_align(
        log_probs, targets, blank=0)
    aligned = aligned[0].tolist()
    # frame -> tempo (wav2vec2: 320 campioni a 16k = 20 ms)
    frame_ms = 320.0 / sr * 1000.0
    # per-character spans (merge frames with same token)
    spans = []
    i = 0
    n = len(aligned)
    while i < n:
        tok = aligned[i]
        j = i + 1
        while j < n and aligned[j] == tok:
            j += 1
        if tok != 0:  # skip blank
            spans.append((tok, i * frame_ms / 1000.0, j * frame_ms / 1000.0))
        i = j
    return spans, frame_ms, labels


def spans_to_words(spans, transcript, labels):
    # mappa i caratteri (in ordine) alle parole del transcript
    words = transcript.split()
    out = []
    idx = 0
    for w in words:
        L = len(w)
        cspans = spans[idx:idx + L]
        idx += L
        if not cspans:
            continue
        out.append({
            "word": w,
            "start": round(cspans[0][1], 3),
            "end": round(cspans[-1][2], 3),
            "chars": [{"c": labels[t], "start": round(s, 3), "end": round(e, 3)} for t, s, e in cspans],
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--text", default="")
    ap.add_argument("--score", default="")
    ap.add_argument("--bpm", type=float, default=120.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    audio, sr = load_audio_16k(args.audio)
    if args.score:
        sc = json.loads(Path(args.score).read_text(encoding="utf-8-sig"))
        bpm = float(sc.get("bpm") or args.bpm)
        spb = 60.0 / bpm
        words = []
        for n in sorted(sc.get("notes") or [], key=lambda x: float(x.get("start", 0.0))):
            w = str(n.get("lyric") or "ah")
            st = float(n.get("start", 0.0)) * spb
            ln = float(n.get("len", 0.5)) * spb
            words.append({"word": w, "start": st, "end": st + ln})
        transcript = " ".join(w["word"] for w in words)
    else:
        transcript = args.text.strip()
        words = None
    if not transcript:
        print(json.dumps({"ok": False, "error": "testo vuoto"}))
        return 1

    spans, frame_ms, labels = align(audio, sr, transcript)
    aligned_words = spans_to_words(spans, transcript, labels)
    payload = {"ok": True, "words": aligned_words, "sr": sr, "frame_ms": frame_ms,
               "text": transcript}
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "words": len(aligned_words), "out": args.out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())