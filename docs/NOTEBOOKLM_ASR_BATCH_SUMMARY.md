# Stargrad Voice — ASR batch summary (2026-12-01)

## Verified batch
- 131 original M4A files; total duration 11.051 hours.
- 19 TRANSCRIBED.
- 72 TRANSCRIBED_REVIEW.
- 40 NO_SIGNAL.
- 91 files have text hypotheses.
- 560 ASR segments; 3,838 words.
- 72 files in manual review queue.
- 131/131 source SHA-256 values rechecked; no mismatch; original audio unchanged.

## Model and pipeline
- faster-whisper 1.2.1 / CTranslate2 4.9.1 / PyAV 16.0.1.
- large-v3-turbo, CUDA RTX 3060 6GB, int8_float16.
- Word timestamps are recorded relative to each original file.
- Quiet audio uses derived peak-normalized WAV; originals remain immutable.
- 34 initial NO_SPEECH files were retried without VAD; text hypotheses were produced but remain review-only.

## Languages in 91 text-bearing files
Russian 24; English 58; Portuguese 2; Japanese 5; German 1; Icelandic 1.

## Interpretation limits
This is not a representative waiter-shift sample. It contains a project-planning voice memo, music/song lyrics and media speech, plus 40 consecutive near-digital-silence files. Do not treat generated text as accepted restaurant dialogue. Do not calibrate waiter ASR, diarization or speaker identity on this set.

## Files
- Full transcript: C:\StargradVoiceData\transcripts\raw\ALL_TRANSCRIPTS.txt
- Summary JSON: C:\StargradVoiceData\reports\asr_final_summary.json (kept in source system; JSON upload unsupported in NotebookLM)
- Review queue: C:\StargradVoiceData\reports\asr_review_queue.csv
- Per-recording JSON/TXT: C:\StargradVoiceData\transcripts\raw\
