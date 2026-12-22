import io
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from wan_adapter import build_generation_settings


class GenerationOptionTests(unittest.TestCase):
    def test_generate_route_keeps_new_settings_in_job_parameters(self):
        class InertThread:
            def __init__(self, **_kwargs):
                pass

            def start(self):
                pass

        config = {"engine": "wan2gp", "default_model": "Test"}
        client = app.app.test_client()
        response = None
        with patch.object(app, "read_config", return_value=config), patch.object(
            app, "_normalize_resolution", return_value="832x480"
        ), patch.object(app, "_model_supports_mode", return_value=True), patch.object(
            app.threading, "Thread", InertThread
        ):
            response = client.post(
                "/api/generate",
                json={
                    "prompt": "Scena di prova",
                    "mode": "text-to-video",
                    "model_type": "test_model",
                    "steps": 1,
                    "guidance": 0,
                    "audio_enabled": True,
                    "audio_guidance_scale": 2.5,
                    "audio_prompt": "Vento",
                    "generate_speech": True,
                    "video_stg_scale": 1.2,
                    "modality_guidance_scale": 2,
                    "guidance_rescale": 0.3,
                    "sampler": "uni_pc",
                    "apply_postprocessing": True,
                    "upscale": "2x",
                    "interpolation": "2x",
                    "codec": "vp9",
                    "encode_quality": 21,
                    "bitrate_mbps": 7,
                },
            )
        self.assertEqual(response.status_code, 202)
        params = response.get_json()["params"]
        self.assertEqual(params["steps"], 1)
        self.assertEqual(params["guidance"], 0)
        self.assertTrue(params["audio_enabled"])
        self.assertEqual(params["audio_prompt"], "Vento")
        self.assertTrue(params["generate_speech"])
        self.assertEqual(params["sampler"], "uni_pc")
        self.assertTrue(params["apply_postprocessing"])
        self.assertEqual(params["codec"], "vp9")
        self.assertEqual(params["bitrate_mbps"], 7)
        with app.lock:
            app.jobs[:] = [job for job in app.jobs if job["id"] != response.get_json()["id"]]

    def test_postprocessing_builds_requested_filters_and_codec(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "generated.mp4"
            source.write_bytes(b"source")
            command_holder = {}

            def fake_run(command, **_kwargs):
                command_holder["command"] = command
                Path(command[-1]).write_bytes(b"processed")
                return types.SimpleNamespace(returncode=0, stderr="", stdout="")

            with patch("app.shutil.which", return_value="ffmpeg"), patch(
                "app.subprocess.run", side_effect=fake_run
            ):
                result = app._postprocess_video(
                    source,
                    {
                        "apply_postprocessing": True,
                        "upscale": "2x",
                        "interpolation": "2x",
                        "codec": "h264",
                        "encode_quality": 21,
                        "bitrate_mbps": 7,
                        "fps": 24,
                    },
                )

            command = command_holder["command"]
            self.assertEqual(result.suffix, ".mp4")
            self.assertIn("scale=iw*2:ih*2:flags=lanczos,minterpolate=fps=48:mi_mode=mci", command)
            self.assertIn("libx264", command)
            self.assertIn("21", command)
            self.assertTrue(result.is_file())
            self.assertFalse(source.exists())

    def test_postprocessing_reports_missing_ffmpeg(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "generated.mp4"
            with patch("app.shutil.which", return_value=None):
                with self.assertRaisesRegex(RuntimeError, "necessita di FFmpeg"):
                    app._postprocess_video(source, {"apply_postprocessing": True})

    def test_wangp_audio_and_advanced_settings_are_passed_to_supported_model(self):
        shared = types.ModuleType("shared")
        shared.__path__ = []
        api = types.ModuleType("shared.api")
        api._model_frames_maximum = lambda *_args: 1000
        fake_settings = {
            "negative_prompt": "",
            "num_inference_steps": 30,
            "guidance_scale": 5.0,
            "video_stg_scale": 0.0,
            "modality_guidance_scale": 1.0,
            "guidance_rescale": 0.0,
            "scheduler": "euler",
            "audio_enabled": True,
            "audio_prompt": "",
            "audio_guidance_scale": 0.0,
            "generate_speech": False,
        }

        class FakeSession:
            def get_model_def(self, _model_type):
                return {
                    "metadata": {
                        "capabilities": {
                            "text_to_video": True,
                            "audio_output": True,
                        }
                    },
                    "frames_minimum": 1,
                }

            def get_default_settings(self, _model_type):
                return fake_settings

            def _ensure_runtime(self):
                return types.SimpleNamespace(module=object())

        with patch.dict(sys.modules, {"shared": shared, "shared.api": api}):
            settings = build_generation_settings(
                FakeSession(),
                "audio-model",
                {
                    "mode": "text-to-video",
                    "prompt": "Una scena al tramonto",
                    "steps": 12,
                    "guidance": 0,
                    "audio_enabled": True,
                    "audio_guidance_scale": 2.5,
                    "audio_prompt": "Vento e dialoghi",
                    "generate_speech": True,
                    "video_stg_scale": 1.2,
                    "modality_guidance_scale": 2,
                    "guidance_rescale": 0.3,
                    "sampler": "uni_pc",
                    "fps": 24,
                    "duration": 2,
                    "seed": -1,
                },
            )

        self.assertEqual(settings["num_inference_steps"], 12)
        self.assertEqual(settings["guidance_scale"], 0)
        self.assertEqual(settings["audio_prompt"], "Vento e dialoghi")
        self.assertEqual(settings["audio_guidance_scale"], 2.5)
        self.assertTrue(settings["generate_speech"])
        self.assertEqual(settings["video_stg_scale"], 1.2)
        self.assertEqual(settings["modality_guidance_scale"], 2)
        self.assertEqual(settings["guidance_rescale"], 0.3)
        self.assertEqual(settings["scheduler"], "uni_pc")

        native_audio_settings = {
            key: value
            for key, value in fake_settings.items()
            if key not in {"audio_enabled", "audio_prompt", "generate_speech"}
        }
        session = FakeSession()
        session.get_default_settings = lambda _model_type: native_audio_settings
        native_audio_params = {
            "mode": "text-to-video",
            "prompt": "Video con audio nativo\nSeconda parte della scena",
            "audio_enabled": True,
            "audio_prompt": "Dialoghi e rumori\ndella strada",
            "generate_speech": True,
            "fps": 24,
            "duration": 2,
            "seed": -1,
        }
        with patch.dict(sys.modules, {"shared": shared, "shared.api": api}):
            settings = build_generation_settings(session, "ltx2-native-audio", native_audio_params)
            self.assertNotIn("audio_enabled", settings)
            self.assertEqual(
                settings["prompt"],
                "Video con audio nativo Seconda parte della scena Audio: Dialoghi e rumori "
                "della strada Spoken dialogue: Generate audible speech or dialogue that fits the scene, "
                "following any dialogue specified in the prompt or audio direction.",
            )
            self.assertNotIn("\n", settings["prompt"])
            with self.assertRaisesRegex(RuntimeError, "genera l’audio nativamente"):
                build_generation_settings(
                    session,
                    "ltx2-native-audio",
                    {**native_audio_params, "audio_enabled": False},
                )


    def _swap_session(self, model_def, default_settings):
        shared = types.ModuleType("shared")
        shared.__path__ = []
        api = types.ModuleType("shared.api")
        api._model_frames_maximum = lambda *_args: 1000

        class FakeSession:
            def get_model_def(self, _model_type):
                return model_def

            def get_default_settings(self, _model_type):
                return dict(default_settings)

            def _ensure_runtime(self):
                return types.SimpleNamespace(module=object())

        return shared, api, FakeSession()

    def _swap_model_def(self, reference_images=True):
        return {
            "metadata": {
                "capabilities": {
                    "video_to_video": True,
                    "reference_images": reference_images,
                    "control_video": True,
                }
            },
            "guide_custom_choices": {
                "choices": [
                    ["Animate Person in Reference Image using Motion of Whole Control Video", "PVBKI"],
                    ["Replace Person in Control Video by Person in Ref Image", "PVBAIH#"],
                    ["Replace Person in Control Video by Person in Ref Image. See Through Mask", "PVBAI#"],
                ]
            },
            "frames_minimum": 5,
            "frames_steps": 4,
        }

    def _swap_default_settings(self):
        return {
            "video_guide": None,
            "video_source": None,
            "image_refs": None,
            "image_prompt_type": "",
            "video_prompt_type": "PVBKI",
            "video_length": 81,
            "prompt": "",
        }

    def test_character_swap_adapter_uses_guide_replace_process_and_reference(self):
        shared, api, session = self._swap_session(self._swap_model_def(), self._swap_default_settings())
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            photo = Path(directory) / "persona.jpg"
            video.write_bytes(b"video")
            photo.write_bytes(b"photo")
            with patch.dict(sys.modules, {"shared": shared, "shared.api": api}):
                settings = build_generation_settings(
                    session,
                    "animate",
                    {
                        "mode": "character-swap",
                        "prompt": "",
                        "steps": 4,
                        "guidance": 5,
                        "fps": 24,
                        "duration": 2,
                        "seed": -1,
                        "video_length_frames": 49,
                    },
                    str(video),
                    str(photo),
                )
        self.assertEqual(settings["video_guide"], str(video.resolve()))
        self.assertIsNone(settings["video_source"])
        self.assertEqual(settings["image_refs"], [str(photo.resolve())])
        self.assertEqual(settings["video_prompt_type"], "PVBAIH")
        self.assertIn("takes the place of the person", settings["prompt"])

    def test_character_swap_ltx_fallback_uses_pose_alignment_with_start_image(self):
        # LTX: nessun processo "Replace" e default "No Video Process" (nessuna
        # 'V'): senza fallback la guida video verrebbe ignorata (video a caso).
        model_def = {
            "metadata": {
                "capabilities": {
                    "video_to_video": True,
                    "reference_images": True,
                    "control_video": True,
                }
            },
            "guide_custom_choices": {
                "choices": [
                    ["No Video Process", ""],
                    ["Transfer Human Motion", "PVG"],
                    ["Transfer Human Motion With Pose Alignment", "OVG"],
                    ["LTX2 Raw Format / Control Video for Ic Lora", "VG"],
                ]
            },
            "image_prompt_types_allowed": "TSEVL",
            "frames_minimum": 5,
            "frames_steps": 4,
        }
        default_settings = {
            "video_guide": None,
            "video_source": None,
            "image_refs": None,
            "image_start": None,
            "image_prompt_type": "",
            "video_prompt_type": "",
            "video_length": 241,
            "prompt": "",
        }
        shared, api, session = self._swap_session(model_def, default_settings)
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            photo = Path(directory) / "persona.jpg"
            video.write_bytes(b"video")
            photo.write_bytes(b"photo")
            with patch.dict(sys.modules, {"shared": shared, "shared.api": api}):
                settings = build_generation_settings(
                    session,
                    "ltx2_22B_distilled_1_1",
                    {
                        "mode": "character-swap",
                        "prompt": "",
                        "steps": 8,
                        "guidance": 3,
                        "fps": 24,
                        "duration": 2,
                        "seed": -1,
                        "video_length_frames": 49,
                    },
                    str(video),
                    str(photo),
                )
        self.assertEqual(settings["video_prompt_type"], "OVG")
        self.assertEqual(settings["video_guide"], str(video.resolve()))
        self.assertEqual(settings["image_start"], str(photo.resolve()))
        self.assertIn("S", settings["image_prompt_type"])

    def test_character_swap_adapter_rejects_unsupported_model_and_missing_photo(self):
        shared, api, session = self._swap_session(
            self._swap_model_def(reference_images=False), self._swap_default_settings()
        )
        params = {
            "mode": "character-swap",
            "prompt": "",
            "steps": 4,
            "guidance": 5,
            "fps": 24,
            "duration": 2,
            "seed": -1,
        }
        with tempfile.TemporaryDirectory() as directory:
            video = Path(directory) / "clip.mp4"
            photo = Path(directory) / "persona.jpg"
            video.write_bytes(b"video")
            photo.write_bytes(b"photo")
            with patch.dict(sys.modules, {"shared": shared, "shared.api": api}):
                with self.assertRaisesRegex(RuntimeError, "non supporta"):
                    build_generation_settings(session, "plain-model", params, str(video), str(photo))
                capable = self._swap_session(self._swap_model_def(), self._swap_default_settings())[2]
                with self.assertRaisesRegex(RuntimeError, "foto della persona"):
                    build_generation_settings(capable, "animate", params, str(video), None)

    def test_character_swap_route_requires_video_and_reference_photo(self):
        config = {"engine": "wan2gp", "default_model": "Test"}
        client = app.app.test_client()
        with tempfile.TemporaryDirectory() as directory, patch.object(
            app, "INPUTS", Path(directory)
        ), patch.object(app, "read_config", return_value=config), patch.object(
            app, "_normalize_resolution", return_value="832x480"
        ), patch.object(
            app, "_model_supports_mode", return_value=True
        ):
            missing_video = client.post(
                "/api/generate",
                data={"prompt": "", "mode": "character-swap", "model_type": "animate"},
                content_type="multipart/form-data",
            )
            self.assertEqual(missing_video.status_code, 400)
            self.assertIn("sorgente", missing_video.get_json()["error"])

            missing_photo = client.post(
                "/api/generate",
                data={
                    "prompt": "",
                    "mode": "character-swap",
                    "model_type": "animate",
                    "source_file": (io.BytesIO(b"video"), "clip.mp4"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(missing_photo.status_code, 400)
            self.assertIn("foto", missing_photo.get_json()["error"])

    def test_character_swap_route_is_wangp_only(self):
        client = app.app.test_client()
        with patch.object(app, "read_config", return_value={"engine": "standalone"}):
            response = client.post(
                "/api/generate",
                json={"prompt": "", "mode": "character-swap", "model_type": "Wan-AI/Wan2.1-T2V-1.3B-Diffusers"},
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("motore WanGP", response.get_json()["error"])

    def test_character_swap_route_creates_job_with_reference_photo(self):
        class InertThread:
            def __init__(self, **_kwargs):
                pass

            def start(self):
                pass

        config = {"engine": "wan2gp", "default_model": "Test"}
        client = app.app.test_client()
        with tempfile.TemporaryDirectory() as directory, patch.object(
            app, "INPUTS", Path(directory)
        ), patch.object(app, "read_config", return_value=config), patch.object(
            app, "_normalize_resolution", return_value="832x480"
        ), patch.object(app, "_model_supports_mode", return_value=True), patch.object(
            app,
            "_probe_video_details",
            return_value={"duration": 7.0, "fps": 24, "frames": 168, "width": 832, "height": 480},
        ), patch.object(
            app.threading, "Thread", InertThread
        ):
            response = client.post(
                "/api/generate",
                data={
                    "prompt": "",
                    "mode": "character-swap",
                    "model_type": "animate",
                    "duration": "2",
                    "fps": "24",
                    "source_file": (io.BytesIO(b"video"), "clip.mp4"),
                    "reference_file": (io.BytesIO(b"photo"), "persona.jpg"),
                },
                content_type="multipart/form-data",
            )
            self.assertEqual(response.status_code, 202)
            payload = response.get_json()
            # La durata richiesta (2s) viene sostituita da quella del video (7s).
            self.assertEqual(payload["params"]["duration"], 7.0)
            self.assertEqual(payload["params"]["video_length_frames"], 169)
            self.assertTrue(payload["params"]["mode"] == "character-swap")
            with app.lock:
                job = next(item for item in app.jobs if item["id"] == payload["id"])
                self.assertTrue(str(job["reference_media"]).endswith("_reference.jpg"))
                self.assertTrue(Path(job["reference_media"]).is_file())
                app.jobs[:] = [item for item in app.jobs if item["id"] != payload["id"]]


if __name__ == "__main__":
    unittest.main()
