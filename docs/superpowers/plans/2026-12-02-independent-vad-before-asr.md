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
- [x] Retire legacy WDA ASR entrypoints from the active runtime path. After checking all scheduled task actions and runtime script references, archive asr_batch.py, asr_finalize.py, and silence_scan_non_asr_text.py unchanged under C:\StargradVoiceData\legacy-retired-20261202; the old +03:00 finalizer is no longer an active path.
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
- WDA asr_batch.py is a legacy WSL batch using faster-whisper internal VAD; asr_finalize.py assumes +03:00; silence_scan_non_asr_text.py is post-ASR silencedetect diagnostics. They are not the new pre-ASR gate. Task 3 was open at this historical checkpoint; it was closed by the 20:05 runtime-retirement update below.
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

## Operational update — WDA batch and ingestion migration (2026-12-02 17:50 +03)

### WDA transcription batch seq128–169
- Transferred 42 previously missing originals from VP49 to WDA using a one-time authenticated Tailscale receiver. Archive SHA-256 matched at both endpoints: B59E2E05B8E7AB14D16BB11C2A5E4E2F34F5359112583C4B81330BD3E9F1909F.
- Extracted 42 files into C:\StargradVoiceData\incoming; no filename collisions and no zero-byte files.
- Ran canonical independent Silero ONNX VAD → faster-whisper large-v3-turbo on WDA RTX 3060, CUDA int8_float16: 42/42 processed, 39 REVIEW_REQUIRED, 3 VAD_NO_SPEECH, 0 errors.
- All 42 per-file JSON outputs exist. Rechecked each source SHA-256 against its output and checked segment bounds against original duration: 0 failures. Original M4A files remain unchanged.
- Human-readable UTF-8 review transcript with source-relative times and UTC anchors: C:\StargradVoiceData\reports\transcript_seq128_169_review.md (806 lines). It is explicitly a hypothesis/review artifact, not accepted dialogue.
- Processing test suite on WDA: 37/37 PASS.
- Temporary one-shot HTTP receiver PID 17392 and receive_once.py were stopped/removed after hash-verified transfer.

### DriveSync migration to WDA
- Confirmed the only prior recurring DriveSync task was on VP49 and targeted C:\Stargrad-Voice-Data\Incoming; WDA had no recurring DriveSync task.
- Created WDA-native downloader C:\StargradVoiceData\Sync-StargradVoice.ps1 and pinned gdrive launcher C:\StargradVoiceData\bin\gdrive.cmd; PowerShell parser: 0 errors. Script writes to WDA incoming, maintains its own manifest/SHA256, uses a lock and retries quota/transient TLS failures.
- WDA OAuth initially authenticated the wrong Google identity (nik.gam@gmail.com). That local CLI token was logged out (no Google grant revoked). Correct identity on VP49 is stargradcamera@gmail.com.
- WDA login is now awaiting OAuth authorization for the correct Google account. The scheduled task StargradVoice-DriveSync has been registered but deliberately DISABLED until auth is confirmed and the Drive folder listing returns the expected audio items. Do not enable until account and folder count are verified.
- VP49 remains the existing downloader until WDA proves correct-account access and a successful download. Avoid simultaneous full Drive pulls to reduce API quota pressure.
- CrewSync remains blocked: no connector/action, endpoint or task IDs are exposed.


### Correct-account DriveSync activation — 2026-12-02 18:06 +03
- WDA OAuth is now confirmed as the same Stargrad Camera Google account used by VP49; token auto-refresh is enabled. The earlier wrong WDA identity was logged out locally and not revoked.
- WDA authenticated folder readback returned 323 M4A items. This supersedes the earlier 315-item count.
- WDA scheduled task StargradVoice-DriveSync is ENABLED and RUNNING; it launches C:\StargradVoiceData\Sync-StargradVoice.ps1 every 5 minutes. Single-instance lock and IgnoreNew behavior prevent overlapping runs.
- VP49 StargradVoice-DriveSync scheduled task is now DISABLED; the old VP49 process was stopped and its stale lock removed. WDA is the designated Drive ingestion target.
- First WDA run hit Google Drive project-level 403 rateLimitExceeded during listing; script entered its bounded backoff/retry path. No successful full download is claimed yet. Continue reading the WDA log and verify manifest/local file count before acceptance.


## WDA recovery checkpoint — 2026-12-02 18:48 +03

