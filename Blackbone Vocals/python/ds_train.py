#!/usr/bin/env python3
"""Blackbone - allenamento voci DiffSinger (solo DiffSinger, non RVC).

Usa il codice DiffSinger (openvpi) gia' incluso in python/diffsinger_engine/DiffSinger:
prepara il dataset, lo binarizza e allena il modello acustico (FastSpeech o diffusione)
e il modello di varianza (durata, pitch, energia).

Comandi (output JSON una riga per evento):
  status
  prepare --root <cartella dataset> --name <voce> [--text "fonemi"] [--lang it]
  config  --name <voce> [--steps N] [--arch diffusion|fastspeech]
  binarize --name <voce> [--task acoustic|variance]
  train   --name <voce> --task acoustic|variance [--steps N]
  vocoder
  voices

Dataset: cartella con file .wav/.flac e un .txt con lo stesso nome.
Il .txt contiene i FONEMI separati da spazio (es. "k i a o"); se contiene parole
normali si usa il fonemizzatore italiano di Blackbone. Le durate dei fonemi sono
stimate (distribuzione proporzionale): per un allineamento al millisecondo serve
etichettare a mano (vLabeler/Praat) e mettere le durate nel .txt come "fonema:durata".
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE / "diffsinger_engine" / "DiffSinger"
VOICES = HERE / "checkpoints" / "voices"
VOCODER_REL = "checkpoints/pc_nsf_hifigan_44.1k_hop512_128bin_2025.02/model.ckpt"
VOCODER_URL = ("https://huggingface.co/OpenTalker/DiffSinger/resolve/main/"
               "pc_nsf_hifigan_44.1k_hop512_128bin_2025.02.zip")

AUDIO_EXT = (".wav", ".flac", ".mp3", ".m4a", ".ogg", ".opus")
# pesi per stimare la durata: vocali piu' lunghe, consonanti piu' corte
_DUR_W = {"AP": 0.25, "SP": 0.25}


def emit(**kw) -> None:
    sys.stdout.write(json.dumps(kw, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def say(msg: str, pct: float | None = None) -> None:
    emit(status="progress", message=msg, progress=pct)


def voice_dir(name: str) -> Path:
    safe = re.sub(r"[^\w\-. ]+", "_", str(name or "").strip()) or "voce"
    return VOICES / safe


def cfg_path(name: str, task: str) -> Path:
    return voice_dir(name) / ("config_%s.yaml" % task)


def is_phoneme_line(text: str) -> bool:
    """Vero se il testo e' gia' una sequenza di fonemi (es. 'k i a o'), non parole normali."""
    toks = text.split()
    if len(toks) < 2:
        return False
    if not all(re.fullmatch(r"[A-Za-z0-9@.\-]+", t) for t in toks):
        return False
    return all(len(t) <= 2 for t in toks) and any(len(t) == 1 for t in toks)


def parse_line(text: str):
    """-> (fonemi, durate opzionali). Accetta 'a b c' oppure 'a:0.1 b:0.2'."""
    toks = text.split()
    ph, dur = [], []
    for t in toks:
        if ":" in t:
            p, d = t.rsplit(":", 1)
            try:
                dur.append(float(d))
            except ValueError:
                p, d = t, None
                dur.append(None)
            ph.append(p)
        else:
            ph.append(t)
            dur.append(None)
    return ph, dur


def phonemize(text: str) -> list[str]:
    """Testo libero -> fonemi (usa il fonemizzatore italiano di neural_sing)."""
    sys.path.insert(0, str(HERE))
    try:
        import neural_sing as ns
        py2ph = ns.load_py2ph(HERE / 'diffsinger_engine' / 'DiffSinger-orig')
        out: list[str] = []
        for w in text.split():
            ph, melisma = ns.lyric_to_phones(w, py2ph, "it")
            if melisma:
                continue
            out.extend(ph)
        return out or ["a"]
    except Exception:
        return ["a"]


def estimate_durations(ph: list[str], total: float):
    w = [_DUR_W.get(p, 1.0 if len(p) == 1 and p in "aeiou" else 0.6) for p in ph]
    s = sum(w) or 1.0
    return [round(total * x / s, 6) for x in w]


def cmd_status() -> int:
    deps = {}
    for mod in ("torch", "yaml", "numpy", "soundfile", "scipy", "h5py", "pytorch_lightning",
                "parselmouth", "pycwt", "sklearn", "textgrid", "g2pM", "pypinyin", "click"):
        try:
            __import__(mod)
            deps[mod] = True
        except Exception:
            deps[mod] = False
    voices = []
    if VOICES.is_dir():
        for d in sorted(VOICES.iterdir()):
            if not d.is_dir():
                continue
            info = {}
            try:
                info = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            except Exception:
                info = {}
            voices.append({
                "name": d.name,
                "items": info.get("items", 0),
                "seconds": round(float(info.get("seconds", 0)), 1),
                "arch": info.get("arch", "diffusion"),
                "binary": (d / "binary").is_dir(),
                "acoustic": (d / "acoustic.done").is_file(),
                "variance": (d / "variance.done").is_file(),
                "dictionary": (d / "dictionary.txt").is_file(),
            })
    emit(status="done", ok=True, repo=str(REPO), repo_ok=REPO.is_dir(),
         vocoder=(REPO / VOCODER_REL).is_file(), deps=deps, voices=voices)
    return 0


def cmd_vocoder() -> int:
    import urllib.request
    import zipfile
    dst = REPO / VOCODER_REL
    if dst.is_file():
        emit(status="done", ok=True, vocoder=str(dst), already=True)
        return 0
    zpath = REPO / "checkpoints" / "pc_nsf_hifigan.zip"
    zpath.parent.mkdir(parents=True, exist_ok=True)
    say("Scarico il vocoder DiffSinger (~50 MB)...", 0.1)
    req = urllib.request.Request(VOCODER_URL, headers={"User-Agent": "BlackboneVocals/1.0"})
    with urllib.request.urlopen(req, timeout=180) as r, open(zpath, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            done += len(b)
            if total:
                say("Vocoder: %d%%" % (100 * done // total), 0.1 + 0.8 * done / total)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(REPO / "checkpoints")
    zpath.unlink(missing_ok=True)
    if not dst.is_file():
        emit(status="error", message="Vocoder estratto ma non trovato: %s" % dst)
        return 1
    emit(status="done", ok=True, vocoder=str(dst))
    return 0


def cmd_prepare(args) -> int:
    root = Path(args.root).expanduser().resolve()
    if not root.is_dir():
        emit(status="error", message="Cartella dataset non trovata: %s" % root)
        return 1
    vdir = voice_dir(args.name)
    raw = vdir / "raw"
    wav_dir = raw / "wavs"
    wav_dir.mkdir(parents=True, exist_ok=True)
    files = [p for p in sorted(root.rglob("*")) if p.suffix.lower() in AUDIO_EXT]
    if not files:
        emit(status="error", message="Nessun file audio in %s" % root)
        return 1
    import numpy as np
    import soundfile as sf
    import scipy.signal as sig

    rows, phonemes, total_sec, done = [], set(), 0.0, 0
    for p in files:
        txt = p.with_suffix(".txt")
        raw_text = args.text or (txt.read_text(encoding="utf-8").strip() if txt.is_file() else "")
        raw_text = " ".join(raw_text.split())
        if not raw_text:
            say("Salto %s (nessun testo)" % p.name)
            continue
        ph, dur = parse_line(raw_text)
        if not is_phoneme_line(raw_text):
            ph = phonemize(raw_text)
            dur = [None] * len(ph)
        try:
            x, fs = sf.read(str(p), dtype="float32", always_2d=True)
            x = x.mean(axis=1)
            if fs != 44100:
                g = np.gcd(int(fs), 44100)
                x = sig.resample_poly(x, 44100 // g, fs // g).astype(np.float32)
            peak = float(np.abs(x).max())
            if peak > 0.99:
                x = x / peak * 0.99
            sf.write(str(wav_dir / (p.stem + ".wav")), x, 44100, subtype="PCM_16")
        except Exception as e:  # noqa: BLE001
            say("Salto %s (%s)" % (p.name, e))
            continue
        if any(d is None for d in dur):
            dur = estimate_durations(ph, len(x) / 44100.0)
        rows.append((p.stem, " ".join(ph), " ".join("%g" % d for d in dur)))
        phonemes.update(ph)
        total_sec += len(x) / 44100.0
        done += 1
        if done % 5 == 0:
            say("Preparati %d/%d audio" % (done, len(files)), 0.1 + 0.8 * done / max(1, len(files)))
    if not rows:
        emit(status="error", message="Nessun audio con testo valido nel dataset.")
        return 1
    with open(raw / "transcriptions.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "ph_seq", "ph_dur"])
        w.writerows(rows)
    (vdir / "dictionary.txt").write_text(
        "".join("%s\t%s\n" % (p, p) for p in sorted(phonemes | {"AP", "SP"})), encoding="utf-8")
    (vdir / "meta.json").write_text(json.dumps({
        "name": args.name, "items": len(rows), "seconds": round(total_sec, 1),
        "root": str(root), "phonemes": len(phonemes), "created": time.strftime("%Y-%m-%d %H:%M:%S"),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    say("Dataset pronto: %d audio, %.1f s, %d fonemi" % (len(rows), total_sec, len(phonemes)), 1.0)
    emit(status="done", ok=True, voice=args.name, items=len(rows), seconds=round(total_sec, 1),
         raw=str(raw), dictionary=str(vdir / "dictionary.txt"))
    return 0


def write_config(name: str, task: str, steps: int, arch: str = "diffusion") -> Path:
    import yaml
    vdir = voice_dir(name)
    base = REPO / "configs" / ("acoustic.yaml" if task == "acoustic" else "variance.yaml")
    cfg = yaml.safe_load(base.read_text(encoding="utf-8")) or {}
    cfg["datasets"] = [{
        "raw_data_dir": str(vdir / "raw"),
        "speaker": name,
        "language": "default",
        "spk_id": 0,
    }]
    cfg["dictionaries"] = {"default": str(vdir / "dictionary.txt")}
    cfg["binary_data_dir"] = str(vdir / "binary")
    cfg["vocoder_ckpt"] = VOCODER_REL
    cfg["use_spk_id"] = False
    cfg["num_spk"] = 1
    cfg["num_lang"] = 1
    cfg["use_lang_id"] = False
    cfg["max_updates"] = int(steps)
    cfg["val_check_interval"] = max(500, int(steps) // 10)
    cfg["num_ckpt_keep"] = 4
    cfg["permanent_ckpt_start"] = int(steps)
    cfg["permanent_ckpt_interval"] = max(1000, int(steps) // 2)
    cfg["ds_workers"] = 0
    cfg["binarization_args"] = dict(cfg.get("binarization_args") or {}, num_workers=0)
    if task == "acoustic":
        # fastspeech = solo FastSpeech2 (un passaggio, veloce); diffusion = shallow diffusion (piu' ricca)
        cfg["use_shallow_diffusion"] = (arch == "diffusion")
        cfg["use_variance_scaling"] = (arch == "diffusion")
    out = cfg_path(name, task)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return out


def cmd_config(args) -> int:
    vdir = voice_dir(args.name)
    if not (vdir / "raw" / "transcriptions.csv").is_file():
        emit(status="error", message="Manca raw/transcriptions.csv: esegui prima 'prepare'.")
        return 1
    a = write_config(args.name, "acoustic", args.steps, args.arch)
    v = write_config(args.name, "variance", args.steps, args.arch)
    meta = vdir / "meta.json"
    if meta.is_file():
        try:
            j = json.loads(meta.read_text(encoding="utf-8"))
            j["arch"] = args.arch
            meta.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    emit(status="done", ok=True, acoustic=str(a), variance=str(v), arch=args.arch)
    return 0


def run_script(script: str, cfg: Path, label: str, exp_name: str = '') -> int:
    if not (REPO / script).is_file():
        emit(status="error", message="Script non trovato: %s" % (REPO / script))
        return 1
    cmd = [sys.executable, str(REPO / script), "--config", str(cfg)]
    if exp_name:
        cmd += ["--exp_name", exp_name]
    say("Avvio %s" % label, 0.05)
    env = os.environ.copy()
    env.update({"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
                "PYTHONPATH": str(REPO)})
    proc = subprocess.Popen(cmd, cwd=str(REPO), env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail: list[str] = []
    for line in proc.stdout:  # type: ignore[union-attr]
        line = line.rstrip()
        if not line:
            continue
        tail.append(line)
        tail = tail[-12:]
        low = line.lower()
        if "step" in low or "epoch" in low or "it/s" in low or "loss" in low or "saved" in low:
            say(line[:160])
    proc.wait()
    if proc.returncode != 0:
        emit(status="error", message="%s uscito con codice %d\n%s"
             % (label, proc.returncode, "\n".join(tail[-8:])))
        return 1
    return 0


def cmd_binarize(args) -> int:
    cfg = cfg_path(args.name, args.task)
    if not cfg.is_file():
        emit(status="error", message="Manca il config: esegui prima 'config'.")
        return 1
    exp = "voices/%s" % args.name if args.task == "acoustic" else "voices/%s_var" % args.name
    rc = run_script("scripts/binarize.py", cfg, "binarizzazione (%s)" % args.task, exp)
    if rc == 0:
        (voice_dir(args.name) / ("%s.binarized" % args.task)).touch()
        emit(status="done", ok=True, task=args.task)
    return rc


def cmd_train(args) -> int:
    cfg = cfg_path(args.name, args.task)
    if not cfg.is_file():
        emit(status="error", message="Manca il config: esegui prima 'config'.")
        return 1
    exp = "voices/%s" % args.name if args.task == "acoustic" else "voices/%s_var" % args.name
    rc = run_script("scripts/train.py", cfg, "allenamento %s" % args.task, exp)
    if rc == 0:
        (voice_dir(args.name) / ("%s.done" % args.task)).touch()
        emit(status="done", ok=True, task=args.task, exp="voices/%s" % args.name)
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["status", "prepare", "config", "binarize", "train", "vocoder", "voices"])
    ap.add_argument("--root", default="")
    ap.add_argument("--name", default="voce")
    ap.add_argument("--text", default="")
    ap.add_argument("--task", default="acoustic", choices=["acoustic", "variance"])
    ap.add_argument("--steps", type=int, default=20000)
    ap.add_argument("--arch", default="diffusion", choices=["diffusion", "fastspeech"])
    args = ap.parse_args()
    if args.cmd in ("status", "voices"):
        return cmd_status()
    if args.cmd == "vocoder":
        return cmd_vocoder()
    if not REPO.is_dir():
        emit(status="error", message="Codice DiffSinger non trovato in %s" % REPO)
        return 1
    if args.cmd == "prepare":
        return cmd_prepare(args)
    if args.cmd == "config":
        return cmd_config(args)
    if args.cmd == "binarize":
        return cmd_binarize(args)
    return cmd_train(args)


if __name__ == "__main__":
    sys.exit(main())