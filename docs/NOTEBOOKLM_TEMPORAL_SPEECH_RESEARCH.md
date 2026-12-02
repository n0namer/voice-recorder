# Stargrad Voice — Temporal Speech Evidence & Promotions Data Model

Research pack for NotebookLM. Date: 2026-12-01.

## 1. Decision summary

Store speech as immutable, versioned evidence, not as a mutable transcript string. The primary evidence unit is a word occurrence with:
- immutable source recording identity and SHA-256;
- exact source-relative start/end offset in milliseconds;
- original recognized token and its confidence/alignment metadata;
- ASR run/model/version and processing variant;
- absolute UTC start/end only when the recording start instant is trustworthy.

A phrase, sentence, conversation, or business insight is a derived view over word occurrences. It must be possible to rebuild these views without changing or losing the original word evidence.

## 2. Time contract — critical

Formula:
`word_start_utc = recording_started_at_utc + source_start_ms * interval '1 millisecond'`
`word_end_utc = recording_started_at_utc + source_end_ms * interval '1 millisecond'`

Example: recording start = 2026-11-30T15:35:00Z; word offset = 236000 ms (00:03:56); result = 2026-11-30T15:38:56Z.

IMPORTANT: the filename pattern `rec_YYYYMMDD_HHMMSS_...` appears to encode a recording start wall-clock value, but filename text alone does not prove UTC. It may be device-local time. Do NOT append a UTC suffix or treat it as UTC without capture metadata proving the offset. Store separately:
- filename_start_raw (exact substring);
- recording_started_at_local (if known);
- recording_timezone (IANA zone, e.g. Europe/Amsterdam or Europe/Moscow);
- utc_offset_seconds_at_start (if known);
- recording_started_at_utc (timestamptz, nullable until proven);
- time_basis / time_quality / source of time evidence.
Best fix: at recording start, Android stores epoch milliseconds from System.currentTimeMillis() and monotonic elapsedRealtimeNanos(), plus timezone ID and offset, in a sidecar manifest. Keep filename for human navigation, not as sole clock authority. Compare wall-clock and monotonic clock to detect device clock jumps. Record upload_received_at_utc separately; upload time is not recording time.

For each ASR word, preserve offsets relative to the ORIGINAL M4A timeline. VAD/crops/normalized WAVs are derivatives. If a crop begins at original offset X, map every crop word offset back by X. Never reset offsets to crop-relative zero in the canonical evidence table.

## 3. Current implementation facts and gaps

Repository: n0namer/voice-recorder, branch fix/upload-active-segment-guard, baseline commit 61472b6 (local working changes may exist).
WDA data root: C:\StargradVoiceData
ASR runner: processing/run_asr.py
Model: faster-whisper large-v3-turbo, CUDA RTX 3060, int8_float16.
Current batch: 131 M4A, 11.051 hours; 19 TRANSCRIBED, 72 TRANSCRIBED_REVIEW, 40 NO_SIGNAL; 91 text hypotheses, 560 segments, 3,838 words. None is independently accepted restaurant dialogue.
Current JSON stores source_file, SHA-256, source_duration_s, source_start_ms=0, model, created_at_utc, segment start/end seconds, source_start_ms/source_end_ms, and per-word start/end seconds and probability.
GAP: canonical recording start UTC is not currently present in the shown ASR JSON schema. Current word timestamps are relative seconds; absolute UTC cannot be safely calculated from filename alone until capture metadata/timezone is validated. Existing JSON word offsets are enough to retain relative evidence.
Existing outputs: transcripts/raw/<recording>.json, .txt, ALL_TRANSCRIPTS.txt; reports/asr_final_summary.json/csv and asr_review_queue.csv.
Original M4A files are immutable and SHA-256 verified. Derived gain-normalized WAVs do not replace originals.

## 4. Recommended PostgreSQL model (MVP)

### recording
One row per original audio file/segment.
- recording_id uuid primary key
- device_id text, employee_id uuid nullable (only from trusted assignment / iiko shift, not voice biometrics)
- source_file_name text (exact original name)
- source_sha256 char(64) unique
- source_duration_ms bigint
- audio_codec, sample_rate_hz, channels
- filename_start_raw text
- recording_started_at_local timestamp without time zone nullable
- recording_timezone text nullable (IANA zone)
- utc_offset_seconds_at_start integer nullable
- recording_started_at_utc timestamptz nullable
- time_basis text: DEVICE_EPOCH | FILENAME_LOCAL | MANUAL_CORRECTION | UNKNOWN
- time_quality text: VERIFIED | ESTIMATED | UNKNOWN
- clock_wall_epoch_ms bigint nullable
- clock_monotonic_ns bigint nullable
- upload_received_at_utc timestamptz nullable
- manifest_json jsonb (original manifest snapshot)
- created_at_utc timestamptz not null default now()