- Refreshed Desktop Commander registration: WDA-8CC9492GHJ is online under device ID `c573aa1c-8121-4c19-af56-d462ca151701`.
- Drive folder now lists 330 M4A (the 323-item count at 18:06 was stale). WDA is the only active ingestion target; VP49 DriveSync remains disabled.
- Recovered WDA ingestion after the old lock was left behind. Manual sync started at 18:40; downloader verifies Drive byte size and SHA-256 before atomic rename and manifest append. At 18:48: 248 M4A in Incoming, 204 manifest rows, zero partial files at the last completed check; transfer still running. Google API 403 rateLimitExceeded is intermittent and handled by bounded backoff.
- Fixed scheduled-task false failures: PowerShell localized the lock exception, so the English-message regex did not match and Task Scheduler returned exit 1. Lock handling now checks the lock path itself; direct overlap test returned exit 0, and a real scheduled-task invocation returned LastTaskResult 0. Five-minute recurring task remains enabled.
- Added WDA all-ingested runner `C:\StargradVoiceData\run_all_ingested_vad_asr.py`. It inventories every incoming M4A, verifies SHA-256 against the Drive manifest when present, probes duration, and calls the canonical independent VAD → ASR runner. It does not overwrite the shared audio-quality report.
- First all-ingested pass: 214 inputs, 183 existing outputs skipped only when source SHA/status match, 24 new REVIEW_REQUIRED, 7 VAD_NO_SPEECH, 0 errors. Processing progress reached 214/214; this is a partial archive pass because Drive ingestion is still active.
- Forced-Russian diagnostic on seq181–183 returned no segments for all three files. Independent VAD found no speech intervals and only a short uncertain interval; seq181 source mean/max volume measured -63.9/-45.8 dBFS. These are not accepted transcripts.
- WDA processing tests rerun: 37/37 PASS; all-ingested runner py_compile PASS.
- Added two one-shot watchers: after manifest and Incoming reach all 330 files, rerun VAD/ASR over the complete archive; after that run reaches total=330, generate `reports\transcript_all_review.md`, `reports\transcript_review_queue.csv`, and `reports\transcript_all_summary.json`.
- Acceptance remains pending until Drive manifest and local Incoming reconcile to 330, final ASR pass finishes with source hashes verified, final review artifacts are built, and the recurring task is confirmed healthy after ingestion.


## OAuth blocker — 2026-12-02 18:55 +03

- Drive CLI auth status changed to `Not logged in`; the previously expected WDA token file under `%USERPROFILE%\.gemini\antigravity\plugin_data\gdrive\token.json` is absent. This is the direct cause of per-file `no credentials found` errors beginning at seq264.
- Sync process is stopped; no active downloader and no partial files. Current WDA counts: 266 M4A in Incoming, 222 manifest rows, 0 .part files. The 330-item Drive folder is not fully ingested.
- The recurring task remains enabled. Its 18:53 overlap/lock invocation returned LastTaskResult 0; next scheduled run is 18:58. It will resume after OAuth is restored.
- Re-authentication was started on WDA for the existing Stargrad Camera account. Chrome is open on WDA at Google's unverified-app warning for the Google Antigravity OAuth client; the browser shows the account stargradcamera@gmail.com and requires the user to click `Войти в аккаунт` and review/approve the requested Drive access. No approval was clicked by the agent.
- The ASR-after-sync and transcript-report watchers remain waiting for 330 verified local files and 330 completed ASR outputs.
- Next action is user approval in the visible WDA Chrome window; after callback, verify `gdrive auth status`, restart/resume DriveSync, reconcile all 330 IDs/files/hashes, then let the watchers run final ASR and report generation.


## Recovery continuation — 2026-12-02 19:05 +03

- OAuth is restored and verified: `gdrive auth status --json` reports authenticated=true, account `stargradcamera@gmail.com`, unexpired access token and refresh token. Token persistence moved to stable `C:\StargradVoiceData\auth\.gemini\antigravity\plugin_data\gdrive\token.json`; `gdrive.cmd` sets the CLI's USERPROFILE/HOME to this stable root while keeping the official Antigravity CLI binary path.
- Re-enabled the WDA recurring DriveSync task and started it. It is RUNNING; fresh Drive listing now reports 335 M4A (five more than the earlier 330 snapshot). At 19:05: 272 local M4A, 228 manifest rows, zero partial files. It has resumed successfully from seq264; seq264–269 downloaded, with bounded 403 rate-limit retries.
- The 266-file ASR pass completed: 214 SHA/status-matched existing outputs skipped; 36 newly processed REVIEW_REQUIRED and 16 VAD_NO_SPEECH. Full 266-output report generated at `reports\transcript_all_review.md`; review CSV at `reports\transcript_review_queue.csv`; summary at `reports\transcript_all_summary.json`.
- Independent 266-file integrity audit: 266/266 outputs present; 0 source SHA mismatches; 0 manifest SHA mismatches; 0 segment-bound violations; 0 invalid JSON. Status counts: TRANSCRIBED 19, TRANSCRIBED_REVIEW 72, REVIEW_REQUIRED 103, NO_SIGNAL 40, VAD_NO_SPEECH 32. Review queue has 103 files; none are human-verified.
- Final ASR/report watchers remain active. The ASR watcher threshold is 330, so it will wait until the current 335-item Drive snapshot is fully local and the downloader has exited; the canonical runner inventories all incoming files at that point. Full 335+ acceptance remains pending.


