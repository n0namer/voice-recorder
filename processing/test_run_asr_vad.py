import json
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import run_asr


FILENAME = "rec_midA1B2_dt20261201_tm153500+0300_ms254_utc1796128500_seq00000042.m4a"


class FakeVad:
    def __init__(self, intervals):
        self.intervals = intervals

    def analyze(self, audio):
        return self.intervals


class FakeAsrModel:
    def __init__(self, word_start=0.2, word_end=0.3):
        self.calls = []
        self.word_start = word_start
        self.word_end = word_end

    def transcribe(self, audio, **kwargs):
        self.calls.append((audio, kwargs))
        word = SimpleNamespace(start=self.word_start, end=self.word_end, word=" привет", probability=0.98)
        segment = SimpleNamespace(
            start=0.1, end=0.5, text=" привет",
            avg_logprob=-0.2, no_speech_prob=0.01, compression_ratio=1.1,
            words=[word],
        )
        info = SimpleNamespace(language="ru", language_probability=0.98)
        return iter([segment]), info


class FakeBatchPipeline:
    def __init__(self, segments):
        self.segments = segments

    def transcribe(self, audio, **kwargs):
        return iter(self.segments), SimpleNamespace(
            language="ru", language_probability=0.98
        )


class RunAsrVadTests(unittest.TestCase):
    def run_in_temp_root(self, model, intervals, duration_s=30, batch_pipeline=None):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "incoming").mkdir()
        (root / "transcripts" / "raw").mkdir(parents=True)
        (root / "incoming" / FILENAME).write_bytes(b"fixture-original")
        row = {
            "file": FILENAME,
            "sha256": None,
            "duration_s": duration_s,
            "sample_rate": 16000,
            "channels": 1,
            "mean_volume_db": -35.0,
            "max_volume_db": -12.0,
        }
        args = SimpleNamespace(model="large-v3-turbo")
        with patch.object(run_asr, "ROOT", root), patch.object(
            run_asr, "decode_audio_file",
            return_value=np.zeros(int(duration_s * 16000), dtype=np.float32),
            create=True,
        ):
            result = run_asr.transcribe_one(
                model, row, args, logging.getLogger("test_run_asr_vad"),
                vad_detector=FakeVad(intervals),
                batch_pipeline=batch_pipeline,
            )
            output = json.loads((root / "transcripts" / "raw" / (Path(FILENAME).stem + ".json")).read_text(encoding="utf-8"))
        return result, output

    def test_batch_segment_matching_uses_maximum_vad_overlap(self):
        windows = [
            {"start_ms": 1000, "end_ms": 2000},
            {"start_ms": 3000, "end_ms": 4000},
        ]
        self.assertEqual(run_asr.match_vad_window(900, 2100, windows), 1)
        self.assertEqual(run_asr.match_vad_window(1800, 3300, windows), 2)
        self.assertIsNone(run_asr.match_vad_window(0, 500, windows))

    def test_vad_no_speech_never_calls_asr_and_keeps_full_timeline(self):
        model = FakeAsrModel()
        intervals = [{
            "kind": "DIGITAL_SILENCE", "start_ms": 0, "end_ms": 300_000,
            "mean_speech_probability": 0.0, "peak_rms_dbfs": -100.0,
        }]
        result, output = self.run_in_temp_root(model, intervals, duration_s=300)
        self.assertEqual(model.calls, [])
        self.assertEqual(result["status"], "VAD_NO_SPEECH")
        self.assertEqual(output["status"], "VAD_NO_SPEECH")
        self.assertEqual(output["schema_version"], "1.3")
        self.assertEqual(output["source_duration_ms"], 300_000)
        self.assertEqual(output["vad_intervals"][0]["end_ms"], 300_000)
        self.assertEqual(output["vad_intervals"][0]["start_time_utc"], "2026-12-01T12:35:00.254Z")
        self.assertEqual(output["vad_intervals"][0]["end_time_utc"], "2026-12-01T12:40:00.254Z")
        self.assertEqual(output["vad_intervals"][0]["start_local"], "2026-12-01T15:35:00.254+03:00")

    def test_only_speech_crops_are_transcribed_and_offsets_return_to_original(self):
        model = FakeAsrModel()
        intervals = [
            {"kind": "SPEECH", "start_ms": 10_000, "end_ms": 11_000,
             "mean_speech_probability": 0.9, "peak_rms_dbfs": -25.0},
            {"kind": "DIGITAL_SILENCE", "start_ms": 11_000, "end_ms": 20_000,
             "mean_speech_probability": 0.0, "peak_rms_dbfs": -100.0},
            {"kind": "SPEECH", "start_ms": 20_000, "end_ms": 21_000,
             "mean_speech_probability": 0.9, "peak_rms_dbfs": -25.0},
        ]
        result, output = self.run_in_temp_root(model, intervals)
        self.assertEqual(len(model.calls), 2)
        self.assertTrue(all(call[1]["vad_filter"] is False for call in model.calls))
        self.assertEqual(result["status"], "ASR_COMPLETED")
        segments = output["segments"]
        self.assertEqual([(s["source_start_ms"], s["source_end_ms"]) for s in segments],
                         [(9_850, 10_250), (19_850, 20_250)])
        words = [s["words"][0] for s in segments]
        self.assertEqual([(w["source_offset_ms"], w["source_end_ms"]) for w in words],
                         [(9_950, 10_050), (19_950, 20_050)])
        self.assertEqual(segments[0]["event_time_utc"], "2026-12-01T12:35:10.104Z")
        self.assertEqual(output["vad_intervals"][0]["start_time_utc"], "2026-12-01T12:35:10.254Z")
        self.assertEqual(output["vad_intervals"][0]["start_local"], "2026-12-01T15:35:10.254+03:00")
        self.assertNotIn("start_time_utc", output["asr_windows"][0])
        self.assertEqual(words[1]["event_time_utc"], "2026-12-01T12:35:20.204Z")

    def test_uncertain_window_is_sent_to_asr_but_requires_review(self):
        model = FakeAsrModel()
        intervals = [{
            "kind": "UNCERTAIN", "start_ms": 5_000, "end_ms": 6_000,
            "mean_speech_probability": 0.2, "peak_rms_dbfs": -55.0,
        }]
        result, output = self.run_in_temp_root(model, intervals)
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(result["status"], "REVIEW_REQUIRED")
        self.assertTrue(output["needs_review"])


    def test_zero_duration_word_uses_faster_whisper_alignment_fallback(self):
        model = FakeAsrModel(word_start=0.2, word_end=0.2)
        intervals = [{
            "kind": "SPEECH", "start_ms": 5_000, "end_ms": 6_000,
            "mean_speech_probability": 0.9, "peak_rms_dbfs": -35.0,
        }]
        aligned = [{
            "word": " привет",
            "source_start_ms": 5_200,
            "source_end_ms": 5_350,
            "probability": 0.95,
        }]
        with patch.object(run_asr, "forced_align_segment_words", return_value=aligned):
            result, output = self.run_in_temp_root(model, intervals)
        self.assertEqual(result["status"], "ASR_COMPLETED")
        self.assertEqual(output["unmapped_words"], [])
        self.assertEqual(output["segments"][0]["word_alignment_method"], "FORCED_ALIGNMENT")
        self.assertEqual(output["segments"][0]["words"][0]["source_start_ms"], 5_200)


    def test_segment_quality_gate_detects_zero_duration_and_repetition(self):
        zero = SimpleNamespace(start=0.1, end=0.5, words=[
            SimpleNamespace(start=0.2, end=0.2, word=" привет")
        ])
        repeated = SimpleNamespace(start=0.0, end=1.0, words=[
            SimpleNamespace(start=i * 0.1, end=i * 0.1 + 0.05, word=" WBD,")
            for i in range(8)
        ])
        healthy = SimpleNamespace(start=0.0, end=1.0, words=[
            SimpleNamespace(start=i * 0.1, end=i * 0.1 + 0.05, word=f" word{i}")
            for i in range(8)
        ])
        self.assertEqual(run_asr.segment_requires_retry(zero), "INVALID_WORD_INTERVAL")
        self.assertEqual(run_asr.segment_requires_retry(repeated), "REPETITION_LOOP")
        self.assertIsNone(run_asr.segment_requires_retry(healthy))

    def test_retry_vad_window_retranscribes_original_audio_crop(self):
        model = FakeAsrModel()
        audio = np.zeros(30 * 16000, dtype=np.float32)
        window = {"start_ms": 5_000, "end_ms": 6_000}
        entries, info, diagnostics = run_asr.retry_vad_window(model, audio, window, "ru")
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(diagnostics["quality"], "PASS")
        self.assertEqual(len(model.calls[0][0]), 16_000)
        self.assertTrue(model.calls[0][1]["word_timestamps"])
        self.assertEqual(entries[0][1], 5_000)
        self.assertEqual(info.language, "ru")

    def test_forced_alignment_uses_local_micro_crop_to_recover_zero_token(self):
        class FakeTokenizer:
            eot = 99
            def __init__(self, *args, **kwargs):
                pass
            def encode(self, text):
                return [1, 2]
            def split_to_word_tokens(self, tokens):
                return [" hello", " world"], [[1], [2]]

        class FakeAlignmentModel:
            hf_tokenizer = object()
            model = SimpleNamespace(is_multilingual=True)
            def feature_extractor(self, audio):
                return np.zeros((1, 80, 100), dtype=np.float32)
            def encode(self, features):
                return object()
            def find_alignment(self, tokenizer, tokens, encoder, frames, median_filter_width):
                ids = tokens[0]
                if len(ids) == 1:
                    return [[
                        {"word": " hello", "start": 0.2, "end": 0.4, "probability": 0.9}
                    ]]
                return [[
                    {"word": " hello", "start": 0.1, "end": 0.1, "probability": 0.0},
                    {"word": " world", "start": 0.1, "end": 0.5, "probability": 0.9},
                ]]

        audio = np.zeros(10 * 16000, dtype=np.float32)
        with patch("faster_whisper.tokenizer.Tokenizer", FakeTokenizer), patch(
            "faster_whisper.transcribe.merge_punctuations", lambda words, prepend, append: None
        ):
            aligned = run_asr.forced_align_segment_words(
                FakeAlignmentModel(), audio, "hello world", 2_000, 3_000, 10_000, "en"
            )
        self.assertEqual(len(aligned), 2)
        self.assertGreater(aligned[0]["source_end_ms"], aligned[0]["source_start_ms"])
        self.assertGreater(aligned[1]["source_end_ms"], aligned[1]["source_start_ms"])

    def test_retry_uses_second_decode_strategy_when_first_still_repeats(self):
        class SequenceModel:
            def __init__(self):
                self.calls = []
            def transcribe(self, audio, **kwargs):
                self.calls.append(kwargs)
                if len(self.calls) == 1:
                    words = [
                        SimpleNamespace(
                            start=0.1 + i * 0.01, end=0.105 + i * 0.01,
                            word=" WBD,", probability=0.9,
                        )
                        for i in range(8)
                    ]
                else:
                    words = [
                        SimpleNamespace(
                            start=0.1 + i * 0.05, end=0.14 + i * 0.05,
                            word=f" word{i}", probability=0.9,
                        )
                        for i in range(8)
                    ]
                segment = SimpleNamespace(
                    start=0.05, end=0.7, text="retry hypothesis",
                    avg_logprob=-0.2, no_speech_prob=0.01,
                    compression_ratio=1.1, words=words,
                )
                return iter([segment]), SimpleNamespace(
                    language="ru", language_probability=0.98
                )

        model = SequenceModel()
        audio = np.zeros(2 * 16000, dtype=np.float32)
        entries, _, diagnostics = run_asr.retry_vad_window(
            model, audio, {"start_ms": 0, "end_ms": 2000}, "ru"
        )
        self.assertEqual(len(model.calls), 2)
        self.assertEqual(model.calls[1]["no_repeat_ngram_size"], 3)
        self.assertEqual(model.calls[1]["repetition_penalty"], 1.2)
        self.assertEqual(diagnostics, {"attempts": 2, "quality": "PASS", "issue": None})
        self.assertEqual(len(entries), 1)

    def test_batch_repetition_loop_triggers_single_window_retry_and_is_replaced(self):
        model = FakeAsrModel()
        repeated_words = [
            SimpleNamespace(
                start=5.2 + i * 0.01, end=5.205 + i * 0.01,
                word=" WBD,", probability=0.99,
            )
            for i in range(8)
        ]
        batch_segment = SimpleNamespace(
            start=5.1, end=5.8, text=" WBD, " * 8,
            avg_logprob=-0.1, no_speech_prob=0.01, compression_ratio=4.0,
            words=repeated_words,
        )
        intervals = [{
            "kind": "SPEECH", "start_ms": 5_000, "end_ms": 6_000,
            "mean_speech_probability": 0.9, "peak_rms_dbfs": -35.0,
        }]
        result, output = self.run_in_temp_root(
            model, intervals, batch_pipeline=FakeBatchPipeline([batch_segment])
        )
        self.assertEqual(len(model.calls), 1)
        self.assertEqual(output["retried_vad_windows"][0]["quality"], "PASS")
        self.assertEqual(output["retried_vad_windows"][0]["attempts"], 1)
        self.assertEqual(output["segments"][0]["text"].strip(), "привет")
        self.assertEqual(output["segments"][0]["window_retry_quality"], "PASS")
        self.assertEqual(result["status"], "ASR_COMPLETED")

    def test_language_summary_ignores_short_uncertain_first_crop(self):
        observations = [
            (SimpleNamespace(language="en", language_probability=0.18),
             {"kind": "UNCERTAIN", "contains_uncertain": True, "start_ms": 0, "end_ms": 1000}),
            (SimpleNamespace(language="ru", language_probability=0.99),
             {"kind": "SPEECH", "contains_uncertain": False, "start_ms": 10_000, "end_ms": 20_000}),
            (SimpleNamespace(language="ru", language_probability=0.98),
             {"kind": "SPEECH", "contains_uncertain": False, "start_ms": 30_000, "end_ms": 60_000}),
        ]
        language, probability = run_asr.summarize_language_observations(observations)
        self.assertEqual(language, "ru")
        self.assertAlmostEqual(probability, (0.99 * 10_000 + 0.98 * 30_000) / 40_000, places=4)

    def test_language_summary_falls_back_when_all_windows_are_uncertain(self):
        observations = [
            (SimpleNamespace(language="en", language_probability=0.18),
             {"kind": "UNCERTAIN", "contains_uncertain": True, "start_ms": 0, "end_ms": 1000}),
            (SimpleNamespace(language="ru", language_probability=0.97),
             {"kind": "UNCERTAIN", "contains_uncertain": True, "start_ms": 5000, "end_ms": 10_000}),
        ]
        language, probability = run_asr.summarize_language_observations(observations)
        self.assertEqual(language, "ru")
        self.assertAlmostEqual(probability, 0.97, places=4)


if __name__ == "__main__":
    unittest.main()
