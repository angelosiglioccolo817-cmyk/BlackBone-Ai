#!/usr/bin/env python3
"""Reinstall numpy + pyworld so binary ABIs match (fixes dtype size changed).
Keeps setuptools <82 because torch 2.11 requires it.
"""
from __future__ import annotations
import subprocess
import sys


def run(cmd: list[str]) -> int:
    print("   $", " ".join(cmd), flush=True)
    return subprocess.call(cmd)


def main() -> int:
    print("=== Blackbone Vocals · fix pyworld / numpy ===")
    print(f"Python: {sys.version}")
    print(f"Exe:    {sys.executable}")
    print()
    cmds = [
        # torch 2.11 needs setuptools<82
        [sys.executable, "-m", "pip", "install", "--upgrade", "pip", "wheel", "setuptools<82"],
        [sys.executable, "-m", "pip", "uninstall", "-y", "pyworld"],
        [sys.executable, "-m", "pip", "install", "--force-reinstall", "--no-cache-dir", "numpy>=1.24,<2.3"],
        [sys.executable, "-m", "pip", "install", "--force-reinstall", "--no-cache-dir", "pyworld"],
    ]
    for cmd in cmds:
        code = run(cmd)
        if code != 0 and "uninstall" not in " ".join(cmd):
            print(f"[ERRORE] comando fallito ({code})")
            return code
    try:
        import numpy as np
        import pyworld  # noqa: F401
        print()
        print(f"[OK] numpy {np.__version__}")
        print("[OK] pyworld importato")
        print("Rilancia start.bat e riprova il render neurale.")
        return 0
    except Exception as e:
        print()
        print("[ERRORE] ancora non importa:", e)
        print("Prova a mano nel .venv:")
        print(r'  .venv\Scripts\python -m pip install "setuptools<82"')
        print(r'  .venv\Scripts\python -m pip install --force-reinstall --no-cache-dir "numpy<2.3" pyworld')
        return 1


if __name__ == "__main__":
    sys.exit(main())
