# Stargrad Voice: Russian-first batched ASR design

Date: 2026-12-02
Status: accepted implementation direction, supersedes the language-policy conclusion in the 20:05 benchmark for the current restaurant workload.

## Intent

Prioritize transcription of the newest Stargrad Voice recordings, especially recordings captured today, using Russian as the known operating language and GPU batching for throughput. Preserve the source-timeline and evidence-integrity contracts.

## Decision

- Force Whisper language to `ru`; do not auto-detect on the production Stargrad restaurant pipeline.
- Order pending inputs by capture/creation timestamp encoded in the canonical recording filename (the `dt...` / `tm...` or legacy timestamp fields), newest first. Do not use filesystem download/creation time or Drive modified/downloaded time as a proxy for capture time.
- Use faster-whisper `BatchedInferencePipeline` with timestamps enabled and a configurable batch size. Benchmark batch sizes 8 and 16 on the same newest representative sample; choose the fastest size that satisfies all source/segment/word timestamp invariants.
- Keep faster-whisper large-v3-turbo, CUDA `int8_float16`, independent Silero VAD v6 ONNX on CPU, and one model instance per run.
- Default `BatchedInferencePipeline` batch size is 16: on the same 10 newest current-day files it was faster than batch 8 (4.345 s vs 4.977 s ASR sum) with identical transcript tokens. This is a measured choice for the current workload, not a universal optimum.
- Keep word timestamps and source-relative/UTC mapping. Do not use `without_timestamps=True`.
- Existing transcript JSON/TXT files are not silently replaced. Forced reprocessing must archive the previous hypothesis using the existing versioning behavior. The historical archive is not bulk-reprocessed as part of this change.
- New incremental scheduled runs use Russian + the validated batch size and retain SHA/status idempotency.

## Why this differs from the earlier benchmark conclusion

The 40-file 20:05 benchmark used sequences 299–338 and reported six non-Russian automatic language labels. That was a useful warning against forcing Russian for a general-purpose archive, but it does not represent the user's clarified operating policy: the restaurant recordings are overwhelmingly Russian, and the newest 2026-12-02 recordings are the user's own. The user explicitly chose Russian-first processing. The earlier speed comparison also tested forced Russian with timestamps disabled; that mode is rejected because it violates the timing contract. This change will test forced Russian with timestamps enabled.

## Approaches considered

1. Keep auto language and the current per-window model API: safest for mixed-language archives, but contrary to the user's explicit Russian-only workload and leaves throughput improvements unused.
2. Use `BatchedInferencePipeline` on VAD-selected clips with forced Russian and timestamps: recommended. It reuses the already benchmarked faster-whisper stack, keeps VAD and source timeline, and makes batch size measurable.
3. Replace ASR with WhisperX/PyTorch: rejected for this phase because it adds a second dependency stack and does not address the immediate language/throughput requirements.

## Scope

In scope: deterministic capture-time ordering, forced Russian metadata/decoding, timestamp-preserving batch inference, safe forced reprocessing of today's files, benchmark, tests, audit, and scheduled incremental defaults.

Out of scope: WhisperX installation, diarization, speaker identification, human transcript acceptance, changes to Android capture, and bulk rewriting of older archive transcripts.

## Acceptance

- The newest capture date is selected from recording metadata/filename, not download time.
- The newest-first order is deterministic and tested across supported filename formats.
- Every ASR call explicitly passes `language="ru"`.
- Batch size is explicit and recorded in output metadata/logs.
- Every mapped segment/word interval has positive duration and remains inside the original source and its VAD window. If the model emits a word with a missing or non-positive raw timestamp, the runner must exclude it from mapped `segments[].words`, preserve token/raw timing in `unmapped_words`, and force `REVIEW_REQUIRED`; raw model timestamp defects are reported separately from mapped timeline validity.
- The selected batch size is benchmarked on the same files against the alternative size; speed alone cannot override timing invariants.
- Previous JSON/TXT hypotheses are archived before forced reprocessing.
- The daily incremental runner uses Russian and the validated batch size; unchanged SHA-matched outputs remain skipped.
- Full archive integrity audit reports no new missing outputs, SHA mismatches, invalid JSON, or segment-bound errors.
