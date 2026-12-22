#!/usr/bin/env python3
"""
Clone OpenVPI DiffSinger into python/diffsinger_engine/DiffSinger
Does NOT download multi-GB voice checkpoints automatically (user chooses a voice).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "diffsinger_engine" / "DiffSinger"
REPO = "https://github.com/openvpi/DiffSinger.git"


def main() -> int:
    print("=== Blackbone Music · Setup DiffSinger ===")
    TARGET.parent.mkdir(parents=True, exist_ok=True)

    if (TARGET / ".git").is_dir():
        print(f"[OK] Repo già presente: {TARGET}")
        print("Aggiorno…")
        subprocess.call(["git", "-C", str(TARGET), "pull", "--ff-only"])
    else:
        if TARGET.exists():
            print(f"[!] Cartella esiste senza git: {TARGET}")
        else:
            print(f"[*] Clono {REPO}")
            code = subprocess.call(["git", "clone", "--depth", "1", REPO, str(TARGET)])
            if code != 0:
                print("[ERRORE] git clone fallito. Installa git e riprova.")
                return 1

    print()
    print("Repo pronto.")
    print("Prossimi passi obbligatori:")
    print("  1. Installa dipendenze del repo (vedi README OpenVPI DiffSinger)")
    print("  2. Scarica un checkpoint vocale compatibile (es. da OpenVPI / community)")
    print("  3. Imposta variabili d'ambiente, esempio PowerShell:")
    print(f'     setx BB_DIFFSINGER_ROOT "{TARGET}"')
    print('     setx BB_DIFFSINGER_CKPT "C:\\path\\to\\model.ckpt"')
    print('     setx BB_DIFFSINGER_CONFIG "C:\\path\\to\\config.yaml"')
    print()
    print("Finché i checkpoint non ci sono, Blackbone può usare il fallback acustico.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