Do not overwrite time corrections. Add a recording_time_assertion table with asserted start instant, source, confidence, who/what asserted it, created_at_utc, and supersedes_id. Current accepted time is a view selecting the active verified assertion. Preserve the original raw filename and first observed time.

### asr_run
One row per processing attempt/model/config:
- asr_run_id uuid primary key
- recording_id uuid references recording
- model_name, model_revision, runtime_version, language_code
- vad_mode, audio_variant, gain_db
- source_sha256_verified boolean
- run_status, created_at_utc
- config_json jsonb, output_sha256 char(64)

### transcript_segment
One row per ASR segment/hypothesis:
- segment_id uuid primary key
- asr_run_id uuid references asr_run
- recording_id uuid references recording
- segment_index integer
- source_start_ms bigint, source_end_ms bigint
- text_raw text (exact output)
- language_code, language_probability
- avg_logprob, no_speech_probability, compression_ratio
- review_status text (UNREVIEWED / NEEDS_REVIEW / ACCEPTED / REJECTED)
- created_at_utc
Keep multiple hypotheses from different ASR runs; never replace the earlier output.

### transcript_word
One row per token occurrence, not per unique vocabulary word:
- word_id uuid primary key
- segment_id uuid references transcript_segment
- word_index integer
- token_raw text
- source_start_ms bigint, source_end_ms bigint
- probability real nullable
- alignment_method text (ASR_NATIVE / FORCED_ALIGNMENT / MANUAL)
- alignment_confidence real nullable
- created_at_utc timestamptz
Unique(segment_id, word_index). Keep punctuation in raw token or store punctuation separately; do not normalize away the original token.

### derived_phrase / conversation_episode
Derived, rebuildable entities:
- phrase_id uuid, recording_id, start_ms, end_ms, text_rendered, grouping_version, created_at_utc
- episode_id uuid, start_ms, end_ms, speaker_cluster_id nullable, sessionizer_version
These tables may be regenerated. Their IDs must not become the primary evidence references. A phrase references word_ids or a word range.

### campaign / promotion
A promotion is a time-valid business object:
- promotion_id uuid
- external_promo_id text nullable
- name, description, promo_code, discount_type, discount_value, conditions_json
- valid_during tstzrange (start inclusive, end exclusive)
- timezone text (business calendar zone)
- source_system, source_record_id, source_payload jsonb
- observed_at_utc, source_updated_at_utc
- version / supersedes_id
Use a separate immutable campaign_version/history table if source records can change. Do not infer the effective period from the date an export was downloaded.

### speech_promotion_mention
A detected mention is an evidence-backed interpretation:
- mention_id uuid
- recording_id, segment_id, start_ms, end_ms
- first_word_id, last_word_id
- candidate_promotion_id nullable
- matched_code_raw nullable
- mention_type (CODE_SPOKEN / OFFER_MENTIONED / DISCOUNT_DISCUSSION / UNKNOWN)
- extraction_model, extraction_version
- confidence, review_status
- created_at_utc
Keep candidate mentions even when ambiguous; do not force a match.

## 5. UTC projection / query

Use PostgreSQL `timestamptz` for instants. PostgreSQL stores timezone-aware timestamps internally in UTC and converts for display according to session TimeZone. Keep IANA zone separately for local business calendars.

Illustrative query (only for recordings with verified UTC start):
```sql
SELECT
  w.word_id,
  w.token_raw,
  r.recording_started_at_utc
    + w.source_start_ms * interval '1 millisecond' AS word_start_utc,
  r.recording_started_at_utc
    + w.source_end_ms * interval '1 millisecond' AS word_end_utc,
  w.probability,
  s.review_status,
  r.source_file_name,
  r.source_sha256
FROM transcript_word w
JOIN transcript_segment s USING (segment_id)
JOIN recording r USING (recording_id)
WHERE r.time_quality = 'VERIFIED'
ORDER BY word_start_utc;
```

If time_quality is UNKNOWN/ESTIMATED, show relative offset and do not pretend it is UTC.

## 6. Promotions and sales: do not make a false 1:1 assumption

A day with 100 sales does NOT imply 100 spoken promotion mentions. One mention can precede multiple orders; one order can have no spoken mention; one conversation may cover multiple orders; a promotion can be active but never mentioned; staff may refer to a promotion without saying its exact code.

Keep three independent facts:
1. POS fact: discount/promotion applied to an order, sourced from iiko.
2. Speech fact: a phrase/token was spoken at a precise time, sourced from audio + ASR.
3. Match hypothesis: speech mention may refer to a promotion/order, with confidence, evidence and review state.

Promotion validity must be temporal: `valid_from_utc <= utterance_utc < valid_to_utc`, or use `tstzrange @> utterance_utc`. Also retain local timezone and source policy. If time validity is unknown, do not claim active/inactive.

For orders, preserve iiko event time, event ingestion time, source order ID, employee, table and applied discounts separately. Speech↔order association starts as candidate/ambiguous, never timestamp-only confirmed. One waiter can have several concurrent orders.

