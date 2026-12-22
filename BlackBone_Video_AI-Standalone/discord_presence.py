import re
import threading
import time

from pypresence import Presence


APPLICATION_ID_PATTERN = re.compile(r"\d{17,20}")


class DiscordPresenceManager:
    def __init__(self, activity_provider, logger):
        self._activity_provider = activity_provider
        self._logger = logger
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._application_id = ""
        self._thread = None
        self._status = {"status": "disabled", "message": "Inserisci un Discord Application ID."}

    def start(self, application_id=""):
        self.configure(application_id)
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(
                    target=self._run,
                    name="discord-rich-presence",
                    daemon=True,
                )
                self._thread.start()

    def configure(self, application_id):
        application_id = str(application_id or "").strip()
        if application_id and not APPLICATION_ID_PATTERN.fullmatch(application_id):
            raise ValueError("Il Discord Application ID deve contenere da 17 a 20 cifre.")
        with self._lock:
            self._application_id = application_id
            if not application_id:
                self._status = {
                    "status": "disabled",
                    "message": "Inserisci un Discord Application ID per attivare la Rich Presence.",
                }
        self._wake.set()
        self.start_worker()

    def start_worker(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._stop.clear()
                self._thread = threading.Thread(
                    target=self._run,
                    name="discord-rich-presence",
                    daemon=True,
                )
                self._thread.start()

    def stop(self):
        self._stop.set()
        self._wake.set()
        with self._lock:
            worker = self._thread
        if worker and worker.is_alive():
            worker.join(timeout=3)

    def status(self):
        with self._lock:
            return dict(self._status)

    def _set_status(self, status, message):
        with self._lock:
            self._status = {"status": status, "message": message}

    def _run(self):
        rpc = None
        connected_application_id = ""
        last_activity = None
        last_update_at = 0.0
        retry_after = 0.0

        while not self._stop.is_set():
            with self._lock:
                application_id = self._application_id

            if application_id != connected_application_id:
                if rpc is not None:
                    self._close_rpc(rpc)
                    rpc = None
                connected_application_id = ""
                last_activity = None
                if not application_id:
                    self._set_status(
                        "disabled",
                        "Inserisci un Discord Application ID per attivare la Rich Presence.",
                    )
                elif time.monotonic() >= retry_after:
                    try:
                        rpc = Presence(application_id)
                        rpc.connect()
                        connected_application_id = application_id
                        retry_after = 0.0
                        self._set_status("connected", "Connesso a Discord.")
                    except Exception as exc:
                        rpc = None
                        retry_after = time.monotonic() + 10
                        self._logger.warning("Connessione Discord Rich Presence non riuscita: %s", exc)
                        self._set_status(
                            "disconnected",
                            "Apri Discord Desktop. Riprovo automaticamente la connessione.",
                        )

            if rpc is not None:
                try:
                    activity = self._activity_provider()
                    now = time.monotonic()
                    if activity != last_activity and (
                        last_activity is None or now - last_update_at >= 5
                    ):
                        if activity is None:
                            rpc.clear()
                        else:
                            rpc.update(**activity)
                        last_activity = activity
                        last_update_at = now
                    self._set_status("connected", "Rich Presence attiva su Discord.")
                except Exception as exc:
                    self._logger.warning("Aggiornamento Discord Rich Presence non riuscito: %s", exc)
                    self._close_rpc(rpc)
                    rpc = None
                    connected_application_id = ""
                    retry_after = time.monotonic() + 10
                    self._set_status(
                        "disconnected",
                        "Connessione Discord interrotta. Riprovo automaticamente.",
                    )

            self._wake.wait(timeout=1)
            self._wake.clear()

        if rpc is not None:
            self._close_rpc(rpc)
        self._set_status("disabled", "Rich Presence disattivata.")

    def _close_rpc(self, rpc):
        try:
            rpc.clear()
        except Exception as exc:
            self._logger.debug("Pulizia Rich Presence Discord non riuscita: %s", exc)
        try:
            rpc.close()
        except Exception as exc:
            self._logger.debug("Chiusura Rich Presence Discord non riuscita: %s", exc)
