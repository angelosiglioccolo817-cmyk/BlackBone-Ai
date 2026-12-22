from threading import Thread
from pathlib import Path
import os
import sys

import webview
from werkzeug.serving import make_server

from app import (
    RESOURCE_BASE,
    app,
    register_update_shutdown_callback,
    start_discord_presence,
    stop_background_processes,
    stop_discord_presence,
)

if getattr(sys, "frozen", False):
    BASE = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BlackBone Video AI"
else:
    BASE = Path(__file__).resolve().parent
APP_ICON = RESOURCE_BASE / "static" / "blackbone.ico"


def main():
    server = make_server("127.0.0.1", 5051, app, threaded=True)
    server_thread = Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        start_discord_presence()
        window = webview.create_window(
            "BlackBone Video AI",
            f"http://127.0.0.1:{server.server_port}/",
            width=1440,
            height=960,
            min_size=(900, 640),
        )
        if window is None:
            raise RuntimeError("Impossibile creare la finestra dell'app.")
        register_update_shutdown_callback(window.destroy)
        webview.start(icon=APP_ICON)
    finally:
        try:
            server.shutdown()
            stop_background_processes()
        finally:
            try:
                stop_discord_presence()
            finally:
                server.server_close()


if __name__ == "__main__":
    main()
