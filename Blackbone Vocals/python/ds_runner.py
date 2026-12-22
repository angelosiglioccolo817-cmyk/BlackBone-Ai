#!/usr/bin/env python3
"""Blackbone - inferenza DiffSinger (codice originale MoonInTheRiver).

Lanciato da neural_sing.py come processo separato, con cwd = radice del repo.
Non usa utils.load_ckpt / BaseSVSInfer / pytorch-lightning del repo: su Windows
il loro caricamento checkpoint si rompe (glob + regex con "/" e "\\"), e con
torch recente servono alcune correzioni. Qui e' tutto gestito.

Input  (--in)  : JSON {"phrases":[{"start":sec,"ph":[..],"midi":[..],"dur":[..],"slur":[..]}], "min_len": sec}
Output (--out) : WAV mono 16 bit
Righe di stato su stdout: JSON, una per riga.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import traceback
import types
from pathlib import Path

STAGE = "avvio"

PHONE_LIST = [
    "AP", "SP", "a", "ai", "an", "ang", "ao", "b", "c", "ch", "d", "e", "ei", "en", "eng", "er", "f", "g",
    "h", "i", "ia", "ian", "iang", "iao", "ie", "in", "ing", "iong", "iu", "j", "k", "l", "m", "n", "o",
    "ong", "ou", "p", "q", "r", "s", "sh", "t", "u", "ua", "uai", "uan", "uang", "ui", "un", "uo", "v",
    "van", "ve", "vn", "w", "x", "y", "z", "zh",
]
_CKPT_RE = re.compile(r"^model_ckpt_steps_(\d+)\.ckpt$")


def emit(**kw) -> None:
    sys.stdout.write(json.dumps(kw, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def stage(name: str) -> None:
    global STAGE
    STAGE = name
    emit(status="stage", stage=name)


# ------------------------------------------------------------------ compat shims
def apply_shims() -> None:
    """Il codice del 2022 usa API sparite da numpy / scipy / torch recenti."""
    # open() senza encoding -> su Windows cp1252 e il config.yaml non si legge: forza UTF-8
    import builtins
    _open = builtins.open

    def _utf8_open(file, mode="r", buffering=-1, encoding=None, *a, **k):
        if encoding is None and "b" not in mode:
            encoding = "utf-8"
        return _open(file, mode, buffering, encoding, *a, **k)

    builtins.open = _utf8_open

    import numpy as np

    for name, typ in (("int", int), ("float", float), ("bool", bool), ("object", object),
                      ("complex", complex), ("str", str)):
        try:
            getattr(np, name)
        except AttributeError:
            setattr(np, name, typ)

    import scipy.signal as ss
    if not hasattr(ss, "kaiser"):
        from scipy.signal.windows import kaiser
        ss.kaiser = kaiser

    # pycwt serve solo per l'addestramento (utils/cwt.py lo importa in cima)
    try:
        import pycwt  # noqa: F401
    except Exception:
        m = types.ModuleType("pycwt")
        m.wavelet = types.ModuleType("pycwt.wavelet")
        sys.modules["pycwt"] = m
        sys.modules["pycwt.wavelet"] = m.wavelet

    # moduli usati solo dal training: se mancano li sostituisco con stub vuoti
    class _Stub(types.ModuleType):
        def __getattr__(self, item):
            if item.startswith("__"):
                raise AttributeError(item)
            return type(item, (), {})

    for name in ("h5py", "pytorch_lightning", "parselmouth", "pyloudnorm", "webrtcvad", "skimage",
                 "sklearn", "torchcrf", "textgrid", "g2pM", "pypinyin"):
        try:
            __import__(name)
        except Exception:
            sys.modules[name] = _Stub(name)

    try:
        import librosa  # noqa: F401
    except Exception as e:  # librosa rotto: serve solo per import, non per inferenza
        emit(status="warn", message=f"librosa non importa ({str(e)[:100]}): uso uno stub")
        sys.modules["librosa"] = types.ModuleType("librosa")

    import torch
    try:
        import torch.onnx.operators  # noqa: F401
    except Exception:
        ops = types.ModuleType("torch.onnx.operators")
        ops.shape_as_tensor = lambda x: torch.tensor(x.shape)
        ops.reshape_from_tensor_shape = lambda x, shape: x.reshape(shape.tolist() if hasattr(shape, "tolist") else shape)
        sys.modules["torch.onnx.operators"] = ops
        try:
            import torch.onnx as _o
            _o.operators = ops
        except Exception:
            pass

    # i vecchi .ckpt contengono oggetti python: torch>=2.6 li rifiuta di default
    _orig_load = torch.load

    def _load(*a, **k):
        k.setdefault("weights_only", False)
        try:
            return _orig_load(*a, **k)
        except TypeError:
            k.pop("weights_only", None)
            return _orig_load(*a, **k)

    torch.load = _load


# ------------------------------------------------------------------ helpers
def latest_ckpt(folder: Path) -> Path:
    best, best_n = None, -1
    for f in folder.iterdir():
        m = _CKPT_RE.match(f.name)
        if m and int(m.group(1)) > best_n:
            best, best_n = f, int(m.group(1))
    if best is None:
        raise FileNotFoundError(f"Nessun model_ckpt_steps_*.ckpt in {folder}")
    return best


def load_prefixed(model, folder: Path, prefix: str = "model"):
    import torch
    ck = latest_ckpt(folder)
    sd = torch.load(str(ck), map_location="cpu")["state_dict"]
    sd = {k[len(prefix) + 1:]: v for k, v in sd.items() if k.startswith(prefix + ".")}
    model.load_state_dict(sd, strict=True)
    return ck.name


# ------------------------------------------------------------------ main work
def run(args) -> int:
    repo = Path(args.repo).resolve()
    os.chdir(repo)
    sys.path.insert(0, str(repo))

    stage("compat")
    apply_shims()
    import numpy as np
    import torch
    import yaml

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    if dev == "cuda":
        emit(status="info", message=f"GPU: {torch.cuda.get_device_name(0)} (torch {torch.__version__}, CUDA {torch.version.cuda})")
    else:
        emit(status="info", message=f"ATTENZIONE: uso la CPU (torch {torch.__version__}, build CUDA={torch.version.cuda}): lento. Lancia fix_gpu.bat")

    stage("config")
    from utils.hparams import hparams, set_hparams
    exp = args.exp
    set_hparams(config=f"checkpoints/{exp}/config.yaml", exp_name=exp, print_hparams=False)

    stage("import modello")
    from utils.text_encoder import TokenTextEncoder
    from usr.diff.shallow_diffusion_tts import GaussianDiffusion
    from usr.diff.net import DiffNet

    ph_encoder = TokenTextEncoder(None, vocab_list=PHONE_LIST, replace_oov=",")
    if hparams["diff_decoder_type"] != "wavenet":
        raise RuntimeError("Config con diff_decoder_type=%s non supportato" % hparams["diff_decoder_type"])

    stage("costruzione modello")
    model = GaussianDiffusion(
        phone_encoder=ph_encoder,
        out_dims=hparams["audio_num_mel_bins"],
        denoise_fn=DiffNet(hparams["audio_num_mel_bins"]),
        timesteps=hparams["timesteps"],
        K_step=hparams["K_step"],
        loss_type=hparams["diff_loss_type"],
        spec_min=hparams["spec_min"],
        spec_max=hparams["spec_max"],
    )
    model.eval()
    stage("caricamento checkpoint acustico")
    name = load_prefixed(model, repo / "checkpoints" / exp, "model")
    model.to(dev)
    emit(status="info", message=f"modello caricato: {name}")

    pe = None
    if hparams.get("pe_enable"):
        stage("caricamento pitch extractor")
        from modules.fastspeech.pe import PitchExtractor
        pe = PitchExtractor()
        load_prefixed(pe, repo / hparams["pe_ckpt"], "model")
        pe.eval().to(dev)

    stage("caricamento vocoder")
    from modules.hifigan.hifigan import HifiGanGenerator
    vdir = repo / hparams.get("vocoder_ckpt", "checkpoints/0109_hifigan_bigpopcs_hop128")
    with open(vdir / "config.yaml", encoding="utf-8") as f:
        vcfg = yaml.safe_load(f)
    vck = latest_ckpt(vdir)
    state = torch.load(str(vck), map_location="cpu")["state_dict"]["model_gen"]
    voc = HifiGanGenerator(vcfg)
    voc.load_state_dict(state, strict=True)
    voc.remove_weight_norm()
    voc.eval().to(dev)
    sr = int(hparams["audio_sample_rate"])
    max_frames = int(hparams.get("max_frames", 8000))
    emit(status="info", message="vocoder pronto", sr=sr)

    # ---- input
    score = json.loads(Path(args.inp).read_text(encoding="utf-8"))
    phrases = score["phrases"]
    sp_req = int(score.get("speedup") or 0)
    if sp_req > 0 and int(hparams.get("K_step", 100)) % sp_req == 0:
        hparams["pndm_speedup"] = sp_req
        emit(status="info", message=f"qualita': pndm_speedup={sp_req} ({int(hparams.get('K_step', 100)) // sp_req} passi di diffusione)")
    mode = str(score.get("expr", "light"))
    total = max([p["start"] + float(p.get("len") or sum(p["dur"])) for p in phrases] + [float(score.get("min_len", 0.5))]) + 1.0
    out = np.zeros(int(total * sr) + sr, dtype=np.float32)
    peak_end = 0

    for i, ph in enumerate(phrases):
        stage(f"sintesi frase {i + 1}/{len(phrases)}")
        emit(status="progress", done=i, total=len(phrases))
        tokens = ph_encoder.encode(" ".join(ph["ph"]))
        txt_tokens = torch.LongTensor(tokens)[None, :].to(dev)
        pitch_midi = torch.LongTensor(ph["midi"])[None, :max_frames].to(dev)
        midi_dur = torch.FloatTensor(ph["dur"])[None, :max_frames].to(dev)
        is_slur = torch.LongTensor(ph["slur"])[None, :max_frames].to(dev)
        spk_id = torch.zeros((1, 0), dtype=torch.long, device=dev)
        with torch.no_grad():
            o = model(txt_tokens, spk_id=spk_id, ref_mels=None, infer=True,
                      pitch_midi=pitch_midi, midi_dur=midi_dur, is_slur=is_slur)
            mel = o["mel_out"]
            f0 = pe(mel)["f0_denorm_pred"] if pe is not None else o["f0_denorm"]
            nat = 0
            if mode == "light" and ph.get("pn") and ph.get("f0c") and o.get("mel2ph") is not None and hparams.get("use_nsf"):
                try:
                    f0n, nat = native_f0(f0[0].detach().cpu().numpy(), o["mel2ph"][0].detach().cpu().numpy(), ph)
                    if nat:
                        f0 = torch.as_tensor(f0n, dtype=f0.dtype, device=f0.device).view_as(f0)
                except Exception as e:  # noqa: BLE001
                    nat = 0
                    emit(status="info", message=f"intonazione al vocoder non applicata: {e}")
            c = mel.transpose(2, 1)
            y = voc(c, f0).view(-1) if hparams.get("use_nsf") else voc(c).view(-1)
        wav = y.detach().cpu().numpy().astype(np.float32)
        # il modello decide le durate dei fonemi: riportiamo la frase alla durata scritta nello spartito
        target = float(ph.get("len") or 0.0) or float(sum(ph["dur"]))
        got = len(wav) / sr
        if target > 0.1 and abs(got - target) > max(0.08, 0.06 * target):
            try:
                import librosa
                rate = max(0.5, min(2.0, got / target))
                wav = librosa.effects.time_stretch(wav, rate=rate).astype(np.float32)
                want = int(target * sr)
                wav = wav[:want] if len(wav) > want else np.pad(wav, (0, want - len(wav)))
            except Exception as e:  # noqa: BLE001
                emit(status="info", message=f"stretch non applicato: {e}")
        if ph.get("f0c"):
            try:
                wav = apply_expression(wav, sr, ph["f0c"], mode, native=bool(nat))
            except Exception as e:  # noqa: BLE001
                emit(status="info", message=f"intonazione originale non applicata: {e}")
        a = int(ph["start"] * sr)
        b = a + len(wav)
        if b > len(out):
            out = np.concatenate([out, np.zeros(b - len(out) + sr, dtype=np.float32)])
        out[a:b] += wav
        peak_end = max(peak_end, b)

    stage("scrittura wav")
    out = out[: max(peak_end, int(float(score.get("min_len", 0.5)) * sr))]
    m = float(np.max(np.abs(out))) if len(out) else 0.0
    if m > 1e-6:
        out = out / m * 0.9
    import wave
    pcm = (np.clip(out, -1, 1) * 32767).astype("<i2")
    with wave.open(args.out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    emit(status="done", wav=args.out, sr=sr, seconds=round(len(out) / sr, 2), device=dev)
    return 0


def apply_f0(wav, sr, f0c):
    """Intonazione, volume e brillantezza della voce originale sul canto sintetizzato.
    Senza curva (note scritte a mano) corregge solo gli errori grossi di pitch del modello."""
    import numpy as np
    import pyworld as pw
    x = np.ascontiguousarray(wav.astype(np.float64))
    f0, t = pw.harvest(x, sr, f0_floor=70.0, f0_ceil=1100.0, frame_period=5.0)
    nfr = len(f0)
    mm = np.where(f0 > 0, 69.0 + 12.0 * np.log2(np.maximum(f0, 1.0) / 440.0), np.nan)
    tgt = np.full(nfr, np.nan)
    bri = np.zeros(nfr); dyn = np.zeros(nfr)
    has_bri = has_dyn = False
    for seg in f0c:
        t0, d, base = float(seg["t"]), max(0.05, float(seg["d"])), float(seg["midi"])
        idx = np.where((t >= t0) & (t <= t0 + d))[0]
        if len(idx) == 0:
            continue
        pts = seg.get("pts") or []
        if len(pts) >= 3:
            fr = np.array([q[0] for q in pts]); dv = np.array([q[1] for q in pts])
            tgt[idx] = base + np.interp(t[idx], t0 + fr * d, dv)
        else:  # zona morta: la variazione naturale resta, l'errore grosso (>0.6 semitoni) viene riportato sulla nota
            tgt[idx] = np.clip(mm[idx], base - 0.6, base + 0.6)
        if seg.get("bri") is not None:
            bri[idx] = float(seg["bri"]); has_bri = True
        dy = seg.get("dyn") or []
        if len(dy) >= 3:
            fr = np.array([q[0] for q in dy]); dv = np.array([q[1] for q in dy])
            dyn[idx] = np.interp(t[idx], t0 + fr * d, dv); has_dyn = True
    use = (f0 > 0) & ~np.isnan(tgt)
    new = f0.copy()
    new[use] = 440.0 * 2.0 ** ((tgt[use] - 69.0) / 12.0)
    changed = bool(use.sum() >= 6 and np.nanmax(np.abs(new[use] - f0[use])) > 0.5)
    if not (changed or has_bri or has_dyn):
        return wav
    sp = pw.cheaptrick(x, f0, t, sr)
    ap = pw.d4c(x, f0, t, sr)
    if has_bri:  # brillantezza: shelf sulle alte frequenze dell'inviluppo spettrale
        freqs = np.linspace(0.0, sr / 2.0, sp.shape[1])
        w = 1.0 / (1.0 + np.exp(-(freqs - 2500.0) / 700.0))
        db = np.clip(bri * 1.5, -10.0, 10.0)[:, None]
        sp = sp * 10.0 ** (db * w[None, :] / 10.0)
    out = pw.synthesize(new, sp, ap, sr, 5.0).astype(np.float32)
    if has_dyn:  # volume
        g = 10.0 ** (np.clip(dyn * 0.8, -8.0, 6.0) / 20.0)
        gs = np.interp(np.arange(len(out)) / sr, t, g)
        k = max(1, int(0.04 * sr))
        gs = np.convolve(gs, np.ones(k) / k, mode="same")
        out = out * gs.astype(np.float32)
    if len(out) < len(wav):
        out = np.pad(out, (0, len(wav) - len(out)))
    return out[: len(wav)]


def native_f0(f0_np, m2p_np, ph):
    """Intonazione originale imposta DIRETTAMENTE al vocoder (niente ri-sintesi WORLD): stessa qualita' del modello."""
    import numpy as np
    pn, f0c = ph.get("pn"), ph.get("f0c")
    if not pn or not f0c:
        return f0_np, 0
    pn = np.array(pn, dtype=int)
    idx = m2p_np.astype(int) - 1  # mel2ph e' 1-based, 0 = padding
    ok = (idx >= 0) & (idx < len(pn))
    note_of = np.where(ok, pn[np.clip(idx, 0, len(pn) - 1)], -1)
    out = f0_np.astype(np.float64).copy(); changed = 0
    for k, seg in enumerate(f0c):
        fr = np.where(note_of == k)[0]
        if len(fr) < 3:
            continue
        cur = out[fr]; voiced = cur > 1.0
        nv = int(voiced.sum())
        if nv < 3:
            continue
        base = float(seg["midi"]); pts = seg.get("pts") or []
        mm = 69.0 + 12.0 * np.log2(np.maximum(cur, 1.0) / 440.0)
        if len(pts) >= 3:
            fp = np.array([q[0] for q in pts]); dv = np.array([q[1] for q in pts])
            new_mm = base + np.interp(np.linspace(0.0, 1.0, nv), fp, dv)
            tgt = mm.copy(); tgt[voiced] = new_mm
        else:  # note scritte a mano: tengo la variazione naturale, correggo solo gli errori grossi
            tgt = np.clip(mm, base - 0.6, base + 0.6)
        out[fr] = np.where(voiced, 440.0 * 2.0 ** ((tgt - 69.0) / 12.0), cur)
        changed += nv
    # raccordo morbido tra una nota e l'altra (in semitoni, solo sui tratti cantati)
    v = out > 1.0
    if v.sum() > 8:
        semi = np.where(v, 69.0 + 12.0 * np.log2(np.maximum(out, 1.0) / 440.0), 0.0)
        k = np.array([1.0, 2.0, 3.0, 2.0, 1.0]); k /= k.sum()
        pad = np.pad(semi, 2, mode="edge"); vp = np.pad(v, 2, mode="edge")
        sm = np.convolve(pad, k, mode="valid"); allv = np.convolve(vp.astype(float), np.ones(5), mode="valid") >= 5
        use = v & allv
        out[use] = 440.0 * 2.0 ** ((sm[use] - 69.0) / 12.0)
    return out, changed


