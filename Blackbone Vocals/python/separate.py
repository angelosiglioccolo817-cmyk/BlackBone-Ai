#!/usr/bin/env python3
"""
Blackbone Music - Source Separation via Demucs
GPU: NVIDIA CUDA (GTX 10xx – RTX 50xx) | AMD DirectML | CPU fallback

Usage:
  python separate.py <input_audio> <output_dir> [--model htdemucs] [--device auto|cpu|cuda|directml]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path


def log(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def detect_device(requested: str) -> tuple[str, str]:
    """
    Returns (torch_device_string, backend_name)
    backend_name: cuda | directml | cpu
    """
    requested = (requested or "auto").lower().strip()

    import torch

    # Explicit CPU
    if requested == "cpu":
        return "cpu", "cpu"

    # NVIDIA CUDA
    if requested in ("auto", "cuda"):
        if torch.cuda.is_available():
            name = torch.cuda.get_device_name(0)
            return "cuda", "cuda"
        if requested == "cuda":
            log({"status": "warning", "message": "CUDA richiesto ma non disponibile, provo DirectML/CPU."})

    # AMD DirectML
    if requested in ("auto", "directml", "dml"):
        try:
            import torch_directml  # type: ignore
            dml = torch_directml.device()
            # quick capability probe
            _ = torch.zeros(1, device=dml)
            return str(dml), "directml"
        except Exception as e:
            if requested in ("directml", "dml"):
                log({"status": "warning", "message": f"DirectML non disponibile ({e}), uso CPU."})

    return "cpu", "cpu"


def main() -> int:
    parser = argparse.ArgumentParser(description="Separate vocals with Demucs")
    parser.add_argument("input", help="Input audio file")
    parser.add_argument("output_dir", help="Directory for separated stems")
    parser.add_argument(
        "--model",
        default="htdemucs",
        choices=["htdemucs", "htdemucs_ft", "mdx_extra", "mdx_extra_q", "hdemucs_mmi"],
    )
    parser.add_argument(
        "--device",
        default="auto",
        help="auto | cpu | cuda | directml",
    )
    parser.add_argument("--shifts", type=int, default=1)
    args = parser.parse_args()

    input_path = Path(args.input).resolve()
    out_dir = Path(args.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    if not input_path.is_file():
        log({"status": "error", "message": f"File non trovato: {input_path}"})
        return 1

    log({"status": "starting", "message": "Caricamento Demucs…", "progress": 0.02})

    try:
        import torch
        from demucs.pretrained import get_model
        from demucs.apply import apply_model
        from demucs.audio import AudioFile, save_audio
    except ImportError as e:
        log({
            "status": "error",
            "message": (
                "Dipendenze mancanti. Lancia start.bat oppure:\n"
                "  pip install demucs soundfile torch\n"
                f"Dettaglio: {e}"
            ),
        })
        return 2

    try:
        device_str, backend = detect_device(args.device)
        log({
            "status": "device",
            "message": f"Device: {backend} ({device_str})",
            "backend": backend,
            "progress": 0.05,
        })

        log({"status": "loading_model", "message": f"Modello {args.model}…", "progress": 0.08})
        model = get_model(args.model)
        model.to(device_str)
        model.eval()

        log({"status": "loading_audio", "message": "Lettura audio…", "progress": 0.15})
        wav = AudioFile(input_path).read(
            seek_time=0,
            duration=None,
            channels=model.audio_channels,
            samplerate=model.samplerate,
        )
        # AudioFile.read may already return (1, channels, length) on some versions;
        # force (channels, length) so wav[None] is exactly 3D for apply_model.
        wav = wav.reshape(model.audio_channels, -1)
        ref = wav.mean(0)
        wav = (wav - ref.mean()) / (ref.std() + 1e-8)

        log({
            "status": "separating",
            "message": f"Separazione su {backend} (può richiedere alcuni minuti)…",
            "progress": 0.25,
            "backend": backend,
        })

        # DirectML can be less stable with some ops; keep shifts modest
        shifts = args.shifts
        if backend == "directml" and shifts > 1:
            shifts = 1

        with torch.no_grad():
            sources = apply_model(
                model,
                wav[None],
                device=device_str,
                shifts=shifts,
                split=True,
                overlap=0.25,
                progress=False,
            )[0]

        sources = sources * ref.std() + ref.mean()
        source_names = list(model.sources)

        log({
            "status": "saving",
            "message": "Salvataggio stem…",
            "progress": 0.85,
            "sources": source_names,
        })

        stems: dict[str, str] = {}
        for i, name in enumerate(source_names):
            out_path = out_dir / f"{name}.wav"
            save_audio(sources[i], str(out_path), samplerate=model.samplerate)
            stems[name] = str(out_path)

        if "vocals" in source_names:
            v_idx = source_names.index("vocals")
            instrumental = sum(sources[i] for i in range(len(source_names)) if i != v_idx)
            inst_path = out_dir / "no_vocals.wav"
            save_audio(instrumental, str(inst_path), samplerate=model.samplerate)
            stems["no_vocals"] = str(inst_path)
            stems["instrumental"] = str(inst_path)

        meta = {
            "input": str(input_path),
            "model": args.model,
            "device": device_str,
            "backend": backend,
            "samplerate": model.samplerate,
            "sources": source_names,
            "stems": stems,
        }
        meta_path = out_dir / "meta.json"
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")

        log({
            "status": "done",
            "message": f"Separazione completata ({backend}).",
            "progress": 1.0,
            "vocals": stems.get("vocals"),
            "instrumental": stems.get("no_vocals") or stems.get("instrumental"),
            "stems": stems,
            "meta": str(meta_path),
            "backend": backend,
        })
        return 0

    except Exception as e:
        log({
            "status": "error",
            "message": str(e),
            "traceback": traceback.format_exc(),
        })
        return 3


if __name__ == "__main__":
    sys.exit(main())
