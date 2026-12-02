# VAD absolute-time mapping — execution report

Date: 2026-12-02
Branch: feat/vad-before-asr-20261202

## Delivered
- Added `enrich_vad_interval_times` to the temporal contract.
- Every VAD interval now retains source-relative millisecond offsets and gains UTC boundaries; local ISO boundaries are also stored when an explicit Android timezone offset exists.
- Enrichment runs immediately after VAD classification, before category lists and ASR windows are built. Therefore `vad_intervals`, `speech_intervals`, `uncertain_intervals`, `noise_intervals`, and `silence_intervals` all carry the fields.
- JSON schema version advanced from 1.2 to 1.3. The compatible contract identifier remains `stargrad-speech-time-v1`.
- Legacy/unverified recordings do not receive fabricated absolute timestamps.
- Updated processing README and temporal contract documentation.

## Verification
- Regression tests cover UTC/local arithmetic, source-offset preservation, input immutability, and unknown-time legacy behavior.
- Pipeline tests cover timestamped no-speech and speech outputs.
- Full processing suite: 46 tests passed.
- Real WDA M4A smoke check: seq 360, 300480 ms, 4 VAD intervals. Every interval received UTC and +03:00 local boundaries. The full noise interval mapped from 2026-12-02T18:25:48.571Z to 18:30:48.827Z (local 21:25:48.571 to 21:30:48.827).
- The smoke check ran decode + VAD + timestamp mapping only; it did not rewrite transcript JSON/TXT or invoke ASR.
