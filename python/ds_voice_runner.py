#!/usr/bin/env python3
"""Blackbone - fa cantare una voce DiffSinger allenata (inferenza openvpi).

Input  (--in)  : JSON con "phrases": [{"start":sec,"ph":[..],"midi":[..],"dur":[..],"len":sec}]
Output (--out) : WAV mono

Due stadi:
  1) modello di varianza (voices/<nome>_var) -> durata, pitch, energia
  2) modello acustico (voices/<nome>) + vocoder -> WAV
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE / "diffsinger_engine" / "DiffSinger"
VOICES = HERE / "checkpoints" / "voices"

STAGE = "avvio"


def emit(**kw) -> None:
    sys.stdout.write(json.dumps(kw, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def stage(name: str) -> None:
    global STAGE
    STAGE = name
    emit(status="stage", stage=name)


def note_name(midi: float) -> str:
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    m = int(round(float(midi)))
    return "%s%d" % (names[m % 12], m // 12 - 1)


def build_params(score: dict) -> list[dict]:
    params = []
    for i, ph in enumerate(sorted(score.get("phrases") or [], key=lambda p: float(p["start"]))):
        phones = ph.get("ph") or []
        if not phones:
            continue
        midi = ph.get("midi") or []
        dur = ph.get("dur") or []
        if len(midi) != len(phones) or len(dur) != len(phones):
            n = len(phones)
            midi = (midi + [60] * n)[:n]
            dur = (dur + [0.2] * n)[:n]
        # i valori di "dur" sono gia' in secondi; midi <= 0 = pausa
        notes = [('rest' if float(m) <= 0 else note_name(m)) for m in midi]
        durs = [round(max(0.02, float(d)), 4) for d in dur]
        params.append({
            "item_name": "seg%03d" % i,
            "text": " ".join(phones),
            "ph_seq": " ".join(phones),
            "ph_num": str(len(phones)),
            "note_seq": " ".join(notes),
            "note_dur": " ".join("%g" % d for d in durs),
        })
    return params


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--exp", required=True, help="nome voce in checkpoints/voices")
    ap.add_argument("--in", dest="inp", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    exp = args.exp.strip("/")
    vdir = VOICES / exp
    if not (vdir / "config.yaml").is_file():
        emit(status="error", stage=STAGE,
             message="Voce '%s' non pronta: manca checkpoints/voices/%s/config.yaml "
                     "(esegui prepare, config, binarize, train)." % (exp, exp))
        return 1
    if not (REPO / "checkpoints" / ("voices/%s_var" % exp) / "config.yaml").is_file():
        emit(status="error", stage=STAGE,
             message="Manca il modello di varianza (voices/%s_var): allena anche la varianza." % exp)
        return 1

    score = json.loads(Path(args.inp).read_text(encoding="utf-8"))
    params = build_params(score)
    if not params:
        emit(status="error", stage=STAGE, message="Nessun segmento da sintetizzare.")
        return 1

    os.chdir(REPO)
    sys.path.insert(0, str(REPO))
    stage("varianza")
    sys.argv = [sys.argv[0], "--exp_name", "voices/%s_var" % exp, "--infer"]
    from utils.hparams import set_hparams
    set_hparams()
    from inference.ds_variance import DiffSingerVarianceInfer

    tmp = Path(tempfile.mkdtemp(prefix="bb-dsv-"))
    var_dir = tmp / "var"
    var_dir.mkdir(parents=True, exist_ok=True)
    vi = DiffSingerVarianceInfer(predictions=set())
    vi.run_inference(params, out_dir=var_dir, title="seg", num_runs=1, seed=0)
    ds_files = sorted(var_dir.glob("*.ds"))
    if not ds_files:
        emit(status="error", stage=STAGE, message="Il modello di varianza non ha prodotto il file .ds")
        return 1

    stage("acustico")
    out_dir = tmp / "wav"
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(REPO / "scripts" / "infer.py"), "acoustic", str(ds_files[0]),
           "--exp", "voices/%s" % exp, "--out", str(out_dir), "--title", "seg"]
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
        tail = tail[-10:]
        low = line.lower()
        if "save" in low or "sampling" in low or "model" in low or "vocoder" in low:
            emit(status="info", message=line[:160])
    proc.wait()
    if proc.returncode != 0:
        emit(status="error", stage=STAGE,
             message="inferenza acustica fallita (codice %d)\n%s" % (proc.returncode, "\n".join(tail[-6:])))
        return 1
    wavs = sorted(out_dir.glob("*.wav"))
    if not wavs:
        emit(status="error", stage=STAGE, message="Il modello acustico non ha scritto il WAV")
        return 1
    shutil.copyfile(wavs[0], args.out)
    shutil.rmtree(tmp, ignore_errors=True)
    emit(status="done", wav=args.out, engine="diffsinger", voice=exp,
         seconds=round(len(params), 2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BaseException as e:  # noqa: BLE001
        emit(status="error", stage=STAGE, message="%s: %s" % (type(e).__name__, e),
             trace=traceback.format_exc()[-1500:])
        sys.exit(1)