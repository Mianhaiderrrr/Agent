import contextlib
import importlib.util
import io
import json
import sys
import types
import unittest
from unittest.mock import MagicMock, patch
from pathlib import Path


class ASRWorkerTests(unittest.TestCase):
    def setUp(self):
        fake = types.ModuleType("faster_whisper")
        self.model_class = MagicMock()
        fake.WhisperModel = self.model_class

        spec = importlib.util.spec_from_file_location(
            "asr_worker_test_module",
            Path(__file__).resolve().parents[1] / "app" / "asr_worker.py",
        )
        self.module = importlib.util.module_from_spec(spec)

        with patch.dict(sys.modules, {"faster_whisper": fake}):
            spec.loader.exec_module(self.module)

    def test_invalid_arguments_exit_before_model_creation(self):
        with patch.object(self.module.sys, "argv", ["asr_worker.py"]):
            with self.assertRaisesRegex(SystemExit, "Usage:"):
                self.module.main()
        self.model_class.assert_not_called()

    def test_transcription_parameters_and_json_output(self):
        model = self.model_class.return_value
        model.transcribe.return_value = (
            [types.SimpleNamespace(text="  Hello "),
             types.SimpleNamespace(text="世界  ")],
            types.SimpleNamespace(
                language="zh",
                language_probability=0.98,
            ),
        )

        output = io.StringIO()
        with patch.object(
            self.module.sys, "argv",
            ["asr_worker.py", "sample.wav", "tiny"],
        ), contextlib.redirect_stdout(output):
            self.module.main()

        self.model_class.assert_called_once_with(
            "tiny", device="cpu", compute_type="int8"
        )
        model.transcribe.assert_called_once_with(
            "sample.wav",
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )

        result = json.loads(output.getvalue())
        self.assertEqual(result["text"], "Hello 世界")
        self.assertEqual(result["language"], "zh")
        self.assertEqual(result["language_probability"], 0.98)
        self.assertEqual(result["model"], "tiny")
        self.assertIn("世界", output.getvalue())

    def test_empty_transcription_returns_empty_text(self):
        model = self.model_class.return_value
        model.transcribe.return_value = (
            [],
            types.SimpleNamespace(
                language="en", language_probability=0.0
            ),
        )
        output = io.StringIO()

        with patch.object(
            self.module.sys, "argv",
            ["asr_worker.py", "empty.wav", "base"],
        ), contextlib.redirect_stdout(output):
            self.module.main()

        self.assertEqual(json.loads(output.getvalue())["text"], "")

    def test_transcription_error_propagates(self):
        model = self.model_class.return_value
        model.transcribe.side_effect = RuntimeError("transcription failed")

        with patch.object(
            self.module.sys, "argv",
            ["asr_worker.py", "bad.wav", "base"],
        ):
            with self.assertRaisesRegex(RuntimeError, "transcription failed"):
                self.module.main()


if __name__ == "__main__":
    unittest.main()