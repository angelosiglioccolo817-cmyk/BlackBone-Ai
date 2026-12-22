"""Run WanGP's own model downloader outside its Gradio web interface."""

import json
import os
import sys
import threading
import traceback


def emit(event, **values):
    print(json.dumps({"event": event, **values}, ensure_ascii=False), flush=True)


def main():
    root = os.path.abspath(sys.argv[1])
    model_type = sys.argv[2]
    cancel_path = sys.argv[3]
    if not os.path.isdir(root):
        raise RuntimeError(f"Cartella WanGP non trovata: {root}")
    os.chdir(root)
    sys.path.insert(0, root)

    from shared.api import init

    session = init(root=root, console_output=False)
    runtime = session._ensure_runtime()
    module = runtime.module
    model_def = module.get_model_def(model_type)
    if not isinstance(model_def, dict):
        raise RuntimeError(f"Modello WanGP sconosciuto: {model_type}")

    server_config = module.server_config
    quantization = server_config.get("transformer_quantization", module.transformer_quantization)
    dtype_policy = server_config.get("transformer_dtype_policy", module.transformer_dtype_policy)
    model_filename = module.get_model_filename(
        model_type,
        quantization=quantization,
        dtype_policy=dtype_policy,
    )
    if not model_filename:
        raise RuntimeError(f"WanGP non ha definito un file principale per il modello {model_type}.")

    emit("status", message="Preparazione dei file del modello…")

    gen = {"abort": False, "download_progress_callback": None}
    stop_monitor = threading.Event()

    def monitor_cancellation():
        while not stop_monitor.wait(0.25):
            if os.path.exists(cancel_path):
                gen["abort"] = True
                return

    def report_progress(progress):
        if progress is not None:
            emit("progress", progress=progress)

    gen["download_progress_callback"] = report_progress
    monitor = threading.Thread(target=monitor_cancellation, daemon=True)
    monitor.start()
    try:
        module.download_models(
            model_filename=model_filename,
            model_type=model_type,
            file_type=0,
            gen=gen,
            show_filename=True,
        )
    finally:
        stop_monitor.set()
        monitor.join(timeout=1)
    if gen["abort"]:
        emit("cancelled", message="Download annullato.")
        sys.exit(2)
    emit("done", message="Download dei file richiesti completato.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        emit("error", message=str(exc), trace=traceback.format_exc()[-1800:])
        sys.exit(1)
