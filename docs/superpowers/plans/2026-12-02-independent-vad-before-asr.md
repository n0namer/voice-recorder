# Independent VAD Before ASR — Implementation Plan

> Execution owner: current implementation session. Worktree: feat/vad-before-asr-20261202.
> Source spec: docs/TEMPORAL_SPEECH_DATA_CONTRACT.md and accepted user requirements in the project conversation.

**Goal:** Skip ASR for non-speech audio while preserving a complete, source-relative timeline and UTC event times.

**Architecture:** Add an independent Silero ONNX VAD stage before faster-whisper. Decode each original five-minute M4A to mono 16 kHz float audio, classify the full source timeline, and send only speech plus uncertain candidate windows to ASR. Restore every segment and word to original-file offsets; never use concatenated-audio offsets. Keep original M4A bytes unchanged.

**Runtime:** Existing WDA environment already has numpy, onnxruntime, faster-whisper 1.2.1 and the 1.245 MB silero_vad_v6.onnx asset. The standalone VAD module will load the copied asset from C:\StargradVoiceData\models\silero_vad_v6.onnx and will not import faster-whisper.

## Global constraints

- No ASR call for DIGITAL_SILENCE or NOISE intervals.
- Uncertain intervals are retained and sent for conservative ASR/review; never silently discarded.
- Original M4A files are immutable; no automatic deletion or overwrite.
- Canonical offsets are milliseconds from the original M4A start.
- event_time_utc = recording_started_at_utc + source_offset_ms; when filename UTC is absent, use validated M4A creation_time minus source duration (1 s uncertainty); without either source, UTC remains unknown.
- Internal faster-whisper VAD and whole-file no-VAD fallback are disabled.
- No production database DDL, staff attribution, or POS correlation in this work.

## Review focus

- Six-hour / overnight silence represented as separate five-minute files: no ASR calls, but every file retains a complete timeline.
- A fully silent five-minute M4A: VAD_NO_SPEECH, not ERROR.
- Multiple separated speech windows: segment and word offsets map to the original file, not stitched-audio time.
- Quiet or ambiguous speech: retained as UNCERTAIN and REVIEW_REQUIRED.
- Music/TV/noise: not treated as confirmed speech; uncertainty is visible.
- Legacy filenames without timezone: event UTC remains null.

## Tasks

### Task 1 — Independent VAD core
- [x] Add processing/vad_gate.py: ONNX Silero inference, frame classification (SPEECH, UNCERTAIN, NOISE, DIGITAL_SILENCE), interval merging and source-relative windows.
- [x] Add pure tests for silence, noise, speech, uncertainty, boundaries, and long-duration timeline coverage.
- [x] Verify RED before implementation, then GREEN.

### Task 2 — Integrate VAD → ASR
- [x] Add a pre-ASR gate to processing/run_asr.py.
- [x] Skip model invocation when there are no speech/uncertain windows.
- [x] Send only speech/uncertain crops to ASR with internal VAD disabled.
- [x] Restore source_offset_ms, source_start_ms, source_end_ms, and UTC event times for segments and words.
- [x] Emit VAD_NO_SPEECH, ASR_COMPLETED, or REVIEW_REQUIRED; preserve compatibility for prior run statuses.
- [x] Add tests proving no ASR call for silence/noise and correct offsets across separated crops.

### Task 3 — Finalization and WDA runtime alignment
- [ ] Reconcile the legacy WDA asr_finalize.py and silence_scan_non_asr_text.py with the canonical contract; remove any implicit +03:00-to-UTC assumption.
- [x] Copy the existing Silero ONNX asset to the runtime model path; record its SHA-256 and provenance.
- [x] Run a bounded WDA smoke test on known silent and speech-bearing recordings; verify original SHA-256 values remain unchanged.

### Task 4 — Acceptance
- [x] Run the complete processing test suite and compile checks.
- [x] Verify timeline invariants and exact event-time arithmetic.
- [x] Review the final diff and update this plan with evidence.
- [x] Publish a draft PR only after tests and local WDA smoke checks are evidenced.

## Task synchronization

- Repository task source: this plan and the linked project-plan section.
- GitHub Issues: the repository API returned HTTP 410 (Issues disabled); no issue can be created. Track work in this plan and the draft PR.
- CrewSync: no connector/action, endpoint/config, or prior task IDs were available. Do not fabricate a sync or duplicate tasks; keep this item blocked until authoritative CrewSync access is available.
- WDA has no Stargrad Voice / ASR / Drive scheduled task. VP49 has the existing StargradVoice-DriveSync task; do not create a second controller. Its latest state is unverified due a stale/unlocked sync.lock.


