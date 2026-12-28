"""Transcription through the `speech` command line tool.

`speech` runs MOSS-Transcribe-Diarize on Apple Silicon through MLX, using
roughly 1.3 GB for ten minutes of audio. It prints a human-readable report
rather than JSON, so this module owns that format.

Install with `brew install speech`. The first run downloads quantized weights.
"""

import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .logging_utils import logger
from .meeting_audio import read_wav_header

# Two leading spaces, then [start-end][Sxx] text.
SEGMENT_PATTERN = re.compile(r"^\s*\[([\d.]+)s-([\d.]+)s\]\[(S\d+)\]\s*(.*)$")
# Bare [12.34] markers the model emits while repeating itself.
TIMESTAMP_MARKER = re.compile(r"\[\d+\.\d{2}\]")
MIN_MAX_TOKENS = 600
MAX_MAX_TOKENS = 12000
# Repo ids the speech CLI resolves its short names to, per backend. Used only
# to find an already-downloaded bundle in the CLI's cache.
MODEL_CACHE_REPOS = {
    ("mlx", "int5"): "aufklarer/MOSS-Transcribe-Diarize-0.9B-MLX-5bit",
    ("mlx", "int8"): "aufklarer/MOSS-Transcribe-Diarize-0.9B-MLX-INT8",
    ("coreml", "int8"): "aufklarer/MOSS-Transcribe-Diarize-0.9B-CoreML-INT8",
    ("coreml", "fp16"): "aufklarer/MOSS-Transcribe-Diarize-0.9B-CoreML-FP16",
}
# A download failure is worth retrying minutes later: Hugging Face rate-limits
# (HTTP 429) bursts of unauthenticated tree-listing requests, and the CLI's own
# five rapid retries all land inside the same window. Anything else is a real
# failure and fails at once.
TRANSIENT_DOWNLOAD_MARKERS = (
    "HTTP 429",
    "HTTP 502",
    "HTTP 503",
    "failedToDownload",
    "Failed to download",
)
DEFAULT_DOWNLOAD_RETRIES = 3
DEFAULT_DOWNLOAD_RETRY_DELAY_SECONDS = 60.0


class SpeechCliError(RuntimeError):
    """The speech CLI is missing, failed, or returned something unparseable."""


def parse_segments(output: str) -> list[dict[str, object]]:
    """Extracts timestamped speaker segments from the CLI report."""
    segments: list[dict[str, object]] = []
    for line in output.splitlines():
        match = SEGMENT_PATTERN.match(line)
        if not match:
            continue
        start, end, speaker, text = match.groups()
        text = text.strip()
        if not text:
            continue
        segments.append(
            {
                "start": float(start),
                "end": float(end),
                "text": text,
                "speaker_raw": speaker,
            }
        )
    return segments


def binary(settings) -> str:
    configured = settings.speech_bin
    if configured:
        return str(configured)
    found = shutil.which("speech")
    if not found:
        raise SpeechCliError(
            "The `speech` command is not installed. Install it with `brew install speech`."
        )
    return found



def _cache_roots() -> list[Path]:
    """Where the speech CLI stores downloaded model bundles."""
    roots = []
    if sys.platform == "darwin":
        roots.append(Path.home() / "Library" / "Caches" / "qwen3-speech" / "models")
    roots.append(Path.home() / ".cache" / "qwen3-speech" / "models")
    return roots


def _bundle_complete(path: Path) -> bool:
    """True when a cached bundle looks fully downloaded, not a partial fetch."""
    if not (path / "config.json").is_file():
        return False
    weights = [
        entry
        for entry in path.iterdir()
        if entry.is_file()
        and entry.suffix in {".safetensors", ".mlmodelc"}
        and entry.stat().st_size > 0
    ]
    return bool(weights)


def resolve_model(settings) -> str:
    """Returns the --model argument, preferring an already-downloaded bundle.

    Given a local directory, the speech CLI loads the weights straight from
    disk and never contacts Hugging Face. Given the short name, it re-checks
    the remote tree listing on every run, so a rate-limited (HTTP 429)
    afternoon fails processing even though the weights are already here.
    """
    model = str(settings.speech_model)
    if Path(model).expanduser().is_dir():
        return model
    repo = MODEL_CACHE_REPOS.get(((settings.speech_backend or "").lower(), model.lower()))
    if repo is None and "/" in model:
        repo = model
    if repo is None:
        return model
    for root in _cache_roots():
        candidate = root / repo
        if _bundle_complete(candidate):
            logger.info("Using cached speech model at %s", candidate)
            return str(candidate)
    return model