def fix_pitch(wav, sr, f0c, tol=0.7):
    """Modalita' leggera: tocca la voce SOLO dove il modello sbaglia nota di piu' di `tol` semitoni."""
    import numpy as np
    import pyworld as pw
    x = np.ascontiguousarray(wav.astype(np.float64))
    f0, t = pw.harvest(x, sr, f0_floor=70.0, f0_ceil=1100.0, frame_period=5.0)
    mm = np.where(f0 > 0, 69.0 + 12.0 * np.log2(np.maximum(f0, 1.0) / 440.0), np.nan)
    ref = np.full(len(f0), np.nan)
    for seg in f0c:
        t0, d, base = float(seg["t"]), max(0.05, float(seg["d"])), float(seg["midi"])
        idx = np.where((t >= t0) & (t <= t0 + d))[0]
        if len(idx) == 0:
            continue
        pts = seg.get("pts") or []
        if len(pts) >= 3:
            fr = np.array([q[0] for q in pts]); dv = np.array([q[1] for q in pts])
            ref[idx] = base + np.interp(t[idx], t0 + fr * d, dv)
        else:
            ref[idx] = base
    voiced = (f0 > 0) & ~np.isnan(ref)
    err = np.where(voiced, mm - ref, 0.0)
    fix = voiced & (np.abs(err) > tol)
    if fix.sum() < max(6, int(0.08 * voiced.sum())):
        return wav  # pochi errori: meglio non ripassare la voce nel vocoder
    new = f0.copy()
    new[fix] = 440.0 * 2.0 ** ((ref[fix] + np.sign(err[fix]) * 0.35 - 69.0) / 12.0)
    sp = pw.cheaptrick(x, f0, t, sr); ap = pw.d4c(x, f0, t, sr)
    out = pw.synthesize(new, sp, ap, sr, 5.0).astype(np.float32)
    if len(out) < len(wav):
        out = np.pad(out, (0, len(wav) - len(out)))
    return out[: len(wav)]


