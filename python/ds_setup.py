#!/usr/bin/env python3
"""Blackbone - prepara il motore neurale (DiffSinger originale + modelli).

Cosa installa (una volta sola):
  python/diffsinger_engine/DiffSinger-orig/         codice MoonInTheRiver/DiffSinger
      checkpoints/0228_opencpop_ds100_rel/           modello acustico OpenCPop  (~400 MB)
      checkpoints/0109_hifigan_bigpopcs_hop128/      vocoder HiFiGAN            (~1 GB)
      checkpoints/0102_xiaoma_pe/                    estrattore di pitch        (~36 MB)

Usa solo la libreria standard (niente pip). Riusa i file gia' scaricati nelle
vecchie versioni (python/checkpoints/...) per non riscaricare 1 GB.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

PY_DIR = Path(__file__).resolve().parent
ENGINE = PY_DIR / "diffsinger_engine"
REPO = ENGINE / "DiffSinger-orig"
CACHE = PY_DIR / "checkpoints"

REPO_ZIPS = [
    "https://github.com/MoonInTheRiver/DiffSinger/archive/refs/heads/master.zip",
    "https://codeload.github.com/MoonInTheRiver/DiffSinger/zip/refs/heads/master",
]
REPO_GIT = "https://github.com/MoonInTheRiver/DiffSinger.git"
REL = "https://github.com/MoonInTheRiver/DiffSinger/releases/download/pretrain-model/"

MODELS = {
    "acoustic": {
        "exp": "0228_opencpop_ds100_rel",
        "zip": "0228_opencpop_ds100_rel.zip",
        "legacy": ["opencpop"],
        "mb": 400,
        "label": "modello OpenCPop",
    },
    "vocoder": {
        "exp": "0109_hifigan_bigpopcs_hop128",
        "zip": "0109_hifigan_bigpopcs_hop128.zip",
        "legacy": ["hifigan", "0109_hifigan_bigpopcs_hop128"],
        "mb": 950,
        "label": "vocoder HiFiGAN",
    },
    "pe": {
        "exp": "0102_xiaoma_pe",
        "zip": "0102_xiaoma_pe.zip",
        "legacy": ["0102_xiaoma_pe"],
        "mb": 36,
        "label": "estrattore pitch",
    },
}

REPO_MARKERS = [
    "inference/svs/ds_e2e.py",
    "inference/svs/opencpop/cpop_pinyin2ph.txt",
    "usr/diff/shallow_diffusion_tts.py",
    "usr/configs/midi/e2e/opencpop/ds100_adj_rel.yaml",
    "modules/fastspeech/pe.py",
]

_CKPT_RE = re.compile(r"^model_ckpt_steps_(\d+)\.ckpt$")


def _noop(_msg: str, _pct: float | None = None) -> None:
    pass


def _say(cb, msg: str, pct: float | None = None) -> None:
    print(msg, flush=True)
    cb(msg, pct)


# ---------------------------------------------------------------- helpers
def latest_ckpt(folder: Path) -> Path | None:
    best, best_n = None, -1
    if not folder.is_dir():
        return None
    for f in folder.iterdir():
        m = _CKPT_RE.match(f.name)
        if m and f.is_file() and f.stat().st_size > 1_000_000 and int(m.group(1)) > best_n:
            best, best_n = f, int(m.group(1))
    return best


def exp_dir(key: str) -> Path:
    return REPO / "checkpoints" / MODELS[key]["exp"]


def model_ok(key: str) -> bool:
    d = exp_dir(key)
    return (d / "config.yaml").is_file() and latest_ckpt(d) is not None


def repo_ok() -> bool:
    return all((REPO / m).is_file() for m in REPO_MARKERS)


def status() -> dict:
    return {
        "repo": str(REPO),
        "repo_ok": repo_ok(),
        "acoustic_ok": model_ok("acoustic"),
        "vocoder_ok": model_ok("vocoder"),
        "pe_ok": model_ok("pe"),
        "acoustic_ckpt": str(latest_ckpt(exp_dir("acoustic")) or ""),
    }


def _download(url: str, dest: Path, label: str, cb) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "BlackboneMusic/2.0"})
    last = 0.0
    with urllib.request.urlopen(req, timeout=120) as resp, open(part, "wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1024 * 512)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            now = time.time()
            if now - last > 1.5:
                last = now
                if total:
                    pct = 100.0 * done / total
                    _say(cb, f"Scarico {label}… {pct:.0f}% ({done >> 20}/{total >> 20} MB)", pct)
                else:
                    _say(cb, f"Scarico {label}… {done >> 20} MB")
    os.replace(part, dest)


def _place(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


# ---------------------------------------------------------------- repo
def ensure_repo(cb=_noop) -> None:
    if repo_ok():
        return
    ENGINE.mkdir(parents=True, exist_ok=True)
    zpath = ENGINE / "DiffSinger-master.zip"
    _say(cb, "Scarico il codice DiffSinger originale (9 MB)…")
    errors = []
    got = False
    for url in REPO_ZIPS:
        for _ in range(2):
            try:
                _download(url, zpath, "codice DiffSinger", cb)
                got = True
                break
            except Exception as e:  # noqa: BLE001
                errors.append(f"{url}: {e}")
                time.sleep(2)
        if got:
            break
    if not got:
        # ultima spiaggia: git clone
        import subprocess
        tmp_git = ENGINE / "_git"
        shutil.rmtree(tmp_git, ignore_errors=True)
        try:
            r = subprocess.run(["git", "clone", "--depth", "1", REPO_GIT, str(tmp_git)],
                               capture_output=True, text=True, timeout=600)
            if r.returncode == 0 and (tmp_git / "inference").is_dir():
                if REPO.exists():
                    shutil.rmtree(REPO, ignore_errors=True)
                shutil.move(str(tmp_git), str(REPO))
                shutil.rmtree(REPO / ".git", ignore_errors=True)
                (REPO / "checkpoints").mkdir(exist_ok=True)
                _say(cb, "Codice DiffSinger pronto (git).")
                return
            errors.append("git: " + (r.stderr or r.stdout)[-200:])
        except Exception as e:  # noqa: BLE001
            errors.append(f"git: {e}")
        raise RuntimeError(
            "Download del codice DiffSinger fallito (" + " | ".join(errors)[-400:] + "). "
            f"Scaricalo a mano da {REPO_ZIPS[0]} e scompatta la cartella interna in {REPO}"
        )
    tmp = ENGINE / "_unzip"
    if tmp.exists():
        shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(zpath) as zf:
        zf.extractall(tmp)
    tops = [p for p in tmp.iterdir() if p.is_dir()]
    if not tops:
        raise RuntimeError("Zip del repo DiffSinger vuoto")
    if REPO.exists():
        # tieni i checkpoint gia' presenti
        keep = REPO / "checkpoints"
        stash = None
        if keep.is_dir():
            stash = ENGINE / "_keep_ckpts"
            if stash.exists():
                shutil.rmtree(stash, ignore_errors=True)
            shutil.move(str(keep), str(stash))
        shutil.rmtree(REPO, ignore_errors=True)
        shutil.move(str(tops[0]), str(REPO))
        if stash:
            (REPO / "checkpoints").mkdir(exist_ok=True)
            for item in stash.iterdir():
                shutil.move(str(item), str(REPO / "checkpoints" / item.name))
            shutil.rmtree(stash, ignore_errors=True)
    else:
        shutil.move(str(tops[0]), str(REPO))
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        zpath.unlink()
    except OSError:
        pass
    (REPO / "checkpoints").mkdir(exist_ok=True)
    if not repo_ok():
        missing = [m for m in REPO_MARKERS if not (REPO / m).is_file()]
        raise RuntimeError("Repo DiffSinger incompleto, mancano: " + ", ".join(missing))
    _say(cb, "Codice DiffSinger pronto.")


# ---------------------------------------------------------------- models
def _find_existing(key: str) -> Path | None:
    """Cerca una cartella con config.yaml + ckpt gia' scaricata da versioni precedenti."""
    m = MODELS[key]
    cands: list[Path] = []
    for name in m["legacy"]:
        cands.append(CACHE / name)
    cands.append(ENGINE / "DiffSinger" / "checkpoints" / m["exp"])
    if key != "acoustic":
        for name in m["legacy"]:
            cands.append(ENGINE / "DiffSinger" / "checkpoints" / name)
    for c in cands:
        if not c.is_dir():
            continue
        # cerca anche in sottocartelle (zip estratti con cartella superiore)
        roots = [c] + [p for p in c.iterdir() if p.is_dir() and not p.name.startswith("generated")]
        for r in roots:
            if (r / "config.yaml").is_file() and latest_ckpt(r):
                return r
    return None


