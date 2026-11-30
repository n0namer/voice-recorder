# Stargrad Voice runtime recording and retention policy

Status: implementation contract for the first always-on deployment.

## Recording

- Opening the app starts microphone recording automatically when `RECORD_AUDIO` permission is granted.
- The default for `auto_start_on_open` is `true`; an explicit user stop remains available.
- Recording is a continuous timeline. Silence is retained; voice detection must never gate capture in this phase.
- The Android microphone foreground service and its persistent notification are the source of truth for live recording state.
- A process restart should recover through the existing sticky foreground service behavior where Android permits it. A reboot still requires the OS-compliant user tap-to-resume flow.

## Segments and upload

- Rotate audio into five-minute segments.
- Write the active segment as `.m4a.part`; only after the recorder finalizes it may it be renamed to `.m4a` and enqueued.
- Upload closed segments automatically to Google Drive. Retries reuse the same Drive file ID.
- Local upload confirmation is persisted only after Drive confirms the write.
- Keep local originals until cleanup policy permits deletion.

## Local retention

- Maximum local audio footprint: 500 MiB (524,288,000 bytes).
- Maximum local age: 24 hours.
- Cleanup runs on app resume, after each segment rotation, and after successful upload.
- Delete only files whose Drive upload is confirmed; remove oldest eligible files first to enforce both age and size limits.
- Never delete the active `.part` file or any file whose upload is pending/unconfirmed.
- If pending/unconfirmed files alone exceed 500 MiB, preserve them and raise a persistent recording notification warning. The cap is therefore a cleanup target, not permission to destroy the only copy of audio.
- Cloud retention is not automatically limited by this local policy.

## Voice activity detection (next phase)

- VAD is analysis metadata only; it does not start/stop microphone capture or delete silence.
- Preferred first candidate: Silero VAD on-device, 16 kHz mono PCM, with pre-roll and post-roll around detected speech.
- The existing `MediaRecorder` abstraction must be replaced or augmented with a single PCM capture pipeline (`AudioRecord`) and AAC/MP4 muxing so the same samples feed both the encoder and VAD. Do not open two competing microphone capture clients.
- Preserve the original continuous audio. VAD emits timestamps/probabilities; later ASR and diarization are separate stages.
- Validate against restaurant noise, quiet speech, music, short utterances, multiple speakers, and long silence before any speech-only storage optimization.

## Acceptance checks

1. App open with microphone permission => foreground recording starts automatically.
2. A 15-minute run produces three finalized segments, approximately five minutes each.
3. Active `.part` files are never uploaded.
4. A network outage leaves closed segments queued and intact; reconnection uploads them without duplicate Drive objects.
5. Cleanup deletes uploaded files older than 24 hours and oldest uploaded files when local audio exceeds 500 MiB.
6. Cleanup never deletes pending/unconfirmed audio; when pending data exceeds the cap, the foreground notification warns.
7. A real device test verifies file duration, size, playback, Drive size/checksum, and service state.


## Fixed operating schedule (2026-11-30)

- Capture runs daily from 12:00 local device time through 02:59:59; stop at 03:00.
- No in-app stop control, recording enable/disable switch, or notification stop action.
- Every finalized 5-minute segment is queued for upload over any connected network. Upload cannot be disabled in the UI.
- Schedule is re-armed after boot and app resume. Exact alarms are used when Android grants exact-alarm access; otherwise Android may defer fallback alarms.
- Android can still stop the app, revoke microphone permission, or enforce OS restrictions; these cannot be overridden.

- Temporary pause is available from the app and automatically expires after 3 minutes; no permanent recording-off setting exists.
- Canonical filename: rec_mid<device4>_dt<yyyyMMdd>_tm<HHmmss+HHMM or HHmmss-HHMM>_ms<SSS>_utc<Unix epoch seconds>_seq<sequence8>.m4a. Example: rec_mid4153_dt20261201_tm002302+0300_ms763_utc1796073782_seq00000053.m4a. The numeric UTC offset is embedded in the time field; the colon is omitted because Windows filenames do not permit it. Every field is self-labelled, so parsing is independent of field order. <device4> is the last four characters of the app-scoped Android ID (not the SIM phone number); the full Android ID and handset model remain in Drive metadata.
- Segment sequence is monotonic per handset and persisted in app preferences. Drive appProperties retain source device, sequence, local date/time, milliseconds, timezone offset, timezone ID, UTC epoch seconds and segment order key. Cross-device timeline uses UTC epoch seconds plus milliseconds; per-device ordering/gap detection uses numeric seq, not Drive listing/upload order. Legacy compact filenames remain parseable.
- Recording start time is captured at segment creation. Drive upload/creation time and server ingestion time are separate metadata and must never be substituted for audio start time.
- The microphone foreground service remains alive in standby outside 12:00?03:00 with the recorder released; this lets the same service resume at noon without a forbidden background microphone-service start. After a device reboot, Android requires one user tap from the resume notification to restart that service.


## Retrospective analytics direction

See [RETROSPECTIVE_AUDIO_ANALYSIS_PLAN.md](RETROSPECTIVE_AUDIO_ANALYSIS_PLAN.md) for the agreed data-first approach: collect continuous raw audio from all assigned phones, reconstruct a common timeline, transcribe and reconcile speakers later, then correlate with iiko events and derive service metrics. Final dialogue/table attribution and review UI are not prerequisites for starting collection.
