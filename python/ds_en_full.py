"""Runner ONNX DiffSinger inglese — pipeline COMPLETA (SPORE/OpenVPI).

Catena: g2p cmudict -> linguistic -> dur -> pitch (f0 naturale) -> variance
(breathiness/energia/voicing/tension) -> acoustic (mel) -> nsf_hifigan (waveform).

Usa i modelli pitch e variance (mai usati nei runner precedenti): produce f0
naturale e dinamica, non il tono piatto "hard disk".
"""
import argparse
import json
import wave
from pathlib import Path

import numpy as np

VOWELS = {"aa","ae","ah","ao","aw","ax","ay","eh","er","ey","ih","iy","ow","oy","uh","uw"}


def g2p_word(word):
    import cmudict
    d = cmudict.dict()
    w = word.lower().strip()
    if w in d:
        return [p.rstrip("0123456789") for p in d[w][0]]
    return ["ah"]


def shape_f0(f0, spans, sr=44100, hop=512, vib_cents=18.0, vib_rate=5.4):
    f = np.asarray(f0, dtype=np.float64).copy()
    n = len(f)
    if n == 0:
        return f.astype(np.float32)
    ft = hop/sr
    for a, b, hz in spans:
        L = b-a
        if L <= 1:
            continue
        t = np.arange(L)*ft
        ramp = np.clip((t-0.16)/0.22, 0.0, 1.0)
        cents = vib_cents*ramp*np.sin(2.0*np.pi*vib_rate*t)
        f[a:b] = hz*(2.0**(cents/1200.0))
    k = max(1, int(0.035/ft))
    if k > 1 and n > k:
        f = np.convolve(f, np.ones(k)/k, mode="same")
    if n > 4:
        f *= np.linspace(1.0, 0.96, n)
    return f.astype(np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--vocoder", required=True)
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--steps", type=int, default=32)
    ap.add_argument("--depth", type=float, default=0.5)
    ap.add_argument("--lp", type=int, default=8000)
    args = ap.parse_args()

    import onnxruntime as ort

    md = Path(args.model)
    name2token = {k: int(v) for k, v in json.loads((md/"dsmain"/"phonemes.json").read_text(encoding="utf-8")).items()}
    acoustic_path = md/"dsmain"/"acoustic.onnx"
    ling_path = md/"dsmain"/"linguistic.onnx"
    dur_path = md/"dsdur"/"dur.onnx"
    pitch_path = md/"dspitch"/"pitch.onnx"
    var_path = md/"dsvariance"/"variance.onnx"

    score = json.loads(Path(args.inp).read_text(encoding="utf-8-sig"))
    bpm = float(score.get("bpm") or 120)
    spb = 60.0/bpm
    notes = sorted(score.get("notes") or [], key=lambda n: float(n.get("start", 0.0)))
    if not notes:
        raise SystemExit("Nessuna nota")

    sr, hop = 44100, 512
    fl = hop/sr

    # per-word (nota) tokens + durate stimate in frame
    words = []
    for n in notes:
        lyric = str(n.get("lyric") or "ah")
        midi = float(n.get("midi", 60.0))
        dur = max(0.05, float(n.get("len", 0.5))*spb)
        ph = g2p_word(lyric)
        ph = [p if p in name2token else "ah" for p in ph] or ["ah"]
        nf = max(1, int(round(dur/fl)))
        words.append(dict(ph=ph, midi=midi, nf=nf))

    tokens = [name2token[p] for w in words for p in w["ph"]]
    word_div = [len(w["ph"]) for w in words]
    word_dur = [w["nf"] for w in words]
    ph_midi = [w["midi"] for w in words for _ in w["ph"]]
    note_midi = [w["midi"] for w in words]
    note_dur = [w["nf"] for w in words]
    n_notes = len(words)
    total_frames = int(sum(note_dur))

    tokens_a = np.array(tokens, np.int64)[None]
    word_div_a = np.array(word_div, np.int64)[None]
    word_dur_a = np.array(word_dur, np.int64)[None]
    ph_midi_a = np.array(ph_midi, np.int64)[None]
    note_midi_a = np.array(note_midi, np.float32)[None]
    note_rest_a = np.zeros((1, n_notes), bool)
    note_dur_a = np.array(note_dur, np.int64)[None]
    steps = np.array(args.steps, np.int64)
    depth = np.array(args.depth, np.float32)

    # 1) linguistic
    ling = ort.InferenceSession(str(ling_path), providers=["CPUExecutionProvider"])
    enc, xmasks = ling.run(["encoder_out", "x_masks"],
                           {"tokens": tokens_a, "word_div": word_div_a, "word_dur": word_dur_a})

    # 2) dur -> ph_dur (frame per token), poi normalizza a total_frames
    dur = ort.InferenceSession(str(dur_path), providers=["CPUExecutionProvider"])
    ph_dur = dur.run(["ph_dur_pred"], {"encoder_out": enc, "x_masks": xmasks, "ph_midi": ph_midi_a})[0][0]
    ph_dur = np.maximum(1, np.round(ph_dur)).astype(np.int64)
    # adjust to total_frames
    diff = total_frames - int(ph_dur.sum())
    if diff != 0 and len(ph_dur):
        i = int(np.argmax(ph_dur))
        ph_dur[i] = max(1, ph_dur[i] + diff)
    ph_dur_a = ph_dur[None]

    # encoder_out a livello FRAME (ripetuto per ph_dur): pitch/variance lo vogliono così
    enc_frames = np.repeat(enc[0], ph_dur, axis=0)[None].astype(np.float32)

    # 3) pitch -> f0 naturale (frame)
    hz0 = 440.0*2**((np.array(note_midi)-69)/12)
    f0_init = np.concatenate([np.full(w["nf"], hz0[i], np.float32) for i, w in enumerate(words)])[:total_frames]
    if len(f0_init) < total_frames:
        f0_init = np.concatenate([f0_init, np.full(total_frames-len(f0_init), f0_init[-1], np.float32)])
    pitch = ort.InferenceSession(str(pitch_path), providers=["CPUExecutionProvider"])
    f0 = pitch.run(["pitch_pred"], {
        "encoder_out": enc_frames, "ph_dur": ph_dur_a,
        "note_midi": note_midi_a, "note_rest": note_rest_a, "note_dur": note_dur_a,
        "pitch": f0_init[None], "expr": np.zeros((1, total_frames), np.float32),
        "retake": np.zeros((1, total_frames), bool), "steps": steps})[0][0]
    f0 = np.asarray(f0, np.float32)
    if f0.shape[0] < total_frames:
        f0 = np.concatenate([f0, np.full(total_frames-f0.shape[0], f0[-1], np.float32)])
    f0 = f0[:total_frames]
    spans = []
    acc = 0
    for i, w in enumerate(words):
        spans.append((acc, acc+w["nf"], float(hz0[i])))
        acc += w["nf"]
    f0 = shape_f0(f0, spans, sr, hop)

    # 4) variance -> energy/breathiness/voicing/tension
    var = ort.InferenceSession(str(var_path), providers=["CPUExecutionProvider"])
    ones = np.ones((1, total_frames), np.float32)
    zeros = np.zeros((1, total_frames), np.float32)
    en, br, vo, te = var.run(["energy_pred", "breathiness_pred", "voicing_pred", "tension_pred"], {
        "encoder_out": enc_frames, "ph_dur": ph_dur_a, "pitch": f0[None],
        "energy": ones, "breathiness": zeros, "voicing": ones, "tension": zeros,
        "retake": np.zeros((1, total_frames, 4), bool), "steps": steps})

    # 5) acoustic -> mel
    ac = ort.InferenceSession(str(acoustic_path), providers=["CPUExecutionProvider"])
    mel = ac.run(["mel"], {
        "tokens": tokens_a, "durations": ph_dur_a, "f0": f0[None],
        "energy": en, "breathiness": br, "voicing": vo, "tension": te,
        "gender": zeros, "velocity": zeros, "depth": depth, "steps": steps})[0]

    # 6) vocoder
    vs = ort.InferenceSession(args.vocoder, providers=["CPUExecutionProvider"])
    y = np.asarray(vs.run(["waveform"], {"mel": mel, "f0": f0[None]})[0][0], np.float32)
    try:
        from scipy.signal import butter, lfilter
        if args.lp:
            b, a = butter(2, args.lp/(sr/2), btype="low")
            y = lfilter(b, a, y).astype(np.float32)
    except Exception:
        pass
    m = float(np.max(np.abs(y))) or 1.0
    y = (y*(0.7/m)).astype(np.float32)
    pcm = (np.clip(y, -1, 1)*32767).astype("<i2")
    with wave.open(args.out, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(pcm.tobytes())
    print(json.dumps({"ok": True, "wav": args.out, "seconds": round(len(y)/sr, 2),
                      "frames": total_frames, "f0_std": round(float(np.std(f0)), 2)}))


if __name__ == "__main__":
    main()