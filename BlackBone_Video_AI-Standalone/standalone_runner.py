import argparse
import json
import os
import sys
import traceback
from pathlib import Path

SUPPORTED_PIPELINES = {
    "WanPipeline",
    "WanImageToVideoPipeline",
    "LTXPipeline",
    "LTXImageToVideoPipeline",
    "CogVideoXPipeline",
    "CogVideoXImageToVideoPipeline",
}
DOWNLOAD_PATTERNS = [
    "*.json",
    "*.safetensors",
    "*.model",
    "*.txt",
    "*.tiktoken",
    "*.vocab",
    "*.merges",
]


def emit(event, **values):
    print(json.dumps({"event": event, **values}, ensure_ascii=False), flush=True)


def download_model(model_id, revision, model_dir):
    from huggingface_hub import snapshot_download
    from tqdm.auto import tqdm

    cancel_file = Path(os.environ.get("BLACKBONE_CANCEL_FILE", ""))

    class ProgressBar(tqdm):
        def update(self, n=1):
            result = super().update(n)
            if cancel_file.is_file():
                raise InterruptedError("Download annullato.")
            if self.total:
                emit(
                    "progress",
                    progress=min(99, int(self.n * 100 / self.total)),
                    message=str(self.desc or "Download modello"),
                )
            return result

    emit("status", message="Download dei file del modello da Hugging Face…")
    try:
        snapshot_download(
            repo_id=model_id,
            revision=revision,
            repo_type="model",
            local_dir=str(model_dir),
            allow_patterns=DOWNLOAD_PATTERNS,
            tqdm_class=ProgressBar,
        )
    except InterruptedError:
        emit("cancelled", message="Download annullato. I file parziali potranno essere ripresi.")
        return 2
    emit("done", message="Download completato.")
    return 0


def generate(args):
    import torch
    import diffusers
    from diffusers.utils import export_to_video

    model_dir = Path(args.model_dir)
    if not (model_dir / "model_index.json").is_file():
        raise RuntimeError("Il modello non è completo. Scaricalo dalla scheda Modelli prima di generare.")
    model_index = json.loads((model_dir / "model_index.json").read_text(encoding="utf-8"))
    pipeline_name = model_index.get("_class_name")
    if pipeline_name not in SUPPORTED_PIPELINES:
        raise RuntimeError(f"Pipeline Diffusers non supportata: {pipeline_name or 'sconosciuta'}.")
    if pipeline_name == "WanImageToVideoPipeline" and args.mode != "image-to-video":
        raise RuntimeError("Questo modello supporta Image-to-Video, non Text-to-Video.")
    if pipeline_name == "CogVideoXImageToVideoPipeline" and args.mode != "image-to-video":
        raise RuntimeError("Questo modello supporta Image-to-Video, non Text-to-Video.")
    if args.mode not in {"text-to-video", "image-to-video"}:
        raise RuntimeError("Standalone supporta Text-to-Video e Image-to-Video.")

    device = "cuda" if torch.cuda.is_available() else "cpu"
    dtype = torch.float16 if device == "cuda" else torch.float32
    emit("status", message=f"Caricamento modello in {device.upper()}…")
    pipeline_type = getattr(diffusers, pipeline_name, None)
    if pipeline_type is None:
        raise RuntimeError(
            f"La versione locale di Diffusers non include {pipeline_name}. Aggiorna il runtime Standalone."
        )
    pipe = pipeline_type.from_pretrained(
        str(model_dir),
        torch_dtype=dtype,
        local_files_only=True,
        use_safetensors=True,
    )
    if device == "cuda" and hasattr(pipe, "enable_model_cpu_offload"):
        pipe.enable_model_cpu_offload()
    else:
        pipe.to(device)

    steps = max(1, int(args.steps))
    seed = int(args.seed) if int(args.seed) >= 0 else int(torch.seed())
    generator = torch.Generator(device=device).manual_seed(seed)
    requested_frames = max(9, int(round(float(args.duration) * int(args.fps))))
    frame_multiple = 8 if pipeline_name in {
        "LTXPipeline",
        "LTXImageToVideoPipeline",
        "CogVideoXPipeline",
        "CogVideoXImageToVideoPipeline",
    } else 4
    frame_count = max(
        frame_multiple + 1,
        ((requested_frames - 1) // frame_multiple) * frame_multiple + 1,
    )
    call_args = {
        "prompt": args.prompt,
        "negative_prompt": args.negative_prompt or None,
        "height": int(args.height),
        "width": int(args.width),
        "num_frames": frame_count,
        "num_inference_steps": steps,
        "guidance_scale": float(args.guidance),
        "generator": generator,
    }
    if args.mode == "image-to-video":
        if not args.input_image or not Path(args.input_image).is_file():
            raise RuntimeError("Carica un'immagine sorgente valida per Image-to-Video.")
        from PIL import Image

        with Image.open(args.input_image) as source:
            image = source.convert("RGB")
    import inspect

    call_signature = inspect.signature(pipe.__call__).parameters
    if args.mode == "image-to-video":
        if "image" not in call_signature:
            raise RuntimeError(
                f"La pipeline {pipeline_name} non accetta un'immagine sorgente in questa versione di Diffusers."
            )
        call_args["image"] = image
    if "callback_on_step_end" in call_signature:
        def report_step(_pipeline, step, _timestep, callback_kwargs):
            emit("progress", step=step + 1, total=steps)
            return callback_kwargs

        call_args["callback_on_step_end"] = report_step
    emit("status", message="Generazione video in corso…")
    result = pipe(**call_args)
    frames = result.frames[0]
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    export_to_video(frames, str(output_path), fps=int(args.fps))
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise RuntimeError("La pipeline non ha prodotto un file video valido.")
    emit("done", output=str(output_path.resolve()))
    return 0


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="action", required=True)
    download_parser = subparsers.add_parser("download")
    download_parser.add_argument("--model-id", required=True)
    download_parser.add_argument("--revision", default="main")
    download_parser.add_argument("--model-dir", required=True)
    generate_parser = subparsers.add_parser("generate")
    generate_parser.add_argument("--model-dir", required=True)
    generate_parser.add_argument("--output", required=True)
    generate_parser.add_argument("--prompt", required=True)
    generate_parser.add_argument("--negative-prompt", default="")
    generate_parser.add_argument("--mode", required=True)
    generate_parser.add_argument("--input-image")
    generate_parser.add_argument("--width", type=int, required=True)
    generate_parser.add_argument("--height", type=int, required=True)
    generate_parser.add_argument("--fps", type=int, required=True)
    generate_parser.add_argument("--duration", type=float, required=True)
    generate_parser.add_argument("--steps", type=int, required=True)
    generate_parser.add_argument("--guidance", type=float, required=True)
    generate_parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    try:
        code = (
            download_model(args.model_id, args.revision, args.model_dir)
            if args.action == "download"
            else generate(args)
        )
        sys.exit(code)
    except Exception as exc:
        emit("error", message=str(exc), trace=traceback.format_exc()[-2400:])
        sys.exit(1)


if __name__ == "__main__":
    main()