def _extract_core(zpath: Path, dest: Path) -> None:
    """Estrae solo config.yaml e model_ckpt_steps_*.ckpt (salta i wav di esempio)."""
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as zf:
        for info in zf.infolist():
            base = info.filename.replace("\\", "/").split("/")[-1]
            if info.is_dir() or "generated" in info.filename:
                continue
            if base == "config.yaml" or _CKPT_RE.match(base):
                target = dest / base
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1024 * 1024)


def ensure_model(key: str, cb=_noop) -> None:
    if model_ok(key):
        return
    m = MODELS[key]
    dest = exp_dir(key)
    src = _find_existing(key)
    if src is not None:
        _say(cb, f"Riuso {m['label']} gia' scaricato: {src}")
        dest.mkdir(parents=True, exist_ok=True)
        _place(src / "config.yaml", dest / "config.yaml")
        ck = latest_ckpt(src)
        _place(ck, dest / ck.name)
        if model_ok(key):
            return
    # scaricamento
    zpath = CACHE / m["zip"]
    if not (zpath.is_file() and zpath.stat().st_size > 1_000_000):
        _say(cb, f"Scarico {m['label']} (~{m['mb']} MB). Puo' volerci qualche minuto…", 0)
        last_err = None
        for _ in range(3):
            try:
                _download(REL + m["zip"], zpath, m["label"], cb)
                last_err = None
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(3)
        if last_err:
            raise RuntimeError(f"Download {m['label']} fallito: {last_err}")
    _say(cb, f"Estraggo {m['label']}…")
    try:
        _extract_core(zpath, dest)
    except zipfile.BadZipFile:
        zpath.unlink(missing_ok=True)
        raise RuntimeError(f"{m['zip']} corrotto: l'ho cancellato, rilancia per riscaricarlo")
    if not model_ok(key):
        raise RuntimeError(f"{m['label']}: estrazione incompleta in {dest}")
    try:
        zpath.unlink()  # libera spazio
    except OSError:
        pass
    _say(cb, f"{m['label']} pronto.")


