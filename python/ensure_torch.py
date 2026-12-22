#!/usr/bin/env python3
"""Blackbone Music - installa/aggiorna PyTorch con la build CUDA giusta.
RTX serie 50 (Blackwell, es. RTX 5050) = compute capability 12.x -> serve cu128.
Uso: python ensure_torch.py [--tag cu128|cu126|cu124|cpu] [--force]
Variabile BB_CUDA_TAG per forzare il tag.
"""
from __future__ import annotations
import os, subprocess, sys, shutil

BASE = "https://download.pytorch.org/whl/"


def run(cmd):
    print("   $", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def gpu_info():
    """(nome, compute_cap float) oppure (None, None)"""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None, None
    try:
        out = subprocess.check_output(
            [exe, "--query-gpu=name,compute_cap", "--format=csv,noheader"],
            text=True, stderr=subprocess.DEVNULL).strip().splitlines()[0]
        name, cc = [x.strip() for x in out.rsplit(",", 1)]
        return name, float(cc)
    except Exception:
        pass
    try:  # driver vecchi senza compute_cap
        name = subprocess.check_output(
            [exe, "--query-gpu=name", "--format=csv,noheader"],
            text=True, stderr=subprocess.DEVNULL).strip().splitlines()[0].strip()
        up = name.upper()
        cc = 12.0 if any(f"RTX {n}" in up for n in ("50", "5050", "5060", "5070", "5080", "5090")) or "BLACKWELL" in up else 8.0
        return name, cc
    except Exception:
        return None, None


def pick_tag(cc):
    forced = os.environ.get("BB_CUDA_TAG", "").strip()
    if forced:
        return forced
    if cc is None:
        return "cpu"
    if cc >= 10.0:      # Blackwell (RTX 50xx): sm_100 / sm_120
        return "cu128"
    return "cu126"      # tutto il resto, build recente e compatibile


def current_state():
    code = (
        "import torch,json;"
        "print(json.dumps({'v':torch.__version__,'cuda':torch.version.cuda,"
        "'ok':torch.cuda.is_available(),'arch':torch.cuda.get_arch_list()}))"
    )
    try:
        import json
        out = subprocess.check_output([sys.executable, "-c", code], text=True, stderr=subprocess.DEVNULL)
        return json.loads(out.strip().splitlines()[-1])
    except Exception:
        return None


def good_enough(st, cc, tag):
    if not st:
        return False
    if tag == "cpu":
        return True
    if not st["cuda"]:
        return False  # torch CPU ma c'e' una GPU NVIDIA
    if cc is not None and cc >= 10.0:
        # serve CUDA >= 12.8 con kernel sm_120 (o sm_100) compilati
        try:
            major, minor = [int(x) for x in st["cuda"].split(".")[:2]]
        except Exception:
            return False
        if (major, minor) < (12, 8):
            return False
        if not any(a in ("sm_120", "sm_100", "compute_120") for a in st["arch"]):
            return False
    return bool(st["ok"])


def main():
    argv = sys.argv[1:]
    force = "--force" in argv
    tag = None
    if "--tag" in argv:
        tag = argv[argv.index("--tag") + 1]
    name, cc = gpu_info()
    tag = tag or pick_tag(cc)
    print(f"[GPU] {name or 'nessuna NVIDIA'}  compute_cap={cc}  -> wheel {tag}")

    st = current_state()
    if st:
        print(f"[torch] attuale: {st['v']}  cuda={st['cuda']}  gpu_ok={st['ok']}")
    if not force and good_enough(st, cc, tag):
        print("[OK] PyTorch gia' adatto alla GPU, niente da fare.")
        return 0

    print(f"[*] Installo PyTorch {tag} (RTX 50xx richiede CUDA 12.8)...")
    run([sys.executable, "-m", "pip", "uninstall", "-y", "torch", "torchvision", "torchaudio"])
    tags = [tag] + [t for t in ("cu128", "cu126", "cu124") if t != tag and tag != "cpu"]
    for t in tags:
        code = run([sys.executable, "-m", "pip", "install", "--upgrade", "--no-cache-dir",
                    "torch", "torchvision", "torchaudio", "--index-url", BASE + t])
        if code == 0:
            break
        print(f"[!] {t} fallito, provo il successivo...")
    else:
        run([sys.executable, "-m", "pip", "install", "torch", "torchvision", "torchaudio"])

    st = current_state()
    if st:
        print(f"[torch] ora: {st['v']}  cuda={st['cuda']}  gpu_ok={st['ok']}  arch={st['arch']}")
        if cc is not None and not st["ok"]:
            print("[AVVISO] CUDA non disponibile: aggiorna il driver NVIDIA (>= 570 per RTX 50xx).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
