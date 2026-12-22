import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import app as app_module


class UpdateCheckTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()

    def test_release_tag_version_is_compared_numerically(self):
        self.assertEqual(app_module._version_key("VideoAi-2.00-ALPHA"), (2,))
        self.assertEqual(app_module._version_key("v1.21.0"), (1, 21))
        self.assertGreater(
            app_module._version_key("2.00-ALPHA"),
            app_module._version_key("1.21-ALPHA"),
        )

    @patch("app.urllib.request.urlopen")
    @patch.object(app_module, "CURRENT_VERSION", "3.10-BETA")
    def test_older_than_current_release_is_not_an_update(self, urlopen):
        releases = [
            {
                "name": "BlackBone Video AI 1.21-ALPHA",
                "tag_name": "VideoAI-v1.21-ALPHA",
                "assets": [],
            },
            {
                "name": "BlackBone Video AI 3.01-BETA",
                "tag_name": "VideoAi-3.01-BETA",
                "assets": [
                    {
                        "name": "BlackBoneVideoAI-Installer.exe",
                        "browser_download_url": "https://example.com/installer.exe",
                    }
                ],
            },
        ]
        urlopen.return_value = BytesIO(json.dumps(releases).encode("utf-8"))

        response = self.client.get("/api/updates/check")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {
                "ok": True,
                "update": False,
                "current": "3.10-BETA",
                "latest": "VideoAi-3.01-BETA",
            },
        )

    @patch("app.urllib.request.urlopen")
    @patch.object(app_module, "CURRENT_VERSION", "2.00-ALPHA")
    def test_equal_release_version_is_not_an_update(self, urlopen):
        releases = [
            {
                "name": "BlackBone Video AI 2.00-ALPHA",
                "tag_name": "VideoAi-2.00-ALPHA",
                "assets": [],
            }
        ]
        urlopen.return_value = BytesIO(json.dumps(releases).encode("utf-8"))

        response = self.client.get("/api/updates/check")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.get_json()["update"])

    @patch("app.urllib.request.urlopen", side_effect=OSError("offline"))
    def test_reports_update_check_failure(self, _urlopen):
        response = self.client.get("/api/updates/check")

        self.assertEqual(response.status_code, 502)
        self.assertFalse(response.get_json()["ok"])
        self.assertIn("offline", response.get_json()["error"])

    def test_update_download_rejects_non_release_urls(self):
        response = self.client.post(
            "/api/updates/update",
            json={"url": "https://example.com/installer.exe"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.get_json()["ok"])

    @patch("app._system_memory_bytes", return_value=16 * 1024**3)
    @patch("app.subprocess.run")
    @patch("app.shutil.which", return_value="C:\\NVIDIA\\nvidia-smi.exe")
    def test_detects_gpu_name_vram_and_system_ram(self, _which, run, _memory):
        run.return_value = Mock(returncode=0, stdout="NVIDIA GeForce RTX 4070, 12282\n")

        response = self.client.get("/api/hardware/specs")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {
                "ok": True,
                "detected": True,
                "gpu_name": "NVIDIA GeForce RTX 4070",
                "vram_total_mb": 12282,
                "vram_total_gb": 12.0,
                "ram_total_bytes": 16 * 1024**3,
                "ram_total_gb": 16.0,
            },
        )
        self.assertIn("--query-gpu=name,memory.total", run.call_args.args[0])

    def test_reports_system_ram_when_no_nvidia_gpu_is_detected(self):
        with (
            patch("app.shutil.which", return_value=None),
            patch.object(app_module.Path, "is_file", return_value=False),
            patch("app._system_memory_bytes", return_value=32 * 1024**3),
        ):
            response = self.client.get("/api/hardware/specs")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.get_json(),
            {
                "ok": True,
                "detected": False,
                "message": "GPU NVIDIA non rilevata.",
                "ram_total_bytes": 32 * 1024**3,
                "ram_total_gb": 32.0,
            },
        )

    @patch("app.urllib.request.urlopen")
    def test_downloaded_update_closes_app_then_opens_interactive_installer(self, urlopen):
        app_module.pending_update_installer = None
        urlopen.return_value = BytesIO(b"MZ" + b"\x00" * (1024 * 1024))
        download_response = self.client.post(
            "/api/updates/update",
            json={
                "url": (
                    "https://github.com/angelosiglioccolo817-cmyk/"
                    "BlackBone-Ai-cover/releases/download/2.01/installer.exe"
                )
            },
        )
        self.assertEqual(download_response.status_code, 200)
        installer_path = app_module.pending_update_installer
        self.assertTrue(installer_path)
        self.addCleanup(Path(installer_path).unlink, missing_ok=True)

        shutdown = Mock()
        app_module.register_update_shutdown_callback(shutdown)
        self.addCleanup(app_module.register_update_shutdown_callback, None)
        timer = Mock()
        with (
            patch("app.shutil.which", return_value="C:\\Windows\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"),
            patch("app.subprocess.Popen") as popen,
            patch("app.threading.Timer", return_value=timer) as timer_factory,
        ):
            launch_response = self.client.post("/api/updates/launch")

        self.assertEqual(launch_response.status_code, 200)
        self.assertTrue(launch_response.get_json()["ok"])
        command = popen.call_args.args[0]
        self.assertIn("-Command", command)
        self.assertIn("Wait-Process", command[-1])
        self.assertIn("Start-Process", command[-1])
        self.assertNotIn("/VERYSILENT", command[-1])
        timer_factory.assert_called_once_with(1, unittest.mock.ANY)
        timer.start.assert_called_once_with()
        timer_factory.call_args.args[1]()
        shutdown.assert_called_once_with()


