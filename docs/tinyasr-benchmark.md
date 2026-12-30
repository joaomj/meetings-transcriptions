# TinyASR benchmark on real meetings (2026-12-30)

**Verdict: keep MOSS. TinyASR is about 9x faster but drops real content on
the microphone track of our meetings, so it does not replace MOSS here.**

Telegram's TinyASR (Hugging Face `TelegramMessenger/TinyASR`) is a 32 MiB
INT4 Zipformer pack with punctuation, word timestamps, and a built-in
Silero VAD — but no speaker labels. This benchmark tested whether it could
replace MOSS-Transcribe-Diarize for transcription on this machine.

## Method

- Machine: Mac mini, Apple M4, 16 GB (the reference machine in the README).
- Audio: 8 clips of 240 s each (32 minutes total) — the densest-speech
  4-minute window of each track (mic and system) from 4 processed meetings
  in `~/Meetings`, taken from the pipeline-normalized `work/<track>-16k.wav`.
- TinyASR: `en-es-it-pt` quantized pack (32 MiB gzipped) plus Silero VAD,
  built from `github.com/dkaraush/tinyasr` (`cargo build --release
  --features c-api`), driven through the C file API (full-context pass,
  beam 4, 4 threads).
- MOSS: fresh `speech transcribe` runs (MLX, int5, cached bundle) on the
  same clips, timed with `/usr/bin/time -l`.
- Reference: the existing MOSS segments from when each meeting was
  processed. There are no human reference transcripts, so figures below
  are *agreement with MOSS*, not absolute accuracy. A fresh MOSS run agrees
  with the cached MOSS output at 7.3% WER — that is the noise floor.
  "Content WER" additionally strips filler words (uh/um) and immediate
  repeats from both sides.

## Speed and memory

| | TinyASR | MOSS (MLX int5) |
|---|---|---|
| 32 min of audio | 17.7 s (108x realtime) | 161 s (12x realtime) |
| Peak memory (one clip each) | 256 MiB | 1,173 MiB |
| Model download | ~34 MB incl. VAD | ~1 GB |

Extrapolated to a 40-minute meeting (both tracks): under a minute vs the
measured 6.4 minutes for MOSS.

## Agreement with existing MOSS transcripts

| Clip | Content WER | Words (TinyASR / MOSS) |
|---|---|---|
| interview-2026-11-19 mic | 0.275 | 345 / 426 |
| interview-2026-11-19 system | 0.162 | 503 / 551 |
| prudentia-x1-abdu-2026-12-17 mic | 0.506 | 162 / 255 |
| prudentia-x1-abdu-2026-12-17 system | 0.107 | 494 / 534 |
| xseed-ian-2026-12-29 mic | 0.178 | 392 / 415 |
| xseed-ian-2026-12-29 system | 0.223 | 352 / 408 |
| interview-2026-12-01 mic | 0.220 | 305 / 345 |
| interview-2026-12-01 system | 0.155 | 560 / 586 |
| **Mic track overall** | **0.275** | |
| **System track overall** | **0.158** | |

Errors are overwhelmingly deletions (mic: 27% of MOSS words absent in
TinyASR; system: 12%), not substitutions. Some deleted words are filler
and false starts that TinyASR tidies away, but whole content sentences
are missing too (e.g. "It proved almost doubled the number of pages sent
to the image model" — entirely absent from TinyASR output).

## Checks that the result is real

- Driver correctness: on generated clean speech with known text
  (macOS `say`), TinyASR transcribed word-perfectly.
- Not a chunking or beam artifact: 1 s / 5 s / whole-file pushes and
  beam 4 vs 8 give the same deletions.
- Not quiet audio: dropped sentences sit at the same loudness
  (-22 dBFS RMS) as kept ones, and the system track is silent during them.
- Amplifying the worst mic clip by +12 dB recovers some words
  (164 -> 188) but the dropped sentences stay dropped.
- Tie-breaker: Parakeet (via the `speech` CLI) on the worst mic clip
  clearly hears the sentences TinyASR missed ("improved almost doubled
  the number of pages sent to the image module", "...adds a little bit
  of latency..."), confirming the content is in the audio and MOSS is
  not inventing it.

## Why this fits the positive reports elsewhere

TinyASR's praise comes from dictation apps: a close-talk microphone
centimeters from the mouth, quiet rooms, clear speech. Our mic track is
a distant webcam microphone — reverberant, fast, accented speech. Those
are different conditions, and TinyASR is weak exactly in ours;
Teknium's public benchmark likewise shows its meeting-audio error rate
(17%) at roughly double the best models tested.

## Limitations

- No human reference: agreement with MOSS overstates disagreement if
  MOSS hallucinates, though the tie-breaker check above supports MOSS
  on the inspected deletions.
- Small sample: 4 meetings, all English. All 30 processed meetings in
  `~/Meetings` are English, so Portuguese (a supported language) could
  not be tested locally; TinyASR publishes 6.5% WER (FLEURS) for
  Portuguese vs no published Portuguese figure for MOSS.
- TinyASR has no diarization, so the system track would still need a
  separate speaker-labeling step even if its transcript quality sufficed.

If meetings move to a close-talk microphone or headset, re-run this
benchmark — the result may flip.