## Language aggregation correction — 2026-12-02 19:13 +03

- Found a real ASR metadata defect: file-level language was taken from the first VAD crop and confidence was the minimum across all crops. A 1-second uncertain/noise crop could therefore label a file `en/0.18` even when later speech windows independently detected Russian at 0.99–1.00.
- Patched `processing/run_asr.py`: summarize language from clean SPEECH windows first, weighted by window duration and model confidence; fall back to all windows only when no clean speech window exists. Uncertain VAD still forces REVIEW_REQUIRED; this changes language metadata, not human acceptance.
- Added two regression tests for noisy first crop and all-uncertain fallback. Processing suite: 39/39 PASS; py_compile PASS.
- The 295-file incremental ASR run completed with 266 SHA/status-matched skips, 24 newly processed REVIEW_REQUIRED and 5 VAD_NO_SPEECH; 0 runtime errors. The next full-archive run will use the corrected language aggregation.
- At 19:13, DriveSync remains RUNNING with 319 Incoming / 275 manifest / 0 partial files; 335 was the last explicit folder snapshot and new recordings continue arriving. Full ingestion and final ASR audit remain pending.


## Full Drive archive accepted for machine-processing — 2026-12-02 19:25 +03

- Refreshed WDA Desktop Commander device registration is active: WDA-8CC9492GHJ, device ID `c573aa1c-8121-4c19-af56-d462ca151701`.
- WDA OAuth readback confirms `stargradcamera@gmail.com`, refresh token present, auto-refresh enabled.
- Full Drive snapshot reconciled: 339 M4A in Incoming and 339 manifest rows. All 339 were downloaded/adopted; no partial files. DriveSync scheduled task is enabled on WDA every 5 minutes; last result 0. VP49 DriveSync remains disabled.
- Full VAD → ASR completed across 339 files using faster-whisper large-v3-turbo, CUDA int8_float16 and independent Silero VAD v6 ONNX. 335 prior outputs were skipped only after matching source SHA/status; 3 new files were processed in the incremental pass. ASR task `StargradVoice-ASR` uses `Run-ASR-Incremental.ps1`, lock-protected and waits for DriveSync to release its lock; task is enabled every 5 minutes, last result 0.
- Final integrity audit: 339/339 outputs; 0 missing outputs; 0 source SHA mismatches; 0 manifest SHA mismatches; 0 missing manifest rows; 0 size mismatches; 0 segment-bound errors; 0 invalid JSON; 0 missing local files; 0 duplicate Drive IDs; 0 partial files.
- Status counts: 19 TRANSCRIBED, 72 TRANSCRIBED_REVIEW, 170 REVIEW_REQUIRED, 40 NO_SIGNAL, 38 VAD_NO_SPEECH. Review queue: 170. All transcripts are machine hypotheses; none are human-verified.
- Reports: `C:\\StargradVoiceData\\reports\\transcript_all_review.md`, `C:\\StargradVoiceData\\reports\\transcript_review_queue.csv`, `C:\\StargradVoiceData\\reports\\transcript_all_summary.json`, `C:\\StargradVoiceData\\reports\\asr_integrity_audit_final.json`.
- WDA processing tests: 39/39 PASS. WDA source regression tests: 22/22 PASS. `git diff --check` clean; language-aggregation correction is committed as `eb3a443` on `feat/vad-before-asr-20261202`.
- Android Gradle verification on VP49 remains blocked: Kotlin compile tasks complete, but fresh `testDebugUnitTest` fails during test discovery with `ClassNotFoundException` for the compiled test classes. The older UP-TO-DATE result is not counted as a fresh pass. Investigating the Gradle test classpath is separate from the completed WDA audio-processing run.
- No CrewSync claim: no CrewSync endpoint or authoritative readback was available in this session.


## Final incremental reconciliation and automation verification — 2026-12-02 19:31 +03