class StandaloneDownloadSizeTests(unittest.TestCase):
    def setUp(self):
        self.client = app_module.app.test_client()
        with app_module.standalone_size_cache_lock:
            app_module.standalone_size_cache.clear()
            app_module.standalone_download_manifest_cache.clear()

    def tearDown(self):
        with app_module.standalone_size_cache_lock:
            app_module.standalone_size_cache.clear()
            app_module.standalone_download_manifest_cache.clear()

    @patch("app.urllib.request.urlopen")
    def test_sums_only_downloadable_files_and_caches_by_revision(self, urlopen):
        urlopen.return_value = BytesIO(
            json.dumps(
                {
                    "siblings": [
                        {"rfilename": "model_index.json", "size": 120},
                        {"rfilename": "unet/diffusion_pytorch_model.safetensors", "size": 900},
                        {"rfilename": "tokenizer/merges.txt", "size": 40},
                        {"rfilename": "README.md", "size": 8000},
                    ]
                }
            ).encode("utf-8")
        )

        size = app_module._standalone_download_size("owner/model", "abc123")
        cached_size = app_module._standalone_download_size("owner/model", "abc123")

        self.assertEqual(size, 1060)
        self.assertEqual(cached_size, size)
        urlopen.assert_called_once()
        self.assertIn("/owner/model/revision/abc123?blobs=true", urlopen.call_args.args[0].full_url)

    @patch("app.urllib.request.urlopen")
    def test_returns_no_exact_size_when_hugging_face_omits_file_sizes(self, urlopen):
        urlopen.return_value = BytesIO(
            json.dumps({"siblings": [{"rfilename": "weights.safetensors"}]}).encode("utf-8")
        )

        size = app_module._standalone_download_size("owner/model", "abc123")

        self.assertIsNone(size)

    def test_catalog_keeps_the_most_popular_repository_per_model_name(self):
        models = [
            {"id": "copy/model", "name": "Wan 2.1 T2V", "downloads": 5, "likes": 1},
            {"id": "Wan-AI/model", "name": "wan 2.1 t2v", "downloads": 100, "likes": 2},
            {"id": "owner/other", "name": "Different model", "downloads": 10, "likes": 0},
        ]

        result = app_module._deduplicate_standalone_models(models)

        self.assertEqual(
            [model["id"] for model in result],
            ["Wan-AI/model", "owner/other"],
        )

    @patch("app._standalone_model_is_complete", return_value=False)
    def test_cached_catalog_removes_duplicate_model_names(self, _is_complete):
        with tempfile.TemporaryDirectory() as temporary_directory:
            inventory_path = Path(temporary_directory) / "catalog.json"
            inventory_path.write_text(
                json.dumps(
                    {
                        "models": [
                            {"id": "copy/model", "name": "Same model", "downloads": 2},
                            {"id": "owner/model", "name": "Same model", "downloads": 20},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(app_module, "STANDALONE_MODEL_INVENTORY_PATH", inventory_path):
                response = self.client.get("/api/standalone/models/cache")
                saved = json.loads(inventory_path.read_text(encoding="utf-8"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual([model["id"] for model in response.get_json()["models"]], ["owner/model"])
        self.assertEqual([model["id"] for model in saved["models"]], ["owner/model"])

    @patch.object(app_module, "_standalone_download_manifest", return_value=None)
    @patch("app.urllib.request.urlopen")
    def test_catalog_follows_all_hugging_face_pages_for_supported_models(
        self, urlopen, _manifest
    ):
        def model_entry(model_id, pipeline):
            return {
                "id": model_id,
                "library_name": "diffusers",
                "tags": ["diffusers", "safetensors", f"diffusers:{pipeline}"],
                "sha": "abc123",
                "downloads": 10,
                "likes": 1,
            }

        def page_response(entries, next_url=None):
            response = MagicMock()
            response.__enter__.return_value = response
            response.read.return_value = json.dumps(entries).encode("utf-8")
            response.headers = {"Link": f'<{next_url}>; rel="next"' if next_url else ""}
            return response

        first_text_page = "https://huggingface.co/api/models?cursor=text-page-2"
        first_image_page = "https://huggingface.co/api/models?cursor=image-page-2"
        urlopen.side_effect = [
            page_response([model_entry("owner/text-first", "WanPipeline")], first_text_page),
            page_response([model_entry("owner/text-second", "LTXPipeline")]),
            page_response([model_entry("owner/image-first", "WanImageToVideoPipeline")], first_image_page),
            page_response([model_entry("owner/image-second", "LTXImageToVideoPipeline")]),
        ]
        with tempfile.TemporaryDirectory() as temporary_directory:
            with patch.object(
                app_module,
                "STANDALONE_MODEL_INVENTORY_PATH",
                Path(temporary_directory) / "catalog.json",
            ):
                result = app_module._fetch_standalone_catalog()

        self.assertEqual(
            {model["id"] for model in result["models"]},
            {
                "owner/text-first",
                "owner/text-second",
                "owner/image-first",
                "owner/image-second",
            },
        )
        self.assertEqual(urlopen.call_count, 4)
        requested_urls = [call.args[0].full_url for call in urlopen.call_args_list]
        self.assertIn(first_text_page, requested_urls)
        self.assertIn(first_image_page, requested_urls)

    @patch.object(app_module, "_standalone_download_manifest", return_value=None)
    @patch("app.urllib.request.urlopen")
    def test_catalog_limits_exact_size_lookups_for_large_results(
        self, urlopen, manifest
    ):
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = [
            json.dumps(
                [
                    {
                        "id": f"owner/model-{index}",
                        "library_name": "diffusers",
                        "tags": ["safetensors", "diffusers:WanPipeline"],
                        "sha": "abc123",
                        "downloads": 100 - index,
                    }
                    for index in range(app_module.STANDALONE_SIZE_LOOKUP_LIMIT + 8)
                ]
            ).encode("utf-8"),
            b"[]",
        ]
        response.headers = {}
        urlopen.return_value = response

        with tempfile.TemporaryDirectory() as temporary_directory:
            with patch.object(
                app_module,
                "STANDALONE_MODEL_INVENTORY_PATH",
                Path(temporary_directory) / "catalog.json",
            ):
                result = app_module._fetch_standalone_catalog()

        self.assertEqual(len(result["models"]), app_module.STANDALONE_SIZE_LOOKUP_LIMIT + 8)
        self.assertEqual(manifest.call_count, app_module.STANDALONE_SIZE_LOOKUP_LIMIT)

    def test_partial_model_is_not_reported_as_installed(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            model_dir = Path(temporary_directory)
            model_index_content = json.dumps({"_class_name": "WanPipeline"})
            (model_dir / "model_index.json").write_text(model_index_content, encoding="utf-8")
            (model_dir / "transformer.safetensors").write_bytes(b"partial")
            model = {
                "pipeline": "WanPipeline",
                "download_files": [
                    {"path": "model_index.json", "size": len(model_index_content.encode("utf-8"))},
                    {"path": "transformer.safetensors", "size": 100},
                ],
            }

            self.assertFalse(app_module._standalone_model_is_complete(model, model_dir))

            (model_dir / "transformer.safetensors").write_bytes(b"x" * 100)
            self.assertTrue(app_module._standalone_model_is_complete(model, model_dir))

    def test_incomplete_hugging_face_download_is_not_reported_as_installed(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            model_dir = Path(temporary_directory)
            (model_dir / "model_index.json").write_text(
                json.dumps({"_class_name": "WanPipeline"}), encoding="utf-8"
            )
            incomplete_file = (
                model_dir
                / ".cache"
                / "huggingface"
                / "download"
                / "weights.safetensors.incomplete"
            )
            incomplete_file.parent.mkdir(parents=True)
            incomplete_file.write_bytes(b"partial")

            self.assertFalse(
                app_module._standalone_model_is_complete(
                    {"pipeline": "WanPipeline"}, model_dir
                )
            )

    def test_cancel_terminates_running_standalone_downloader(self):
        download_id = "cancel-test"
        with tempfile.TemporaryDirectory() as temporary_directory:
            cancel_path = Path(temporary_directory) / "cancel"
            process = Mock()
            process.poll.return_value = None
            app_module.model_downloads[download_id] = {
                "id": download_id,
                "engine": "standalone",
                "status": "running",
                "cancel_path": str(cancel_path),
                "cancel_requested": False,
                "process": process,
            }
            self.addCleanup(app_module.model_downloads.pop, download_id, None)

            response = self.client.post(
                f"/api/standalone/model-downloads/{download_id}/cancel"
            )

        self.assertEqual(response.status_code, 200)
        process.terminate.assert_called_once_with()
        self.assertTrue(app_module.model_downloads[download_id]["cancel_requested"])

if __name__ == "__main__":
    unittest.main()
