# Russian-first batched ASR Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Reprocess the newest Stargrad Voice recordings in Russian-first mode using timestamp-preserving GPU batching, then make that configuration the default for new recordings.

**Architecture:** Keep independent Silero VAD v6 ONNX on CPU and faster-whisper large-v3-turbo on CUDA int8_float16. Use BatchedInferencePipeline on VAD clip timestamps with word timestamps enabled; order inputs by capture time parsed from the filename. Preserve existing transcript hypotheses through the current version archive before forced replacement.

**Spec:** docs/superpowers/specs/2026-12-02-russian-first-batched-asr-design.md

## Global constraints

- Work only in WDA worktree `C:\Users\USER\Documents\DEV\Stargrad\.worktrees\voice-recorder-vad-before-asr-20261202`.
- Do not modify the primary checkout's unrelated dirty docs.
- Do not install WhisperX/PyTorch or change the Android app.
- Do not run `without_timestamps=True`.
- Do not reprocess older archive files; force-reprocess only capture date 2026-12-02.
- Keep source M4A immutable and SHA-256 verified.
- Keep the existing transcript version archive; never silently overwrite prior hypotheses.
- Do not claim human transcript acceptance.

## Task 1: Add regression tests for language and capture-time ordering

**Files:**
- Create: `processing/test_asr_selection.py`

- [x] Add a test proving forced mode passes `language="ru"` to every inference call.
- [x] Add filename ordering tests for `rec_mid..._dtYYYYMMDD_tmHHMMSS...`, `rec_mid..._tmYYYYMMDDTHHMMSS...`, and the legacy `rec_YYYYMMDD_HHMMSS...` pattern.
- [x] Add a mixed-date test proving newest capture date sorts first, regardless of filesystem or manifest order.
- [x] Run `C:\StargradVoiceData\.venv\Scripts\python.exe -m unittest discover -s processing -p test_asr_selection.py -v`; observe the new tests fail for the missing behavior.

Expected: the new tests fail before implementation for missing language/selection behavior; existing tests remain discoverable.

## Task 2: Implement forced-Russian, timestamp-preserving batch inference

**Files:**
- Modify: `processing/run_asr.py`
- Modify: `processing/test_asr_selection.py`

- [x] Add CLI options `--language` (default `ru`), `--batch-size` (default 16 after same-sample benchmark), `--newest-first` (default true), and `--created-date` (optional YYYY-MM-DD filter parsed from capture metadata).
- [x] Add a deterministic capture-time parser using the project's supported filename formats; reject unparseable dates from date-filtered runs rather than guessing from filesystem timestamps.
- [x] Instantiate one `BatchedInferencePipeline(model=model)` for the run and call it with VAD-derived `clip_timestamps`, `language="ru"`, `word_timestamps=True`, `without_timestamps=False`, and `vad_filter=False`.
- [x] Restore segment and word offsets to the original source timeline; validate segment bounds against source duration and each segment's VAD clip.
- [x] Store `language`, `language_mode`, `batch_size`, and inference settings in each JSON result.
- [x] Do not use forced-language probability as an auto-language confidence gate; retain all other VAD, timestamp, capture-time, and weak-segment review gates.
- [x] Keep `--force` archival behavior and SHA validation unchanged.
- [x] Extend fake inference tests to assert exact arguments and timestamp restoration.

Expected: targeted tests pass; `python -m py_compile processing/run_asr.py` passes; all existing processing unit tests pass.

## Task 3: Same-sample throughput and timeline benchmark

**Files:**
- Create: `C:\StargradVoiceData\benchmark_ru_batch_timestamps_20261202.py`
- Create: `C:\StargradVoiceData\reports\ru_batch_timestamps_benchmark_2026-12-02.json`
- Create: `docs/reports/2026-12-02-russian-batch-timestamp-benchmark.md`

- [x] Select the 10 newest capture-time files dated 2026-12-02; verify each source SHA against the Drive manifest.
- [x] Run the identical files using batch size 8 and 16, both forced Russian and timestamps ON. Do not write transcript outputs.
- [x] Record model load, aggregate pipeline wall time, per-file ASR time, CUDA device, per-file language, segment/word counts, invalid word intervals, bad source bounds, and transcript samples for quality comparison.
- [x] Select the faster batch size only if mapped source/word intervals are valid. Any raw zero-duration/missing word timestamp must be quarantined in `unmapped_words` and force `REVIEW_REQUIRED`; do not accept it as a mapped interval.

Expected: two complete same-sample result sets and a documented batch-size decision; no production transcript JSON/TXT is modified. Raw zero-duration words may occur in the model output; they must be quarantined in `unmapped_words` and force `REVIEW_REQUIRED`, while all persisted mapped intervals remain valid.

## Task 4: Reprocess today's newest recordings safely

**Files:**
- Create: `C:\StargradVoiceData\run_today_ru_batched_20261202.py` (snapshot inventory + capture-date filter + force)
- Outputs: `C:\StargradVoiceData\transcripts\raw\` and `transcripts\versions\`

- [x] Pause both recurring ASR and DriveSync tasks to freeze the inventory snapshot during the controlled reprocessing job; re-enable both after the audit.
- [x] Run all available capture-date 2026-12-02 files newest first with forced Russian, validated batch size, timestamps ON, and `--force`.
- [x] Verify every prior JSON/TXT output was archived before replacement and every source SHA still matches its manifest.
- [x] Keep VAD_NO_SPEECH classifications as evidence; do not fabricate transcripts for silence/noise.
- [x] Refresh transcript report and review queue, then run the full integrity audit.
- [x] Restore the recurring ASR task with Russian + validated batch size and verify LastTaskResult 0.

Expected: only 2026-12-02 transcripts are regenerated; every prior hypothesis present in the frozen 133-file snapshot has a versioned copy; later new files are processed incrementally; full archive integrity has zero new failures.

## Task 5: Record decision and verify integration state

**Files:**
- Modify: `docs/PROJECT_PLAN.md`
- Modify: `docs/reports/2026-12-02-asr-gpu-benchmark.md` (append superseding decision note; preserve original benchmark results)
- Create: `docs/reports/2026-12-02-russian-batch-timestamp-benchmark.md`

- [x] Record why Russian-first supersedes the earlier auto-language decision and explicitly retain the earlier benchmark as historical evidence.
- [x] Record the selected batch size, exact commands, test counts, benchmark output path, and audit results.
- [x] Run the full processing unit suite and `git diff --check`.
- [x] Inspect final diff and branch status; do not merge or push without checking the PR/branch integration context.

Expected: docs and code agree; all verification commands are recorded; no claim of completion without fresh outputs.
