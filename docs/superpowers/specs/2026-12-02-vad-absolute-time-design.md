# Stargrad Voice: absolute timestamps for VAD intervals

Date: 2026-12-02
Status: implementation approved by the user's direct request to finish the timestamp feature.

## Intent
Every detected speech, uncertain, noise, and digital-silence interval must be queryable on the same absolute timeline as transcript segments and words. Preserve source-relative millisecond offsets as canonical evidence.

## Approaches
1. Store only relative offsets and calculate timestamps at query time — smallest output, but every consumer must repeat timezone and arithmetic logic.
2. Persist UTC and local interval boundaries alongside source offsets — recommended; makes JSON self-contained and keeps all event types aligned.
3. Replace offsets with wall-clock timestamps — rejected because it loses exact source-file positioning and cannot represent legacy recordings without trustworthy capture time.

## Decision
Add `start_time_utc`, `end_time_utc`, `start_local`, and `end_local` to each VAD interval when the required capture metadata exists. UTC is derived from `recording_started_at_utc + offset_ms`; local ISO values use the explicit filename timezone offset. Never invent UTC or local timezone for legacy/unverified files. Preserve `start_ms`/`end_ms`, probability, RMS, and existing categories unchanged.

## Scope / constraints
- Modify only the existing WDA worktree and processing pipeline.
- No diarization, speaker identification, WhisperX/PyTorch, Android capture changes, or ASR model changes.
- Enrich the canonical `vad_intervals` before deriving category-specific interval arrays, so every category carries the same fields.
- Keep transcript segment/word timestamps unchanged.
- Verify UTC/local values, unknown-time behavior, VAD_NO_SPEECH output, normal ASR output, and regression suite.
