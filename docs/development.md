# Development

## Requirements

Apple Silicon Mac, macOS 15+, Python 3.11+, UV, FFmpeg, Swift 6 toolchain, and the `speech` CLI (`brew install speech`).

## Checks

```bash
uv sync --group test
uv run ruff check .
uv run pytest tests/test_hallucinations.py tests/test_meeting_e2e.py tests/test_speech_cli.py tests/test_resources.py -q
swift build -c release --package-path recorder
```

The end-to-end test fakes the `speech` CLI call. It needs no GPU, no weights, and no `speech` binary.

## CI

`.github/workflows/ci.yml` runs on pushes to `main` and on pull requests:

- `check` (macos-15): sync, ruff, pytest, and the release build of
  `recorder/`. The project is macOS-only, so CI runs on a Mac runner.

## Releases

Releases are tag-based. Push a `v*` tag and `.github/workflows/release.yml`
runs the Python checks (ruff and pytest), then creates the GitHub release
with automatically generated notes (categories in `.github/release.yml`).

```bash
git tag v0.7.0
git push origin v0.7.0
gh release view v0.7.0
```

Version the package in `pyproject.toml` before tagging.
