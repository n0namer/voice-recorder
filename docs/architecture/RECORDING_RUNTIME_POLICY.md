# Stargrad Voice runtime recording and retention policy

Status: implementation contract for the first always-on deployment.

## Recording

- Opening the app starts microphone recording automatically when `RECORD_AUDIO` permission is granted.
- The default for `auto_start_on_open` is `true`; an explicit user stop remains available.
- Recording is a continuous timeline. Silence is retained; voice detection must never gate capture in this phase.
- The Android microphone foreground service and its persistent notification are the source of truth for live recording state.
- A process restart should recover through the existing sticky foreground service behavior where Android permits it. A reboot still requires the OS-compliant user tap-to-resume flow.
- `RecordingScheduleReceiver` must never create a new microphone foreground service from an AlarmManager/background broadcast. It may send START/RESUME only to an already-running, user-authorized foreground microphone service.
- If the scheduled alarm fires and that foreground service is absent, post a persistent notification with a user-action PendingIntent to `QuickRecordActivity`; do not start capture in background and do not create a silent segment.
- Monitor `Recorder.isClientSilenced` / `AudioRecordingConfiguration.isClientSilenced`. If Android reports the app's active microphone client silenced, stop capture promptly, preserve/finalize any valid partial segment, set recording state false, and show a notification requiring a user action to restart the service from a visible activity.
- `RECORD_AUDIO` permission being granted is not proof of usable input. AppOps `foreground` mode and AudioService client-silenced state must be considered; MDM/global privacy switches are separate checks.

## Segments and upload

- Rotate audio into five-minute segments.
- Write the active segment as `.m4a.part`; only after the recorder finalizes it may it be renamed to `.m4a` and enqueued.
- Upload closed segments automatically to Google Drive. Retries reuse the same Drive file ID.
- Local upload confirmation is persisted only after Drive confirms the write.
- Keep local originals until cleanup policy permits deletion.

## Deletion authority and retention

- Employee-facing Android UI must not provide a delete action for recordings. Hiding a button alone is insufficient: employee actions must be denied by the storage/API contract.
- Deletion of a cloud original is an administrator-only operation through a separately authenticated and audited admin process. Do not implement an admin secret or shared PIN in the APK.
- Cloud originals are immutable by default. If a secure admin deletion path and approved retention policy are not available, do not delete cloud originals.
- Local cache cleanup is distinct from deleting the cloud original. It may remove only a verified Drive-confirmed local copy, and only under a retention policy explicitly approved by the data owner/admin.
- Never delete active .part files, pending/unconfirmed uploads, failed uploads, quarantined files, or the only known copy of a recording.
- Automatic cleanup is not an employee capability; it must follow the approved admin retention configuration, be auditable, and report what it removed.
- `RecordingStore.cleanup()` is observation-only until the data owner approves a retention/deletion policy. It must not delete local or cloud audio. The `RetentionPolicy` selector is not wired into production cleanup.
- The current 1.5 GiB local recording cap and device free-space reserve are safety guards, not an approved retention period or deletion policy. They may pause capture and surface warnings; they must never trigger deletion.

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
5. No employee-facing action can delete a recording; admin deletion is separately authenticated, reasoned and audited.
6. Cloud originals are not deleted by local cache cleanup. Local cleanup runs only under an approved admin retention policy and only for byte-verified Drive-confirmed copies.
7. Active, pending, failed, quarantined and only-copy audio is never removed; low storage raises a warning.
8. A real device test verifies file duration, size, local playback, Drive readback checksum and playback, and service state.
9. A scheduled alarm never starts a new microphone FGS from background; it resumes only an already-running user-authorized FGS or posts a tap-to-start notification. `isClientSilenced=true` stops capture and raises a visible warning instead of producing more silent segments.


## Fixed operating schedule (2026-11-30)

- Capture runs daily from 12:00 local device time through 02:59:59; stop at 03:00.
- No in-app stop control, recording enable/disable switch, or notification stop action.
- Every finalized 5-minute segment is queued for upload over any connected network. Upload cannot be disabled in the UI.
- Schedule is re-armed after boot and app resume. Exact alarms are used when Android grants exact-alarm access; otherwise Android may defer fallback alarms.
- Android can still stop the app, revoke microphone permission, or enforce OS restrictions; these cannot be overridden.

- Temporary pause is available from the app and automatically expires after 3 minutes; no permanent recording-off setting exists.
- Canonical filename for new recordings: `rec_mid<device6>_dt<yyyyMMdd>_tm<HHmmss+HHMM or HHmmss-HHMM>_ms<SSS>_utc<Unix epoch seconds>_seq<sequence8>.m4a`. Example: `rec_midA1B2C3_dt20261201_tm002302+0300_ms763_utc1796073782_seq00000053.m4a`. New files use the last six characters of the app-scoped Android ID; legacy four-character IDs and previously deployed combined-date/time names remain parseable. The numeric UTC offset is embedded in the time field; the colon is omitted because Windows filenames do not permit it. Every field is self-labelled, so parsing is independent of field order. The full Android ID and handset model remain in Drive metadata.
- Segment sequence is monotonic per handset and persisted in app preferences. Drive appProperties retain source device, sequence, local date/time, milliseconds, timezone offset, timezone ID, UTC epoch seconds and segment order key. Cross-device timeline uses UTC epoch seconds plus milliseconds; per-device ordering/gap detection uses numeric seq, not Drive listing/upload order. Legacy compact filenames remain parseable.
- Recording start time is captured at segment creation. Drive upload/creation time and server ingestion time are separate metadata and must never be substituted for audio start time.
- The microphone foreground service remains alive in standby outside 12:00?03:00 with the recorder released; this lets the same service resume at noon without a forbidden background microphone-service start. After a device reboot, Android requires one user tap from the resume notification to restart that service.


## Project roadmap and analytics source of truth

The only current project roadmap, data-source strategy, transcription/diarization pipeline, speaker identification, iiko integration, visualization design, priorities and MVP DoD are maintained in [`docs/PROJECT_PLAN.md`](../PROJECT_PLAN.md). This file is limited to the Android recording runtime contract; do not maintain a separate analytics plan here.
