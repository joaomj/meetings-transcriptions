# Meeting Recorder

[![CI](https://github.com/joaomj/meetings-transcriptions/actions/workflows/ci.yml/badge.svg)](https://github.com/joaomj/meetings-transcriptions/actions/workflows/ci.yml)

Record a meeting on your Mac (microphone plus system audio), then get a
transcript with speaker labels. No external
recording app needed.

Transcription runs on this Mac: MOSS-Transcribe-Diarize through the MLX
runtime, with no per-minute cost. A 40-minute meeting transcribes in about
6.4 minutes with 1.3 GB of memory per window. Nothing leaves the Mac.

## Requirements

Apple Silicon Mac, macOS 15+, and the Xcode Command Line Tools (Swift).
Everything else is installed by the setup script.

## Setup

```bash
./install.sh
```

`install.sh` does everything: installs UV, FFmpeg, and the
`speech` transcription runtime via Homebrew, builds the Swift recorder,
installs the Python environment, and adds a `meet` alias to `~/.zshrc`.
Transcription weights (~1 GB) download automatically on first use and are
reused after. Restart the terminal after setup (or run
`source ~/.zshrc`).

## Meeting workflow

Start capturing when the meeting begins:

```bash
meet
```

Ctrl-C ends the capture. Recording loads no model, so a meeting never
competes with transcription weights for memory. Process the
session when the machine is free:

```bash
meeting process ~/Meetings/2026-10-19_153000
```

Output lands in `~/Meetings/<session>/` (default session name is the date
and time; `--name` overrides it): `transcript.md`.
Processing refuses to start when the machine is short of memory; see
[docs/operations.md](docs/operations.md#machine-capacity).

```bash
meet --language pt --name "planning"  # Portuguese session with a name
meet --mic "External" --process       # transcribe as soon as you stop
```

Inspect a session, or list microphones (all `meeting` commands work from any folder):

```bash
meeting status ~/Meetings/2026-10-19_153000
meeting devices
```

English is the default language. Set `MEETING_LANGUAGE=pt` to change it.

## Transcription

Each track is cut into five-minute windows with 30 seconds of overlap and
transcribed window by window, so memory stays flat no matter how long the
meeting runs. Speaker labels are stitched across the overlap, so a label can
shift between windows.

Measured on a Mac mini (M4, 16 GB) with a real 40-minute meeting:
**6.4 minutes at 1.3 GB peak**, flat regardless of meeting length because
each window is a separate process.

Transcription runs through the `speech` CLI (MOSS on MLX). Its weights
(~1 GB) download to `~/Library/Caches/qwen3-speech` on first use; after that
the cached copy is used directly, so no network check can stall a run.
Windows with no speech produce no output, which is expected and logged; a
silent window never fails the run.

## Configuration

Transcription settings (`SPEECH_MODEL` int5/int8, `SPEECH_BACKEND` mlx/coreml,
and more): see [docs/configuration.md](docs/configuration.md).

## Docs

- [docs/architecture.md](docs/architecture.md) — pipeline, components, speaker labels.
- [docs/operations.md](docs/operations.md) — session files, outcomes, recovery, troubleshooting.
- [docs/configuration.md](docs/configuration.md) — full environment reference.
- [docs/development.md](docs/development.md) — checks, CI, releases.
- [docs/tinyasr-benchmark.md](docs/tinyasr-benchmark.md) — TinyASR evaluated on
  real meetings and rejected; why MOSS stays.

## License

MIT License - see [LICENSE](LICENSE) file for details.