def write_markers() -> None:
    """Compatibilita' con il resto dell'app (.bb_ckpt / checkpoint_info.json)."""
    ck = latest_ckpt(exp_dir("acoustic"))
    if not ck:
        return
    CACHE.mkdir(parents=True, exist_ok=True)
    info = {
        "repo": "MoonInTheRiver/DiffSinger",
        "file": ck.name,
        "path": str(ck.resolve()),
        "note": "OpenCPop DiffSinger (codice originale)",
        "package": "opencpop",
        "exp": MODELS["acoustic"]["exp"],
    }
    (CACHE / "checkpoint_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    try:
        (PY_DIR.parent / ".bb_ckpt").write_text(str(ck.resolve()), encoding="utf-8")
    except OSError:
        pass


def ensure_all(cb=_noop) -> None:
    ensure_repo(cb)
    for key in ("pe", "acoustic", "vocoder"):  # dal piu' piccolo: errori veloci
        ensure_model(key, cb)
    write_markers()


def main() -> int:
    check_only = "--check" in sys.argv
    print("=== Blackbone - motore neurale (DiffSinger originale) ===")
    if check_only:
        print(json.dumps(status(), indent=2))
        return 0
    try:
        ensure_all()
    except Exception as e:  # noqa: BLE001
        print(f"[ERRORE] {e}")
        print(json.dumps(status(), indent=2))
        return 1
    print("[OK] tutto pronto")
    print(json.dumps(status(), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
