-- Standalone speech/time schema. Deliberately contains no iiko/POS/order entities.
BEGIN;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE IF NOT EXISTS speech_recording (
 recording_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 source_file_name text NOT NULL,
 source_sha256 char(64) NOT NULL UNIQUE CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
 source_duration_ms bigint NOT NULL CHECK (source_duration_ms > 0),
 audio_codec text, sample_rate_hz integer CHECK (sample_rate_hz IS NULL OR sample_rate_hz > 0),
 channels smallint CHECK (channels IS NULL OR channels > 0),
 capture_device_short_id text, segment_sequence bigint CHECK (segment_sequence IS NULL OR segment_sequence >= 0),
 recording_started_at_utc timestamptz, capture_start_epoch_ms bigint,
 capture_time_basis text NOT NULL DEFAULT 'UNKNOWN',
 capture_time_quality text NOT NULL DEFAULT 'UNKNOWN'
   CHECK (capture_time_quality IN ('DEVICE_RECORDED','VERIFIED','ESTIMATED','UNKNOWN')),
 capture_timezone_offset text, capture_time_raw jsonb NOT NULL DEFAULT '{}'::jsonb,
 capture_manifest jsonb NOT NULL DEFAULT '{}'::jsonb, upload_received_at_utc timestamptz,
 created_at_utc timestamptz NOT NULL DEFAULT now(),
 CHECK (recording_started_at_utc IS NULL OR capture_time_quality IN ('DEVICE_RECORDED','VERIFIED','ESTIMATED'))
);
CREATE TABLE IF NOT EXISTS speech_recording_time_assertion (
 assertion_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 recording_id uuid NOT NULL REFERENCES speech_recording(recording_id),
 asserted_started_at_utc timestamptz NOT NULL, assertion_source text NOT NULL,
 assertion_quality text NOT NULL CHECK (assertion_quality IN ('VERIFIED','ESTIMATED')),
 evidence jsonb NOT NULL DEFAULT '{}'::jsonb, asserted_by text NOT NULL,
 created_at_utc timestamptz NOT NULL DEFAULT now(),
 supersedes_assertion_id uuid REFERENCES speech_recording_time_assertion(assertion_id)
);
CREATE TABLE IF NOT EXISTS speech_asr_run (
 asr_run_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 recording_id uuid NOT NULL REFERENCES speech_recording(recording_id),
 run_number integer NOT NULL CHECK (run_number > 0),
 source_sha256 char(64) NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
 source_sha256_verified boolean NOT NULL, model_name text NOT NULL, model_revision text,
 runtime_name text, runtime_version text, language_code text,
 language_probability real CHECK (language_probability IS NULL OR language_probability BETWEEN 0 AND 1),
 transcription_mode text, audio_variant text NOT NULL DEFAULT 'original', gain_db real NOT NULL DEFAULT 0,
 config jsonb NOT NULL DEFAULT '{}'::jsonb, run_status text NOT NULL,
 output_sha256 char(64) CHECK (output_sha256 IS NULL OR output_sha256 ~ '^[0-9a-f]{64}$'),
 created_at_utc timestamptz NOT NULL DEFAULT now(), UNIQUE (recording_id, run_number)
);
CREATE TABLE IF NOT EXISTS speech_transcript_segment (
 segment_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 asr_run_id uuid NOT NULL REFERENCES speech_asr_run(asr_run_id),
 segment_index integer NOT NULL CHECK (segment_index >= 0),
 source_start_ms bigint NOT NULL CHECK (source_start_ms >= 0),
 source_end_ms bigint NOT NULL CHECK (source_end_ms > source_start_ms),
 text_raw text NOT NULL, avg_logprob real,
 no_speech_probability real CHECK (no_speech_probability IS NULL OR no_speech_probability BETWEEN 0 AND 1),
 compression_ratio real,
 review_status text NOT NULL DEFAULT 'UNREVIEWED'
   CHECK (review_status IN ('UNREVIEWED','NEEDS_REVIEW','ACCEPTED','REJECTED')),
 created_at_utc timestamptz NOT NULL DEFAULT now(), UNIQUE (asr_run_id, segment_index)
);
CREATE TABLE IF NOT EXISTS speech_transcript_word (
 word_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 segment_id uuid NOT NULL REFERENCES speech_transcript_segment(segment_id),
 word_index integer NOT NULL CHECK (word_index >= 0), token_raw text NOT NULL,
 source_start_ms bigint NOT NULL CHECK (source_start_ms >= 0),
 source_end_ms bigint NOT NULL CHECK (source_end_ms > source_start_ms),
 probability real CHECK (probability IS NULL OR probability BETWEEN 0 AND 1),
 alignment_method text NOT NULL DEFAULT 'ASR_NATIVE'
   CHECK (alignment_method IN ('ASR_NATIVE','FORCED_ALIGNMENT','MANUAL')),
 alignment_confidence real CHECK (alignment_confidence IS NULL OR alignment_confidence BETWEEN 0 AND 1),
 created_at_utc timestamptz NOT NULL DEFAULT now(), UNIQUE (segment_id, word_index)
);
CREATE TABLE IF NOT EXISTS speech_word_annotation (
 annotation_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
 word_id uuid NOT NULL REFERENCES speech_transcript_word(word_id),
 corrected_text text NOT NULL,
 annotation_type text NOT NULL CHECK (annotation_type IN ('CORRECTION','DISPLAY_NORMALIZATION')),
 reviewer text NOT NULL, reason text, created_at_utc timestamptz NOT NULL DEFAULT now(),
 supersedes_annotation_id uuid REFERENCES speech_word_annotation(annotation_id)
);
CREATE INDEX IF NOT EXISTS ix_speech_recording_start_utc ON speech_recording(recording_started_at_utc);
CREATE INDEX IF NOT EXISTS ix_speech_segment_asr_time ON speech_transcript_segment(asr_run_id, source_start_ms);
CREATE INDEX IF NOT EXISTS ix_speech_word_segment_time ON speech_transcript_word(segment_id, source_start_ms);
CREATE INDEX IF NOT EXISTS ix_speech_word_token_raw ON speech_transcript_word(token_raw);
COMMIT;
