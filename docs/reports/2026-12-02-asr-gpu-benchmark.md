# Stargrad Voice ASR GPU benchmark — 2026-12-02

## Runtime facts

- WDA: RTX 3060 Laptop 6 GB.
- ASR runtime: faster-whisper 1.2.1, CTranslate2 4.9.1, large-v3-turbo, CUDA int8_float16.
- Independent VAD: Silero VAD v6 ONNX on CPU.
- WhisperX and PyTorch are not installed in the active WDA ASR environment; no WhisperX benchmark was run.
- CUDA proof from a live recognition run: CTranslate2 detected one CUDA device; RTX 3060 reached 100% utilization, about 1.3–2.6 GB VRAM and up to 76 W.
- The canonical all-ingested runner imports processing/run_asr.py and loads one WhisperModel before its per-file loop. It does not reload the model for every recording.

## Controlled 40-file comparison

Sample: recording sequences 299–338. All 40 were already marked for review in the baseline; this is a throughput/behavior pilot, not a human-labelled accuracy benchmark.

| Configuration | Wall time | ASR time sum | Segments | Words | Zero-duration word timestamps | Bad segment bounds |
|---|---:|---:|---:|---:|---:|---:|
| Batch 8, int8_float16, auto language, timestamps ON | 220.023 s | 160.481 s | 446 | 4,400 | 73 | 2 |
| Batch 8, int8_float16, auto language, timestamps OFF | 157.974 s | 105.270 s | 298 | 4,416 | 87 | 2 |
| Batch 8, int8_float16, forced Russian, timestamps OFF | 138.029 s | 93.101 s | 298 | 4,430 | 94 | 2 |

Interpretation:
- Disabling timestamps reduced wall time by 28.2%, but the result still had 87 zero-duration word timestamps and 2 segment-bound violations. It does not satisfy the source-timeline contract.
- Forced Russian reduced wall time by 12.6% versus auto-language/no-timestamps, but changed all 40 language labels to Russian. Auto detection agreed with the baseline for 40/40 files and classified the sample as 34 Russian, 1 Japanese, and 5 English. Do not force Russian globally.
- Timestamped batch output is the only one of these three that retains the intended timing mode, but its 73 zero-duration word timestamps and 2 bad segment bounds mean it is not eligible for production adoption.

## Smaller batch/precision checks

- Batch size 8, int8_float16: 26.822 s total ASR for sequences 297, 310, 312.
- Batch size 16, int8_float16: 28.024 s for sequences 310, 312, 335. The samples differ, so this is suggestive only; batch 16 showed no demonstrated advantage.
- Batch size 8, float16: 23.854 s for sequences 310, 312, 335. There is no exact same-sample int8 comparison in this run; do not claim a precision speedup or quality equivalence.

## Decision

Keep the canonical production path unchanged: independent VAD → timestamped faster-whisper CUDA ASR → source-relative offset restoration and UTC mapping → REVIEW_REQUIRED where evidence is uncertain. Keep automatic language detection. Do not deploy the batch pilot until timestamp/word-boundary invariants pass and transcript quality is checked against human-labelled audio.

WhisperX is not required to accelerate the current ASR path. It would add a separate PyTorch/dependency stack and is more relevant to a later forced-alignment/diarization evaluation. Do not install it as an unmeasured optimization.

## Current archive integrity snapshot

Final readback after the 20:03 scheduled incremental pass: 346 M4A, 346 manifest rows, 346 JSON outputs; zero missing outputs, source/manifest SHA mismatches, manifest omissions, size mismatches, segment-bound errors, invalid JSON, missing local files, duplicate Drive IDs, or partial files. Statuses: 19 TRANSCRIBED, 72 TRANSCRIBED_REVIEW, 177 REVIEW_REQUIRED, 40 NO_SIGNAL, 38 VAD_NO_SPEECH. Manual-review queue: 177. Machine hypotheses only; no human verification is claimed.
