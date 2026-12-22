"""Genera varianti audio inglesi (SPORE) per confronto. Blackbone Vocals.

Produce più .wav con impostazioni diverse nella cartella di output.
"""
import json
import sys
import wave
from pathlib import Path

import numpy as np

BASE = Path.home() / "Downloads" / "BlackboneModels" / "diffsinger_en"
MODEL = BASE / "SPORE" / "SPORE"
VOC_LOG10 = BASE / "vocoder" / "onnx" / "nsf_hifigan_44.1k_hop512_128bin_2024.02.onnx"
VOC_LOGE = BASE / "vocoder" / "onnx_loge" / "nsf_hifigan_44.1k_hop512_128bin_2024.02.onnx"

SR = 44100
HOP = 512
FRAME = HOP / SR
VOWELS = {"aa","ae","ah","ao","aw","ax","ay","eh","er","ey","ih","iy","ow","oy","uh","uw"}

# frase di prova con melodia
PHRASE = [
    (0.0, 1.0, 60, "never"),
    (1.0, 1.0, 62, "gonna"),
    (2.0, 1.0, 64, "give"),
    (3.0, 1.0, 62, "you"),
    (4.0, 2.0, 60, "up"),
]


def g2p(word):
    import cmudict
    d = cmudict.dict()
    w = word.lower().strip()
    return [p.rstrip("0123456789") for p in d[w][0]] if w in d else ["ah"]


def build():
    import onnxruntime as ort
    raw = json.loads((MODEL / "dsmain" / "phonemes.json").read_text(encoding="utf-8"))
    n2t = {k: int(v) for k, v in raw.items() if isinstance(v, int)}
    spb = 60.0 / 120.0
    tokens, ph_dur, f0f = [], [], []
    for start, ln, midi, lyric in PHRASE:
        dur = max(0.05, ln * spb)
        ph = [p if p in n2t else "ah" for p in g2p(lyric)] or ["ah"]
        wts = [2.0 if p in VOWELS else 1.0 for p in ph]
        tot = sum(wts) or 1.0
        hz = 440.0 * (2 ** ((midi - 69) / 12))
        for p, w in zip(ph, wts):
            nf = max(1, int(round(dur * w / tot / FRAME)))
            tokens.append(n2t[p]); ph_dur.append(nf); f0f.extend([hz] * nf)
    tokens = np.array(tokens, np.int64)[None]
    durations = np.array(ph_dur, np.int64)[None]
    nf = int(durations.sum())
    f0 = np.array(f0f[:nf], np.float32)[None]
    if f0.shape[1] < nf:
        f0 = np.concatenate([f0, np.full((1, nf - f0.shape[1]), f0[0, -1], np.float32)], 1)
    return tokens, durations, f0, nf


def synth(ort, tokens, durations, f0, nf, voc_path, steps, depth):
    zeros = np.zeros((1, nf), np.float32); ones = np.ones((1, nf), np.float32)
    s = ort.InferenceSession(str(MODEL / "dsmain" / "acoustic.onnx"), providers=["CPUExecutionProvider"])
    mel = s.run(["mel"], {"tokens": tokens, "durations": durations, "f0": f0,
        "energy": ones, "breathiness": zeros, "voicing": ones, "tension": zeros,
        "gender": zeros, "velocity": zeros, "depth": np.array(depth, np.float32),
        "steps": np.array(steps, np.int64)})[0]
    v = ort.InferenceSession(str(voc_path), providers=["CPUExecutionProvider"])
    return v.run(["waveform"], {"mel": mel, "f0": f0})[0][0].astype(np.float32)


def post(y, lp, norm, cut=0.0, cutf=3000.0):
    if lp:
        from scipy.signal import butter, lfilter
        b, a = butter(2, lp / (SR / 2), btype="low")
        y = lfilter(b, a, y).astype(np.float32)
    if cut:
        from scipy.signal import iirpeak, lfilter
        b, a = iirpeak(cutf / (SR / 2), Q=1.0)
        y = (y - cut * lfilter(b, a, y)).astype(np.float32)
    m = float(np.max(np.abs(y))) or 1.0
    return (y * (norm / m)).astype(np.float32)


def write(path, y):
    pcm = (np.clip(y, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())


def main():
    import onnxruntime as ort
    outdir = BASE / "test_variants2"
    outdir.mkdir(parents=True, exist_ok=True)
    tokens, durations, f0, nf = build()
    variants = [
        ("I_depth06_lp4k",        VOC_LOG10, 32, 0.6, 4000, 0.7, 0.0, 3000),
        ("J_depth06_lp3k",        VOC_LOG10, 32, 0.6, 3000, 0.7, 0.0, 3000),
        ("K_depth06_lp5k",        VOC_LOG10, 32, 0.6, 5000, 0.7, 0.0, 3000),
        ("L_depth06_lp4k_cut3k",  VOC_LOG10, 32, 0.6, 4000, 0.7, 0.6, 3000),
        ("M_depth06_lp3k_cut3k",  VOC_LOG10, 32, 0.6, 3000, 0.7, 0.6, 3000),
        ("N_depth06_lp2p5k",      VOC_LOG10, 32, 0.6, 2500, 0.7, 0.0, 3000),
        ("O_depth06_lp4k_steps64",VOC_LOG10, 64, 0.6, 4000, 0.7, 0.0, 3000),
        ("P_depth06_lp4k_cut2k5", VOC_LOG10, 32, 0.6, 4000, 0.7, 0.7, 2500),
    ]
    for name, voc, steps, depth, lp, norm, cut, cutf in variants:
        y = synth(ort, tokens, durations, f0, nf, voc, steps, depth)
        y = post(y, lp, norm, cut, cutf)
        write(outdir / (name + ".wav"), y)
        S = np.abs(np.fft.rfft(y * np.hanning(len(y)))); fr = np.fft.rfftfreq(len(y), 1 / SR)
        cent = int((S * fr).sum() / S.sum())
        print(f"{name}: centroid={cent}Hz peak={abs(y).max():.2f}")
    print("CARTELLA:", outdir)


if __name__ == "__main__":
    main()