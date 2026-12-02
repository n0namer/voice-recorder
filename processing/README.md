# Stargrad Voice Processing

Local, reproducible processing pipeline for WDA. Product requirements and stage order are defined in ../docs/PROJECT_PLAN.md.

## Runtime data

All runtime data lives outside Git at C:\StargradVoiceData.

- Input originals: incoming\
- Inventory and SHA-256: manifests\audio_inventory.json
- Audio Quality Gate: quality\audio_quality_report.json and .csv
- Derived gain-normalized audio (only for low-level inputs): prepared\asr_gain\
- Per-recording ASR JSON/TXT: transcripts\raw\
- Combined transcript: transcripts\raw\ALL_TRANSCRIPTS.txt
- ASR summary: reports\asr_final_summary.json and .csv
- Manual review queue: reports\asr_review_queue.csv
- Logs: logs\asr_run.log

## WDA ASR environment

- Python 3.12
- faster-whisper 1.2.1
- ctranslate2 4.9.1
- av 16.0.1 (pinned; PyAV 19 was incompatible with this faster-whisper decode call)
- Model: large-v3-turbo
- Device: NVIDIA RTX 3060 6 GB
- Compute type: int8_float16
- Language: forced Russian (`ru`) for the current restaurant workload
- BatchedInferencePipeline batch size: 16 (validated against batch 8 on the same 10-file sample)
- Independent Silero VAD v6 ONNX on CPU gates ASR windows; uncertain windows are retained for review
- Word timestamps enabled; segment and word offsets map back to the original recording
- Each VAD interval (`SPEECH`, `UNCERTAIN`, `NOISE`, `DIGITAL_SILENCE`) stores source-relative `start_ms`/`end_ms` plus `start_time_utc`/`end_time_utc` and `start_local`/`end_local` when capture-time and timezone metadata are trustworthy
- Legacy recordings without a trustworthy UTC start keep absolute timestamp fields null; no filesystem or host timezone is inferred

Install the WDA runtime into C:\StargradVoiceData\.venv using Python 3.12. CUDA DLLs from the nvidia Python packages must be added to PATH and kept loaded for the process.

## Run

First run inventory and Audio Quality Gate. Then run the command below from PowerShell:

C:\StargradVoiceData\.venv\Scripts\python.exe C:\Users\USER\Documents\DEV\Stargrad\voice-recorder\processing\run_asr.py

Options:
- --only-quiet processes only low-level, non-silent recordings.
- --only-no-speech selects files previously marked NO_SPEECH.
- --fallback-no-vad retries empty VAD results without VAD and marks any resulting text for review.
- --limit N limits a diagnostic run.
- --force ignores existing per-file outputs and reruns them.

The runner is idempotent: it verifies each source SHA-256 and skips an existing transcript only when the stored source hash matches.

## ASR status meanings

- TRANSCRIBED: text segments produced.
- TRANSCRIBED_REVIEW: text produced, but confidence, language detection, or audio level warrants manual review.
- NO_SPEECH: VAD found no speech. This is not proof that the file is silent; it may contain music, noise, or speech below VAD sensitivity.
- NO_SIGNAL: near-digital silence by source measurement; no transcript is fabricated.

Low-level recordings are copied to a derived PCM WAV with gain only. Originals are immutable. If VAD finds no speech in a low-level file, the runner stores an unfiltered fallback hypothesis and marks it for review. No source file is overwritten or deleted.

## Current batch (2026-12-01)

131 M4A originals, 11.051 hours total. All 131 passed FFprobe and full FFmpeg decode; SHA-256 recheck after ASR found no source changes.

- 19 TRANSCRIBED
- 72 TRANSCRIBED_REVIEW
- 40 NO_SIGNAL
- 91 files with text hypotheses
- 560 segments / 3,838 words
- 72 files in the review queue

The 34 files initially classified NO_SPEECH by VAD received a second pass without VAD using derived peak-normalized copies. All produced text hypotheses, but they remain in REVIEW; some include song lyrics/media speech. They are not accepted restaurant dialogue.

The 40 NO_SIGNAL files are the consecutive five-minute files beginning at 12:00 on 2026-12-01. This is consistent with the playback source (speaker/music) having stopped; it does not by itself prove a microphone fault. The 34 NO_SPEECH files are a separate category and must not be equated with digital silence.

The asynchronous playback candidate was built on VP49 and installed as an in-place update on the connected S55 (Android 13). Android MediaPlayer/NuPlayer opened the AAC decoder and entered its running state; the AudioTrack was active. Stopping playback left the foreground RecordingService running. Physical loudness was not independently measured. Unit tests remain unverified because the Gradle test worker failed to launch (GradleWorkerMain class not found).

These are machine-generated hypotheses, not accepted restaurant dialogue or employee identity labels. Diarization, speaker identity, and any iiko correlation are separate later stages.


## Temporal speech data contract (2026-12-01)

- Canonical capture start is parsed from Android filename fields dt/tm/ms/utc; these fields are created when the segment starts, not when it is uploaded.
- The parser stores UTC only for canonical names with explicit timezone offset and a matching UTC epoch-second field. Legacy names remain timezone-unknown.
- ASR JSON schema 1.1 stores capture-time provenance plus integer millisecond offsets for every segment and word. Raw token text is preserved separately from display/correction layers.
- Each ASR execution has an asr_run_id/run number. Before a non-skipped rerun replaces the compatibility 'latest' JSON/TXT, the previous output is copied to transcripts/versions/<recording>/; historical hypotheses are retained.
- Standalone PostgreSQL DDL: sql/001_speech_evidence.sql. It contains speech/time entities only; it has no iiko/POS/order dependency. DDL has been authored but not applied to any database.
- Run parser tests: C:\StargradVoiceData\.venv\Scripts\python.exe -m unittest discover -s processing -p "test_*.py" -v
- Contract details: ../docs/TEMPORAL_SPEECH_DATA_CONTRACT.md


## Speech Intelligence event candidate contract (draft v0.1)

`speech_event_contract.py` validates immutable, evidence-linked speech event candidates using the draft taxonomy in `../docs/SPEECH_INTELLIGENCE_TAXONOMY.md`. It validates source offsets, recording/segment bounds, event type, separate ASR/classifier confidence, UTC timestamps, reviewer state, and rejects undeclared fields such as order/POS references. `test_speech_event_contract.py` covers the contract. This is a data-contract validator only: it does not run an event classifier, write to a database, or establish that a candidate is a business fact. No database migration is applied.
