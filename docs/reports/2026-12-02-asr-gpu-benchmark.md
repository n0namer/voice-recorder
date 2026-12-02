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

## Superseding operational decision — Russian-first batch (2026-12-02, later user clarification)

The earlier decision above remains the historical result of the mixed-language 40-file experiment (sequences 299–338). It is superseded for the current restaurant workload by the explicit user instruction that the latest source-capture-date recordings are the user's own and the operating language is Russian. The production policy is now forced `language="ru"`; automatic language detection is not used for this workload.

Same-sample test on the 10 newest 2026-12-02 recordings (sequences 341–350), with timestamps ON and source SHA verified: batch 8 ASR sum 4.977 s; batch 16 4.345 s (~12.7% faster); transcript sequence similarity 10/10 exact. Both emitted one raw zero-duration word on seq341; the real production runner smoke test confirmed this token is quarantined in `unmapped_words`, not persisted as an invalid mapped interval, and forces `REVIEW_REQUIRED`. Batch 16 is selected. Full details: `docs/reports/2026-12-02-russian-batch-timestamp-benchmark.md`.

Capture-time priority is newest-first using source filename `dt`/`tm` metadata, never download/Windows file timestamps. The date-scoped production reprocess covers all 133 files captured on 2026-12-02 from the 354-file inventory snapshot; previous JSON/TXT hypotheses are archived before replacement. The 34 unparseable legacy filenames are older 2026-11-30 items and are excluded from this date filter rather than guessed.

WhisperX/PyTorch remain out of the production stack. Keep Silero VAD v6 ONNX on CPU, faster-whisper large-v3-turbo on CUDA `int8_float16`, one model per invocation, word timestamps ON, and review gating. Machine-generated text is not human-verified.