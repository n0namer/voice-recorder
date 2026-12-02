# Russian-first timestamped batch benchmark — 2026-12-02

## Decision

Select forced Russian (`language="ru"`) and `BatchedInferencePipeline` batch size 16 for the current Stargrad Voice workload. Keep word timestamps enabled, independent Silero VAD, source-relative offsets, and review gating. Do not install WhisperX/PyTorch in this phase.

## Same-sample benchmark

- Sample: 10 newest source-capture-time recordings dated 2026-12-02, sequences 341–350; source SHA-256 matched the Drive manifest for all 10.
- Runtime: WDA RTX 3060 Laptop GPU, faster-whisper large-v3-turbo, CUDA `int8_float16`, CTranslate2 CUDA device count 1.
- Batch 8: ASR time sum 4.977 s, 13 segments, 26 words.
- Batch 16: ASR time sum 4.345 s, 13 segments, 26 words; 12.7% faster than batch 8 in this same-sample run.
- Transcript token sequence similarity: 1.0 for all 10 files (10/10 identical).
- Both configurations produced one raw zero-duration word timestamp in sequence 341; no bad segment bounds or other bad word bounds were observed.
- This is a throughput/behavior pilot, not a human-labelled accuracy benchmark. It does not establish WER or transcript correctness.

Raw timestamp handling: the production runner smoke-tested sequence 341 using the actual GPU/model and batch 16 in a temporary output root. It persisted one mapped word, moved the zero-duration raw word into `unmapped_words`, emitted no invalid mapped word interval, and set `REVIEW_REQUIRED` with `UNCERTAIN_VAD_INTERVAL` and `INVALID_WORD_TIMESTAMPS`. No production transcript was changed by the smoke test.

## Why Russian overrides the previous auto-language decision

The earlier 40-file benchmark (sequences 299–338) was a mixed-language general-archive sample and correctly warned against forcing Russian globally without a workload decision. The user has now explicitly clarified the operating context: the latest source-capture-date recordings are the user's own and the restaurant workload is overwhelmingly Russian. The previous auto-language outputs for the 10 newest files had labels `fr`, `en`, and `ja`, with fragments such as `Merci`, `You`, and Japanese outro text. That auto-language behavior is not useful for the clarified workload. Forced Russian is now an explicit user-directed operating policy, not a general claim that every possible archive recording is Russian.

The new Russian-first batch pilot produced Russian hypotheses for all 10 files. Several short VAD windows produced the repeated phrase `Продолжение следует...`; this may be a weak-signal/hallucination pattern and is not accepted as a verified transcript. The runner retains `REVIEW_REQUIRED` where VAD, timestamp, or ASR evidence is uncertain. No machine hypothesis is marked human-reviewed.

## Capture-time ordering and production scope

- Select and order by capture timestamp encoded in the recording filename (`dt`/`tm`/UTC fields), not Windows file creation time, Drive modified time, or download order.
- Initial controlled snapshot: 354 incoming M4A files, 354 manifest matches, zero inventory errors; 133 files had source capture date 2026-12-02 and prior JSON outputs. The other 34 unparseable legacy filenames are older 2026-11-30 files and were excluded rather than guessed from filesystem timestamps.
- After scheduled DriveSync, the current inventory grew to 357 M4A / 357 manifest rows, with 136 current-day recordings. Three new files (seq351–353) arrived after the controlled snapshot and were processed by the scheduled incremental runner.
- Production command: `C:\StargradVoiceData\.venv\Scripts\python.exe C:\StargradVoiceData\run_today_ru_batched_20261202.py`. It uses forced Russian, batch 16, timestamps ON, newest-first ordering, `--created-date 2026-12-02`, and `--force`. Each previous JSON/TXT was archived before replacement.
- Controlled reprocess: 133/133 current-day files reprocessed; 113 REVIEW_REQUIRED and 20 VAD_NO_SPEECH; all 133 prior JSON outputs archived. Three later files (seq351–353) were processed by the incremental task with the same Russian/batch-16 configuration. Final current-day totals: 136 files, 116 REVIEW_REQUIRED and 20 VAD_NO_SPEECH; 137 raw word timestamps and 38 segments quarantined; zero invalid mapped segment/word bounds, zero SHA mismatches, and zero missing outputs.
- Full archive audit after scheduled incremental: 357/357 incoming M4A, 357 manifest rows, 357 JSON outputs; zero missing outputs, SHA/manifest/size mismatches, bad segment bounds, invalid JSON, missing local files, duplicate Drive IDs, or partial files. Overall review queue: 188 machine hypotheses.
- Scheduled task readback: DriveSync and ASR are Enabled/Ready, both LastTaskResult=0, no locks remain. `asr_batch_summary.json` confirms `language=ru`, `batch_size=16`, `newest_first=true`; 354 existing outputs were SHA-matched/skipped and the three new recordings were processed.

## Historical benchmark retained

`docs/reports/2026-12-02-asr-gpu-benchmark.md` retains the earlier 40-file benchmark unchanged. Its mixed-language conclusions remain valid for a mixed-language archive; the user's later Russian-only workload clarification supersedes only the operational language policy for the current Stargrad Voice pipeline.

## Evidence files

- `C:\StargradVoiceData\reports\ru_batch_timestamps_benchmark_2026-12-02.json`
- `C:\StargradVoiceData\smoke_batch_runner_20261202.py` (temporary output root; production archive untouched)
- `C:\StargradVoiceData\run_today_ru_batched_20261202.py` (date-scoped runner)
- `C:\StargradVoiceData\reports\asr_batch_summary.json` and `asr_integrity_audit_final.json` after the controlled run completes.
## Russian transcript spot-check

During the production reprocess, spot-checks of sequences 335, 336, 333, 329, 322, 319, and 315 contained coherent Russian speech, confirming that forced Russian recovers the intended language where auto-detection previously emitted English/French/Japanese fragments. Some files also contain repeated outro-like hypotheses; these remain review-only. Sequence 336 had 28 raw zero-duration word timestamps; all were excluded from mapped word intervals and preserved in `unmapped_words`, so the file remains `REVIEW_REQUIRED`. This is evidence of language correction, not human transcript acceptance.