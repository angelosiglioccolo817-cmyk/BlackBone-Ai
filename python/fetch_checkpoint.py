#!/usr/bin/env python3
"""Compatibilita' con il pulsante Download dell'app: delega a ds_setup.py (codice originale + modelli)."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ds_setup  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="")
    ap.add_argument("--package", default="opencpop")
    ap.parse_args()
    print("=== Blackbone - download modelli DiffSinger (GitHub ufficiale) ===", flush=True)
    try:
        ds_setup.ensure_all()
    except Exception as e:  # noqa: BLE001
        print(f"[ERRORE] {e}", file=sys.stderr, flush=True)
        return 1
    print("[OK] pronto", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