def _is_transient_download_failure(output: str) -> bool:
    return any(marker in output for marker in TRANSIENT_DOWNLOAD_MARKERS)


def token_budget(duration_seconds: float) -> int:
    """Caps generated tokens for a window.

    Human speech needs a few tokens per second; twelve leaves a wide margin and
    still stops runaway repetition well before the CLI's own default.
    """
    return max(MIN_MAX_TOKENS, min(MAX_MAX_TOKENS, int(duration_seconds * 12)))


def transcribe(
    audio: Path,
    settings,
    language: str | None = None,
    max_tokens: int | None = None,
) -> list[dict[str, object]]:
    """Transcribes one audio file through the speech CLI."""
    if max_tokens is None:
        duration = read_wav_header(audio)[1]
        max_tokens = token_budget(duration)
    cmd = [
        binary(settings),
        "transcribe",
        str(audio),
        "--engine",
        settings.speech_engine,
        "--backend",
        settings.speech_backend,
        "--model",
        resolve_model(settings),
        "--max-tokens",
        str(max_tokens),
    ]
    if language:
        cmd += ["--language", language]
    retries = max(0, int(getattr(settings, "speech_download_retries", DEFAULT_DOWNLOAD_RETRIES)))
    retry_delay = float(
        getattr(
            settings,
            "speech_download_retry_delay_seconds",
            DEFAULT_DOWNLOAD_RETRY_DELAY_SECONDS,
        )
    )
    result = None
    for attempt in range(retries + 1):
        try:
            result = subprocess.run(  # noqa: S603
                cmd,
                capture_output=True,
                text=True,
                timeout=settings.speech_timeout_seconds,
                check=False,
            )
        except FileNotFoundError as exc:
            raise SpeechCliError(f"The `speech` command could not run: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise SpeechCliError(
                f"speech CLI exceeded {settings.speech_timeout_seconds:.0f}s on {audio.name}"
            ) from exc
        if result.returncode == 0:
            break
        output = (result.stderr or "") + (result.stdout or "")
        if _is_transient_download_failure(output) and attempt < retries:
            wait = retry_delay * 2**attempt
            logger.warning(
                "%s: model download failed (transient); retrying in %.0fs "
                "(attempt %d of %d)",
                audio.name,
                wait,
                attempt + 2,
                retries + 1,
            )
            time.sleep(wait)
            continue
        detail = (result.stderr or result.stdout).strip().splitlines()
        guidance = ""
        if _is_transient_download_failure(output):
            guidance = (
                " Hugging Face rate-limited the model download (HTTP 429 or a "
                "network error). Wait a few minutes and rerun processing: the "
                "recording is kept and finished windows are reused."
            )
        raise SpeechCliError(
            f"speech CLI failed on {audio.name} (exit {result.returncode}): "
            f"{detail[-1] if detail else 'no output'}{guidance}"
        )
    if result is None:  # pragma: no cover - loop only exits via break or raise
        raise SpeechCliError(f"speech CLI produced no result for {audio.name}")
    if "Result:" not in result.stdout:
        raise SpeechCliError(
            f"speech CLI printed no transcript report for {audio.name}; "
            "its output format may have changed."
        )
    segments = parse_segments(result.stdout)
    if not segments:
        # Non-speech audio has no valid transcript: the model either emits
        # nothing or repeats timestamp markers until the token cap. Both mean
        # "no words in this window", which is a normal outcome, not a failure.
        markers = len(TIMESTAMP_MARKER.findall(result.stdout))
        reason = "hit the token cap" if "maximumTokens" in result.stdout else "ended early"
        logger.info(
            "%s: no words in this window (%s, %d timestamp markers)", audio.name, reason, markers
        )
        return []
    logger.info(
        "%s: %d segments via speech (%s)", audio.name, len(segments), settings.speech_backend
    )
    return segments