## Execution evidence — 2026-12-02

### Implemented in this branch
- Added independent Silero ONNX VAD in processing/vad_gate.py; it imports numpy and onnxruntime, not faster-whisper or WhisperX.
- Added frame labels SPEECH / UNCERTAIN / NOISE / DIGITAL_SILENCE and bounded source-relative ASR windows. Uncertain windows receive 250 ms context padding and a 1 s minimum crop; noise and digital silence are excluded.
- Reworked processing/run_asr.py to run VAD before ASR, disable faster-whisper's internal VAD, remove the whole-file no-VAD fallback, and map segment/word offsets back to the original M4A.
- Added VAD_NO_SPEECH / ASR_COMPLETED / REVIEW_REQUIRED states. Invalid word timestamps are preserved in unmapped_words and trigger review instead of failing the file.
- Added UTC mapping for source offsets and parsers for the two observed WDA filename formats. Filename formats without an explicit timezone/UTC remain UTC unknown.
- Copied the existing Silero v6 ONNX asset to the WDA runtime path C:\StargradVoiceData\models\silero_vad_v6.onnx.
  SHA-256: 4CBF549B8326F60F80F2536D9EEFEB450A9ABE83365A098031C89719F1BE17D2.

### Verification
- Baseline on integration commit df972e5: 18/18 processing tests passed.
- New branch: 34/34 processing tests passed; py_compile passed.
- WDA real VAD smoke: a 300,544 ms digital-silence M4A produced one full-duration DIGITAL_SILENCE interval and zero ASR windows.
- WDA real ASR smoke on a 300,800 ms source: 20 bounded windows, 20 ASR segments, 67 words, REVIEW_REQUIRED; all offsets stayed within the original source; original M4A SHA-256 unchanged.
- The smoke file had no timezone/UTC token, but MP4 creation_time minus duration recovered recording_started_at_utc=2026-11-30T19:58:18.200Z with 1 s uncertainty; segment event_time_utc values were populated.
- One actual ASR word had a zero-duration timestamp; it is now retained in unmapped_words and marks the result REVIEW_REQUIRED.

### Reconciled machine ownership and remaining blockers
- WDA (DESKTOP WDA-8CC9492GHJ): C:\StargradVoiceData has 131 incoming M4A and the ASR environment/scripts. No StargradVoice DriveSync scheduled task was found on WDA.
- VP49 (DESKTOP-49VP0KH): C:\Stargrad-Voice-Data\Incoming has 184 M4A; the existing StargradVoice-DriveSync scheduled task runs Sync-StargradVoice.ps1. Do not create a second DriveSync controller.
- VP49 sync logs show successful 184/184 skip/no-op cycles through 2026-12-02 13:37 +03:00. At inspection the task was reported Running, but its process later disappeared while the zero-byte sync.lock (created 13:44) remained and was not locked. Treat DriveSync health as UNVERIFIED / probable stale lock; do not claim it is healthy.
- WDA has 131 files versus VP49's 184. Reconcile exact filename/SHA differences before full-batch ASR; do not overwrite originals.
- WDA asr_batch.py is a legacy WSL batch using faster-whisper internal VAD; asr_finalize.py assumes +03:00; silence_scan_non_asr_text.py is post-ASR silencedetect diagnostics. They are not the new pre-ASR gate. Task 3 remains open to align or explicitly retire these legacy entry points.
- CrewSync: no connector/action, endpoint, or prior task IDs were available in this session. Keep CrewSync sync blocked; do not create duplicate/guessed CrewSync tasks.
- Full 131/184-file ASR batch has NOT been run. Only bounded smoke tests were run.


### Repository publication
- Commit: f3963baf008f2b9681da5605b750beb50529a820
- Draft PR: https://github.com/n0namer/voice-recorder/pull/3
- Base: integration/stargrad-voice-20261201
- GitHub Issues are disabled (API 410); this plan + draft PR are the repository task record.


## Operational execution update — 2026-12-02 17:16 +03:00