## 7. Data immutability and display flexibility

Raw evidence is append-only:
- original M4A bytes + SHA-256;
- capture manifest as received;
- every ASR run and its exact model/config;
- every segment and word hypothesis;
- iiko source payload and event time;
- manual corrections as new annotation records with author/time/reason.

Do not edit transcript_word.token_raw in place. Corrections go into transcript_word_annotation (word_id, corrected_text, reviewer, reason, created_at_utc, supersedes_id). Display text is a view selecting accepted annotations, else raw token. Phrase segmentation, punctuation, capitalization, speaker labels, search indexing and UI are derived projections. This allows changing the UI without losing provenance.

Suggested indexes:
- recording(recording_started_at_utc)
- transcript_word(recording_id, source_start_ms)
- transcript_word GIN on normalized token/search vector as needed
- campaign using GiST(valid_during)
- speech_promotion_mention(candidate_promotion_id, review_status)
Partition by recording date only after measured volume requires it; do not prematurely partition.

## 8. Word-level timestamps and alignment

Current faster-whisper output already stores per-word start/end offsets and token probability. Verify whether these timestamps are sufficiently accurate on real restaurant speech. WhisperX research explains that forced phoneme alignment can provide word-level timestamps and VAD cut/merge can improve long-form processing; it is a candidate for evaluation, not an automatic migration. Compare against hand-labelled clips in Russian and noisy restaurant conditions. Keep ASR hypothesis timestamps and forced-alignment timestamps as separate versioned alignment records; never silently replace the first.

## 9. iiko integration context

Official iikoFront V9 notifications include OrderChanged and CurrentUserChanged and discount-related events; IOrder exposes AppliedDiscounts and CloseTime. The API docs prove the interfaces exist, not that our tenant has permissions or exact data fields configured. Build read-only event capture and preserve event_time vs received_at. Validate actual organization access with small read-only samples before designing final joins.

## 10. Primary sources

- PostgreSQL date/time types: https://www.postgresql.org/docs/current/datatype-datetime.html
- PostgreSQL generated columns: https://www.postgresql.org/docs/current/ddl-generated-columns.html
- PostgreSQL date/time functions: https://www.postgresql.org/docs/current/functions-datetime.html
- WhisperX paper: https://arxiv.org/abs/2303.00747
- WhisperX implementation: https://github.com/m-bain/whisperX
- iikoFront V9 notifications: https://iiko.github.io/front.api.sdk/v9/html/T_Resto_Front_Api_INotificationService.htm
- iikoFront V9 IOrder: https://iiko.github.io/front.api.sdk/v9/html/Properties_T_Resto_Front_Api_Data_Orders_IOrder.htm
- iiko API developer portal: https://api.iiko.help/en/
- NotebookLM/Gemini Notebook create notebook help: https://support.google.com/gemininotebook/answer/16206563
- notebooklm-py project and CLI docs (community automation, not Google official API): https://github.com/teng-lin/notebooklm-py

## 11. Open questions for NotebookLM research

1. What are the most reliable capture-time sources on Android (epoch wall clock + elapsedRealtime), and how should clock jumps be detected?
2. Which ASR/forced-alignment stack gives best Russian word timing on noisy restaurant speech with RTX 3060 6 GB?
3. How to model immutable ASR hypotheses and human corrections with auditable provenance?
4. Which iiko APIs expose applied discount, promotion validity windows, order employee/table, and event timestamps in the actual licensed configuration?
5. How to link a speech mention to an applied discount without false positives? Propose probabilistic candidate ranking and explicit confirmation rules.
6. How should the BI layer count sales, applied promotions, spoken mentions, and mention-to-sale conversion without confusing their grains?


---

## 12. Принятое уточнение архитектуры от 2026-12-01 — заменяет прежнюю рекомендацию о совместной схеме

Для первого Speech Evidence MVP базовая модель хранит только аудиозаписи, capture time, ASR runs, transcript segments, words и annotations. Не создавать в ней таблицы iiko events, orders, tables, employees, promotions или discounts. Не вводить обязательные foreign keys на Aika Loader или другую внешнюю систему.

Возможное сопоставление речи с любыми внешними событиями по времени будет отдельным слоем/адаптером после получения реальных требований и проверки источников. Сейчас не фиксировать конкретную модель iiko correlation и не считать timestamp overlap доказанной связью.

Android-контракт времени уточнён: dt/tm/ms/utc в имени файла и соответствующие Google Drive appProperties создаются при старте сегмента, до записи. Это capture start, не upload time. Canonical filename с timezone offset и epoch seconds позволяет вычислить UTC; старые имена без offset остаются timezone-unknown.

Нормативный контракт и реализованный SQL DDL: docs/TEMPORAL_SPEECH_DATA_CONTRACT.md и processing/sql/001_speech_evidence.sql. Этот addendum имеет приоритет над прежними предложениями разделов 4, 6 и 9 данного исследовательского черновика.
