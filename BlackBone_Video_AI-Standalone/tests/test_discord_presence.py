import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import patch

import app as app_module
from discord_presence import DiscordPresenceManager


class FakePresence:
    def __init__(self):
        self.updated = []
        self.cleared = Event()
        self.closed = Event()

    def connect(self):
        return None

    def update(self, **activity):
        self.updated.append(activity)

    def clear(self):
        self.cleared.set()

    def close(self):
        self.closed.set()


class DiscordPresenceTests(unittest.TestCase):
    def test_idle_presence_still_shows_blackbone_video_ai(self):
        with (
            patch.object(app_module, "jobs", []),
            patch.object(app_module, "CURRENT_VERSION", "3.10-BETA"),
        ):
            activity = app_module._discord_activity_snapshot()

        self.assertEqual(activity["details"], "Creazione di video con l'AI")
        self.assertEqual(activity["state"], "BlackBone Video AI 3.10-BETA")
        self.assertEqual(activity["large_image"], "blackbone_logo")
        self.assertEqual(activity["large_text"], "BlackBone Video AI")
        self.assertEqual(activity["small_image"], "blackbone_logo")
        self.assertEqual(activity["small_text"], "BlackBone Video AI")

    def test_existing_config_without_application_id_uses_configured_default(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            config_path.write_text('{"engine": "standalone"}', encoding="utf-8")
            with patch.object(app_module, "CONFIG_PATH", config_path):
                config = app_module.read_config()

        self.assertEqual(config["discord_application_id"], "1569417004979327156")

    def test_application_id_is_validated_when_saving_config(self):
        client = app_module.app.test_client()
        with tempfile.TemporaryDirectory() as temporary_directory:
            config_path = Path(temporary_directory) / "config.json"
            with (
                patch.object(app_module, "CONFIG_PATH", config_path),
                patch.object(app_module.discord_presence_manager, "configure") as configure,
            ):
                invalid = client.post(
                    "/api/config",
                    json={"discord_application_id": "not-an-id"},
                )
                self.assertEqual(invalid.status_code, 400)
                configure.assert_not_called()

                valid_id = "123456789012345678"
                response = client.post(
                    "/api/config",
                    json={"discord_application_id": valid_id},
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json()["discord_application_id"], valid_id)
                configure.assert_called_once_with(valid_id)

    def test_presence_includes_video_continuation_and_progress(self):
        job = {
            "status": "running",
            "progress": 47,
            "engine": "standalone",
            "created_ts": time.time(),
            "params": {"mode": "video-continuation"},
        }
        with patch.object(app_module, "jobs", [job]):
            activity = app_module._discord_activity_snapshot()

        self.assertEqual(activity["details"], "Continuazione video · 47%")
        self.assertEqual(activity["state"], "Standalone · In corso")
        self.assertEqual(activity["large_image"], "blackbone_logo")
        self.assertEqual(activity["large_text"], "BlackBone Video AI")
        self.assertEqual(activity["small_image"], "blackbone_logo")
        self.assertEqual(activity["small_text"], "BlackBone Video AI")

    def test_manager_connects_and_publishes_activity(self):
        fake_presence = FakePresence()
        manager = DiscordPresenceManager(
            lambda: {
                "details": "Generazione video · 25%",
                "state": "WanGP · In corso",
                "large_image": "blackbone_logo",
                "large_text": "BlackBone Video AI",
                "small_image": "blackbone_logo",
                "small_text": "BlackBone Video AI",
                "small_image": "blackbone_logo",
                "small_text": "BlackBone Video AI",
            },
            app_module.app.logger,
        )
        try:
            with patch("discord_presence.Presence", return_value=fake_presence):
                manager.start("123456789012345678")
                deadline = time.monotonic() + 3
                while not fake_presence.updated and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertEqual(
                    fake_presence.updated,
                    [
                        {
                            "details": "Generazione video · 25%",
                            "state": "WanGP · In corso",
                            "large_image": "blackbone_logo",
                            "large_text": "BlackBone Video AI",
                            "small_image": "blackbone_logo",
                            "small_text": "BlackBone Video AI",
                        }
                    ],
                )
                self.assertEqual(manager.status()["status"], "connected")
        finally:
            manager.stop()


if __name__ == "__main__":
    unittest.main()