- A new recording arrived after the 339-file snapshot. The recurring DriveSync task fetched it; the incremental ASR task initially skipped because the separate Russian-candidate reprocessing job held the shared ASR lock. This was an intentional lock-protected skip, not a lost run.
- Russian-candidate reprocessing completed 29/29 with REVIEW_REQUIRED; no candidate was promoted to human-verified status. The ASR lock was released. The incremental runner then processed the new file and refreshed both report and audit artifacts.
- Final current snapshot: 340 M4A / 340 manifest rows / 340 JSON outputs. Audit: 0 missing outputs, 0 source SHA mismatches, 0 manifest SHA mismatches, 0 manifest omissions, 0 size mismatches, 0 segment-bound errors, 0 invalid JSON, 0 missing local files, 0 duplicate Drive IDs, 0 partial files.
- Current classifications: 19 TRANSCRIBED, 72 TRANSCRIBED_REVIEW, 171 REVIEW_REQUIRED, 40 NO_SIGNAL, 38 VAD_NO_SPEECH. Manual-review queue: 171. These are machine hypotheses; no human acceptance is claimed.
- Updated reports: `C:\\StargradVoiceData\\reports\\transcript_all_review.md`, `transcript_review_queue.csv`, `transcript_all_summary.json`, `asr_integrity_audit_final.json`.
- Both recurring WDA tasks are enabled: `StargradVoice-DriveSync` and `StargradVoice-ASR`, each scheduled every 5 minutes. Both have LastTaskResult 0; a manual scheduled ASR trigger completed with LastTaskResult 0 and released its lock. Incremental ASR waits for DriveSync lock release and uses a separate ASR lock to prevent overlapping runs.
- Fresh Android Gradle unit tests on VP49 now PASS 42/42. Root cause of prior ClassNotFound failures was Gradle running from the non-ASCII Cyrillic user/project path. Using temporary ASCII drive aliases for both project root (H:) and Gradle user home (G:) made the fresh `testDebugUnitTest --rerun-tasks --no-daemon --max-workers=1` run succeed. No global path or user profile was changed.
- Final source checks: WDA processing 39/39 PASS; WDA source regression 22/22 PASS; VP49 Android unit tests 42/42 PASS; `git diff --check` clean before docs update.


## GPU benchmark and runtime reconciliation - 2026-12-02 20:05 +03

- Completed a 40-file batch comparison on sequences 299-338. Full metrics and limitations: docs/reports/2026-12-02-asr-gpu-benchmark.md and C:\StargradVoiceData\reports\asr_gpu_benchmark_2026-12-02.md.
- WDA active stack is faster-whisper 1.2.1 + CTranslate2 4.9.1 + large-v3-turbo on CUDA int8_float16; Silero ONNX v6 is CPU VAD. WhisperX and PyTorch are absent. A live CUDA recognition run showed RTX 3060 at 100% utilization, 1.3-2.6 GB VRAM and up to 76 W.
- Canonical runner imports processing/run_asr.py and constructs one WhisperModel before the file loop; model load is not repeated for each recording.
- Batch size 8 was retained as the only plausible batch candidate, not deployed: no-timestamp mode was faster but failed timestamp/segment invariants; timestamped batch still had 73 zero-duration word timestamps and 2 bad segment bounds. Forced Russian was rejected: auto language agreed with baseline on 40/40 files, while forced Russian overwrote 6 non-Russian auto labels. Precision comparison was not same-sample and is inconclusive.
- Decision: preserve the canonical timestamped independent VAD -> faster-whisper CUDA path and auto language. No WhisperX installation or production batch switch without a valid alignment/timeline proof and human-labelled quality set.
- Verified active scheduled path: StargradVoice-ASR -> Run-ASR-Incremental.ps1 -> run_all_ingested_vad_asr.py -> processing/run_asr.py -> processing/vad_gate.py. No active scheduled task action or directly invoked runtime script references the three legacy WDA entrypoints; they were moved unchanged to C:\StargradVoiceData\legacy-retired-20261202 with a retirement README.
- Fresh WDA tests in this session: processing 39/39 PASS; source regression 22/22 PASS; git diff --check PASS. Pytest is not installed in the runtime environment; unittest discovery is the repository's working test runner.
- Final archive readback after the 20:03 scheduled incremental pass: 346/346 incoming M4A, manifest rows, and JSON outputs; zero integrity failures. Statuses: 19 TRANSCRIBED, 72 TRANSCRIBED_REVIEW, 177 REVIEW_REQUIRED, 40 NO_SIGNAL, 38 VAD_NO_SPEECH. Review queue: 177; no human verification is claimed.