def apply_light(wav, sr, f0c):
    """Volume e brillantezza della voce originale con filtri semplici (nessun vocoder)."""
    import numpy as np
    out = wav.astype(np.float32)
    n = len(out); tt = np.arange(n) / sr
    dyn = np.zeros(n, np.float32); bri = np.zeros(n, np.float32); any_d = any_b = False
    for seg in f0c:
        t0, d = float(seg["t"]), max(0.05, float(seg["d"]))
        a = int(t0 * sr); z = min(n, int((t0 + d) * sr))
        if z <= a:
            continue
        dy = seg.get("dyn") or []
        if len(dy) >= 3:
            fr = np.array([q[0] for q in dy]); dv = np.array([q[1] for q in dy])
            dyn[a:z] = np.interp(tt[a:z], t0 + fr * d, dv); any_d = True
        if seg.get("bri") is not None:
            bri[a:z] = float(seg["bri"]); any_b = True
    k = max(1, int(0.05 * sr)); box = np.ones(k) / k
    if any_b:
        try:
            from scipy.signal import butter, sosfilt
            hp = sosfilt(butter(2, 3000.0 / (sr / 2.0), btype="high", output="sos"), out).astype(np.float32)
            g = np.convolve(10.0 ** (np.clip(bri, -8.0, 8.0) / 20.0) - 1.0, box, mode="same").astype(np.float32)
            out = out + g * hp
        except Exception:  # noqa: BLE001
            pass
    if any_d:
        g = np.convolve(10.0 ** (np.clip(dyn * 0.6, -6.0, 4.0) / 20.0), box, mode="same").astype(np.float32)
        out = out * g
    pk = float(np.max(np.abs(out))) if n else 0.0
    if pk > 0.98:
        out = out * (0.98 / pk)
    return out


def apply_expression(wav, sr, f0c, mode, native=False):
    if mode == "off" or not f0c:
        return wav
    if mode == "full":
        return apply_f0(wav, sr, f0c)
    # naturale: se l'intonazione e' gia' stata imposta al vocoder non serve ri-sintetizzare nulla
    return apply_light(wav if native else fix_pitch(wav, sr, f0c), sr, f0c)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--exp", default="0228_opencpop_ds100_rel")
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    try:
        return run(args)
    except BaseException as e:  # noqa: BLE001
        tb = traceback.format_exc()
        emit(status="error", stage=STAGE, message=f"{type(e).__name__}: {e}", trace=tb[-2500:])
        return 1


if __name__ == "__main__":
    sys.exit(main())
