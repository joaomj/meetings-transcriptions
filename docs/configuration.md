# Configuration

Settings are environment variables (or the git-ignored `.env` in the
project root, read from any working directory) via `pydantic-settings`.
See the project-root env template for the two variables below.

Only two settings exist, both binary path overrides:

| Variable | Default | Purpose |
|----------|---------|---------|
| `SPEECH_BIN` | `speech` on PATH | Path to the `speech` CLI binary. |
| `MEETREC_BIN` | release build under `recorder/.build` | Path to the recorder binary. |

Everything else is fixed by design. Transcription always runs MOSS
(int5 weights, MLX backend) through the `speech` CLI, installed by
`install.sh` (`brew install speech` on an existing machine). The weights
(~1 GB) download on first use to
`~/Library/Caches/qwen3-speech/models/aufklarer/`; afterwards the cached
bundle is passed to the CLI as a local directory, so later runs do not
re-check Hugging Face and cannot be stalled by its rate limiting (a
rate-limited first download is retried minutes apart automatically).

Language is chosen per run with `--language en|pt` (default `en`) on
`meeting record` and `meeting process`.
