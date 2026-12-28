"""Model-cache and download-retry behaviour for the speech CLI wrapper.

Why this exists: processing once failed outright because Hugging Face
rate-limited (HTTP 429) the speech CLI's tree-listing check, even though the
model bundle was already fully downloaded on disk. Passing the cached local
directory skips that network check entirely; a genuinely missing bundle
still downloads, and a rate-limited download is retried minutes apart
instead of failing the whole session.
"""

import unittest
from dataclasses import dataclass, field
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from transcribe_diarize_app import speech_cli
from transcribe_diarize_app.speech_cli import SpeechCliError, resolve_model, transcribe

SUCCESS_OUTPUT = "Result: Hello there.\nSegments:\n  [0.00s-1.00s][S01] Hello there.\n"
RATE_LIMIT_OUTPUT = (
    'Error: modelLoadFailed(modelId: "aufklarer/MOSS-Transcribe-Diarize-0.9B-MLX-5bit", '
    'reason: "Failed to download the MOSS MLX bundle", underlying: '
    'failedToDownload("... after 5 attempts: tree listing HTTP 429"))\n'
)


@dataclass
class FakeSettings:
    speech_bin: Path | None = None
    speech_engine: str = "moss"
    speech_backend: str = "mlx"
    speech_model: str = "int5"
    speech_timeout_seconds: float = 60.0
    speech_download_retries: int = 3
    speech_download_retry_delay_seconds: float = 60.0


@dataclass
class FakeResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


@dataclass
class FakeRunner:
    results: list[FakeResult]
    commands: list[list[str]] = field(default_factory=list)

    def __call__(self, cmd, **_kwargs):
        self.commands.append(list(cmd))
        return self.results.pop(0)


class ResolveModelTests(unittest.TestCase):
    def make_bundle(self, root: Path, complete: bool = True) -> Path:
        bundle = root / "aufklarer" / "MOSS-Transcribe-Diarize-0.9B-MLX-5bit"
        bundle.mkdir(parents=True)
        if complete:
            (bundle / "config.json").write_text("{}", encoding="utf-8")
            (bundle / "decoder.safetensors").write_bytes(b"weights")
        return bundle

    def test_cached_bundle_is_used_as_local_path(self) -> None:
        with TemporaryDirectory() as tmp:
            bundle = self.make_bundle(Path(tmp))
            with patch.object(speech_cli, "_cache_roots", return_value=[Path(tmp)]):
                self.assertEqual(resolve_model(FakeSettings()), str(bundle))

    def test_incomplete_bundle_falls_back_to_short_name(self) -> None:
        with TemporaryDirectory() as tmp:
            self.make_bundle(Path(tmp), complete=False)
            with patch.object(speech_cli, "_cache_roots", return_value=[Path(tmp)]):
                self.assertEqual(resolve_model(FakeSettings()), "int5")

    def test_repo_id_resolves_to_cached_bundle(self) -> None:
        with TemporaryDirectory() as tmp:
            bundle = self.make_bundle(Path(tmp))
            settings = FakeSettings(speech_model="aufklarer/MOSS-Transcribe-Diarize-0.9B-MLX-5bit")
            with patch.object(speech_cli, "_cache_roots", return_value=[Path(tmp)]):
                self.assertEqual(resolve_model(settings), str(bundle))

    def test_local_path_passes_through(self) -> None:
        with TemporaryDirectory() as tmp:
            settings = FakeSettings(speech_model=tmp)
            self.assertEqual(resolve_model(settings), tmp)


class TranscribeRetryTests(unittest.TestCase):
    def run_transcribe(self, runner: FakeRunner, settings: FakeSettings | None = None):
        settings = settings or FakeSettings()
        sleeps: list[float] = []
        with (
            patch.object(speech_cli.subprocess, "run", side_effect=runner),
            patch.object(speech_cli.time, "sleep", side_effect=sleeps.append),
            patch.object(speech_cli, "_cache_roots", return_value=[]),
        ):
            segments = transcribe(Path("window.wav"), settings, language="en", max_tokens=600)
        return segments, sleeps

    def test_rate_limited_download_is_retried_with_backoff(self) -> None:
        runner = FakeRunner(
            [
                FakeResult(1, "", RATE_LIMIT_OUTPUT),
                FakeResult(1, "", RATE_LIMIT_OUTPUT),
                FakeResult(0, SUCCESS_OUTPUT),
            ]
        )
        segments, sleeps = self.run_transcribe(runner)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0]["text"], "Hello there.")
        self.assertEqual(len(runner.commands), 3)
        self.assertEqual(sleeps, [60.0, 120.0])

    def test_non_download_failure_is_not_retried(self) -> None:
        runner = FakeRunner([FakeResult(1, "", "Error: unsupported audio")])
        with self.assertRaises(SpeechCliError):
            self.run_transcribe(runner)
        self.assertEqual(len(runner.commands), 1)

    def test_exhausted_retries_explain_rate_limit_and_rerun(self) -> None:
        runner = FakeRunner([FakeResult(1, "", RATE_LIMIT_OUTPUT)] * 4)
        with self.assertRaises(SpeechCliError) as caught:
            self.run_transcribe(runner)
        self.assertEqual(len(runner.commands), 4)
        message = str(caught.exception)
        self.assertIn("rate-limited", message)
        self.assertIn("rerun", message)

    def test_command_uses_resolved_local_model(self) -> None:
        with TemporaryDirectory() as tmp:
            bundle = Path(tmp) / "aufklarer" / "MOSS-Transcribe-Diarize-0.9B-MLX-5bit"
            bundle.mkdir(parents=True)
            (bundle / "config.json").write_text("{}", encoding="utf-8")
            (bundle / "decoder.safetensors").write_bytes(b"weights")
            runner = FakeRunner([FakeResult(0, SUCCESS_OUTPUT)])
            with (
                patch.object(speech_cli.subprocess, "run", side_effect=runner),
                patch.object(speech_cli, "_cache_roots", return_value=[Path(tmp)]),
            ):
                transcribe(Path("window.wav"), FakeSettings(), language="en", max_tokens=600)
            command = runner.commands[0]
            self.assertEqual(command[command.index("--model") + 1], str(bundle))


if __name__ == "__main__":
    unittest.main()