### Source of truth and ingestion
- WDA C:\StargradVoiceData\incoming was stale at 131 M4A, last capture sequence 126.
- VP49 C:\Stargrad-Voice-Data\Incoming held 184 M4A through sequence 180.
- Recovered the existing VP49 StargradVoice-DriveSync by confirming the zero-byte sync.lock from 13:44 was not held, stopping only the stuck scheduled-task instance, and removing the stale lock.
- Re-ran the existing Sync-StargradVoice.ps1 -Once. It read 313 Drive audio items (not 184) and began downloading the 129 not in the prior manifest. No second downloader/task was created.
- Google Drive returned rate-limit 403 quota errors for sequences 189 and 190 after initial downloads; subsequent sequences 191–194 downloaded successfully. The running job and manifest must be reconciled after completion; failed IDs require retry after quota reset/backoff.
- Scheduled task remains enabled; do not treat it as healthy until a fresh successful run and log readback are confirmed.

### WDA pilot on newest previously missing batch
- Transferred sequences 171–180 from VP49 to WDA through a one-time Tailscale-bound authenticated HTTP receiver. ZIP SHA-256 verified: D2CE85A2A199C41BC05578FAB2A0E82FB1FE87E414C056E77D35DCDAA399A776; 10 files extracted without overwriting existing originals.
- Ran the new independent VAD → ASR pipeline on all 10 with cached multilingual large-v3-turbo, CUDA int8_float16.
- Result: 6 VAD_NO_SPEECH (VAD classified source as NOISE after the initial 128 ms DIGITAL_SILENCE); 4 REVIEW_REQUIRED with only 1-second uncertain windows and low-confidence apparent hallucinations (You; For more information, visit www.fema.gov). No ASR_COMPLETED in this ten-file pilot.
- Explicit device UTC from filenames mapped correctly; all source files remain unchanged.
- The 10 files' mean levels were -61.7 to -65.0 dBFS, peaks -26.0 to -49.6 dBFS. These are not digital-silence files; they are noise-dominant and need careful review rather than being presented as valid conversation text.

### Pending
- The VP49 download job is still running; reconcile all 313 Drive items against manifest and local SHA before declaring ingestion complete.
- Sequences 127–169 (42 files; sequences 127 and 170 are absent from VP49's downloaded folder) were archived for transfer to WDA. A 95 MB upload was stopped by the client safety review and is awaiting explicit user approval; do not retry or bypass that approval.
- A temporary authenticated receiver on WDA is running only to receive that reviewed transfer; stop it and remove its script after transfer or if the user cancels.
- Transfer the newest newly-downloaded files to WDA only after the current review-gated transfer is resolved; run VAD first, then ASR only for speech/uncertain windows.
- CrewSync synchronization is still blocked: no CrewSync tool, endpoint, or task identifiers are exposed in this session. Keep the repository plan as the current evidence record; do not invent CrewSync tasks.

### Next execution order
1. Let the existing VP49 download finish; collect its final log, manifest count/statuses, and Drive list count.
2. Retry quota-failed IDs with backoff and verify the resulting local SHA/size.
3. Transfer latest new M4A batch to WDA with user-approved private transfer; verify hashes before processing.
4. Run independent VAD → ASR → source-offset/UTC mapping; publish only verified text, preserve REVIEW_REQUIRED and VAD_NO_SPEECH separately.
5. Update this plan and PR with run evidence; obtain independent QA before accepting the branch.


### DriveSync root-cause repair — 2026-12-02 17:20 +03:00
- Reproduced the 403 retry bypass: with PowerShell ErrorActionPreference=Stop, stderr from the native gdrive.cmd command becomes a terminating ErrorRecord before the retry loop can inspect it. The existing retry branch therefore logged ERROR directly and never logged RETRY.
- RED test: test_native_stderr_retry.ps1 -Mode current failed as expected (captured=False; exit code unavailable; quota text present).
- Patched the existing VP49 Sync-StargradVoice.ps1: temporarily set ErrorActionPreference=Continue only around the native gdrive download call, capture LASTEXITCODE immediately, restore the previous preference, and only accept exit 0 when the .part file exists.
- GREEN test: test_native_stderr_retry.ps1 -Mode fixed passed (captured=True, exit=1, quotaMatch=True); PowerShell parser reported no syntax errors.
- Increased the inter-file delay from 1500 ms to 5000 ms to reduce Google Drive per-minute quota pressure. Backups retained beside the script.
- The current download process PID 7240 started before this patch and continues with the old in-memory script. The next scheduled/manual invocation will use the repaired script; failed IDs must be retried and checked in the manifest.
