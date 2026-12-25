"""Offline controls for local model choice. No real downloads, devices or inference."""
import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from parlor import engine, llama


class EngineProfiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        for name in engine.PAIRS["fast"]:
            (self.directory / name).write_bytes(b"GGUFfast")
        engine.select(self.directory, "fast")

    def test_selection_priority(self):
        self.assertEqual(engine.profile(self.directory, {}), "fast")
        env = {"PARLOR_ENGINE": "configured"}
        self.assertEqual(engine.profile(self.directory, env), "configured")
        env["LLAMA_SERVER_URL"] = "http://127.0.0.1:8081"
        self.assertEqual(engine.profile(self.directory, env), "external")
        with self.assertRaises(ValueError):
            engine.profile(self.directory, {"PARLOR_ENGINE": "typo"})

    def test_explicit_pair_ignores_stale_env(self):
        with patch.object(llama, "PROFILE", "fast"), patch.object(engine, "MODEL_DIR", self.directory):
            with patch.dict("os.environ", {"MODEL_PATH": "old", "MMPROJ_PATH": "wrong"}):
                self.assertEqual(tuple(Path(x).name for x in llama.resolve_model_paths()), engine.PAIRS["fast"])

    def test_no_download_at_inference_time(self):
        with patch.object(engine, "_fetch") as fetch, patch.object(engine, "MODEL_DIR", self.directory):
            with patch.object(llama, "PROFILE", "quality"), self.assertRaises(FileNotFoundError):
                llama.resolve_model_paths()
            with self.assertRaises(FileNotFoundError):
                engine.select(self.directory, "quality")
            fetch.assert_not_called()
        self.assertEqual(engine.profile(self.directory, {}), "fast")

    def test_bad_header_fails(self):
        (self.directory / engine.PAIRS["fast"][1]).write_bytes(b"html")
        with self.assertRaises(ValueError):
            engine.files(self.directory, "fast")

    def test_bad_download_is_never_selected(self):
        response = io.BytesIO(b"GGUFwrong")
        response.geturl = lambda: "https://huggingface.co/fixture"
        with patch("urllib.request.urlopen", return_value=response), self.assertRaises(ValueError):
            engine.select(self.directory, "quality", download=True)
        self.assertEqual(engine.profile(self.directory, {}), "fast")
        self.assertFalse(any(self.directory.glob("*.partial")))
        self.assertFalse((self.directory / engine.PAIRS["quality"][0]).exists())

    def test_verified_quality_pair_and_rollback(self):
        bodies = [b"GGUFmain", b"GGUFprojector"]
        sums = {name: hashlib.sha256(data).hexdigest() for name, data in zip(engine.QUALITY, bodies)}
        def local_file(url, timeout):
            self.assertIn(engine.REVISION, url)
            data = io.BytesIO(bodies.pop(0))
            data.geturl = lambda: url
            return data
        with patch.dict(engine.QUALITY, sums), patch("urllib.request.urlopen", side_effect=local_file):
            engine.select(self.directory, "quality", download=True)
            self.assertEqual(engine.profile(self.directory, {}), "quality")
            engine.select(self.directory, "quality")
        self.assertEqual([Path(p).read_bytes() for p in engine.files(self.directory, "quality")],
                         [b"GGUFmain", b"GGUFprojector"])
        engine.select(self.directory, "fast")
        self.assertEqual(engine.profile(self.directory, {}), "fast")

    def test_quality_command_uses_auto_fit(self):
        proc = MagicMock()
        proc.poll.return_value = None
        with (patch.object(llama, "PROFILE", "quality"), patch.object(llama, "URL", ""),
              patch.object(llama, "_proc", None), patch.object(llama, "check_build"),
              patch.object(llama, "server_command", return_value=["llama-server"]),
              patch.object(llama, "resolve_model_paths", return_value=("quality", "projector")),
              patch.object(llama.subprocess, "Popen", return_value=proc) as spawn,
              patch.object(llama, "is_healthy", return_value=True)):
            llama.start()
        args = spawn.call_args.args[0]
        self.assertIn("--fit-target", args)
        self.assertNotIn("-ngl", args)
        self.assertIn("--offline", args)
        self.assertEqual(args[args.index("--host")+1], "127.0.0.1")
        self.assertEqual(args[args.index("--mmproj")+1], "projector")
        self.assertIn("99", engine.runtime_flags("fast"))

    def test_preserve_structured_output_and_streaming(self):
        schema = {"type": "object"}
        structured = llama._chat_body([], 42, False, json_schema=schema)
        self.assertEqual(structured["response_format"]["json_schema"]["schema"], schema)
        stream = llama._chat_body([], 42, True)
        self.assertTrue(stream["cache_prompt"])
        self.assertTrue(stream["stream_options"]["include_usage"])
        self.assertFalse(stream["chat_template_kwargs"]["enable_thinking"])

    def test_cleanup_on_exception(self):
        connection = MagicMock()
        connection.request.side_effect = OSError("fixture")
        with patch.object(llama, "_connect", return_value=connection), patch.object(llama, "is_healthy", return_value=True):
            with self.assertRaises(OSError):
                llama.chat_blocking([], 1)
        connection.close.assert_called_once()
