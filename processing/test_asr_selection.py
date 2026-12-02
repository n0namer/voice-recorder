import json
import logging
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import run_asr


class CaptureTimeOrderingTests(unittest.TestCase):
    def test_newest_first_uses_capture_time_across_filename_generations(self):
        older_legacy = "rec_20261130_183500_254_6aff054d-bb9a-4486-92de-1a0173119be7.m4a"
        middle_wda = "rec_mid4153_tm20261201T004603+0300_utc1796075163_seq00000058.m4a"
        newest_current = "rec_mid7F4153_dt20261202_tm203027+0300_ms083_utc1796232627_seq00000349.m4a"
        rows = [{"file": name} for name in (older_legacy, newest_current, middle_wda)]
        ordered = run_asr.sort_rows_by_capture_time(rows, newest_first=True)
        self.assertEqual(
            [row["file"] for row in ordered],
            [newest_current, middle_wda, older_legacy],
        )

    def test_capture_date_filter_reads_source_date_not_download_date(self):
        today = "rec_mid7F4153_dt20261202_tm203027+0300_ms083_utc1796232627_seq00000349.m4a"
        yesterday = "rec_mid4153_tm20261201T004603+0300_utc1796075163_seq00000058.m4a"
        self.assertEqual(run_asr.capture_date_from_filename(today), "2026-12-02")
        self.assertEqual(run_asr.capture_date_from_filename(yesterday), "2026-12-01")

    def test_date_filter_rejects_filename_without_capture_date(self):
        with self.assertRaises(ValueError):
            run_asr.capture_date_from_filename("unknown-recording.m4a")


class FakeVad:
    def __init__(self, intervals):
        self.intervals = intervals

    def analyze(self, audio):
        return self.intervals


class FakeBatchPipeline:
    def __init__(self, word_start=10.2, word_end=10.3):
        self.calls = []
        self.word_start = word_start
        self.word_end = word_end

    def transcribe(self, audio, **kwargs):
        self.calls.append(kwargs)
        word = SimpleNamespace(start=self.word_start, end=self.word_end, word=" привет", probability=0.98)
        segment = SimpleNamespace(
            start=10.1, end=10.5, text=" привет",
            avg_logprob=-0.2, no_speech_prob=0.01, compression_ratio=1.1,
            words=[word],
        )
        info = SimpleNamespace(language="ru", language_probability=0.99)
        return iter([segment]), info


class FakeRetryModel:
    def transcribe(self, audio, **kwargs):
        word = SimpleNamespace(start=0.2, end=0.3, word=" привет", probability=0.98)
        segment = SimpleNamespace(
            start=0.1, end=0.5, text=" привет",
            avg_logprob=-0.2, no_speech_prob=0.01, compression_ratio=1.1,
            words=[word],
        )
        return iter([segment]), SimpleNamespace(language="ru", language_probability=0.99)


class RussianBatchInferenceTests(unittest.TestCase):
    def test_forced_russian_batch_keeps_source_timestamps_and_records_settings(self):
        filename = "rec_mid7F4153_dt20261202_tm203027+0300_ms083_utc1796232627_seq00000349.m4a"
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        (root / "incoming").mkdir()
        (root / "transcripts" / "raw").mkdir(parents=True)
        (root / "incoming" / filename).write_bytes(b"fixture-original")
        row = {"file": filename, "sha256": None, "duration_s": 30, "mean_volume_db": -35, "max_volume_db": -12}
        vad = FakeVad([{
            "kind": "SPEECH", "start_ms": 10_000, "end_ms": 11_000,
            "mean_speech_probability": 0.9, "peak_rms_dbfs": -25.0,
        }])
        batch = FakeBatchPipeline()
        args = SimpleNamespace(model="large-v3-turbo", language="ru", batch_size=8)
        with patch.object(run_asr, "ROOT", root), patch.object(
            run_asr, "decode_audio_file",
            return_value=np.zeros(30 * 16_000, dtype=np.float32),
            create=True,
        ), patch.object(run_asr, "probe_container_creation_time", return_value=None):
            result = run_asr.transcribe_one(
                object(), row, args, logging.getLogger("test_russian_batch"),
                vad_detector=vad, batch_pipeline=batch,
            )
            output = json.loads(
                (root / "transcripts" / "raw" / (Path(filename).stem + ".json")).read_text(encoding="utf-8")
            )

        self.assertEqual(result["status"], "ASR_COMPLETED")
        self.assertEqual(len(batch.calls), 1)
        call = batch.calls[0]
        self.assertEqual(call["language"], "ru")
        self.assertEqual(call["batch_size"], 8)
        self.assertTrue(call["word_timestamps"])
        self.assertFalse(call["without_timestamps"])
        self.assertFalse(call["vad_filter"])
        self.assertEqual(call["clip_timestamps"], [{"start": 9.75, "end": 11.25}])
        self.assertEqual(output["language"], "ru")
        self.assertEqual(output["language_mode"], "forced")
        self.assertEqual(output["batch_size"], 8)
        self.assertEqual(output["segments"][0]["source_start_ms"], 10_100)
        self.assertEqual(output["segments"][0]["words"][0]["source_offset_ms"], 10_200)

    def test_zero_duration_raw_word_is_quarantined_and_forces_review(self):
        filename = "rec_mid7F4153_dt20261202_tm203027+0300_ms083_utc1796232627_seq00000349.m4a"
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "incoming").mkdir()
            (root / "transcripts" / "raw").mkdir(parents=True)
            (root / "incoming" / filename).write_bytes(b"fixture-original")
            row = {"file": filename, "sha256": None, "duration_s": 30}
            vad = FakeVad([{
                "kind": "SPEECH", "start_ms": 10_000, "end_ms": 11_000,
                "mean_speech_probability": 0.9, "peak_rms_dbfs": -25.0,
            }])
            batch = FakeBatchPipeline(word_start=10.2, word_end=10.2)
            args = SimpleNamespace(model="large-v3-turbo", language="ru", batch_size=16)
            with patch.object(run_asr, "ROOT", root), patch.object(
                run_asr, "decode_audio_file",
                return_value=np.zeros(30 * 16_000, dtype=np.float32), create=True,
            ), patch.object(run_asr, "probe_container_creation_time", return_value=None):
                result = run_asr.transcribe_one(
                    FakeRetryModel(), row, args, logging.getLogger("test_zero_word"),
                    vad_detector=vad, batch_pipeline=batch,
                )
                output = json.loads(
                    (root / "transcripts" / "raw" / (Path(filename).stem + ".json")).read_text(encoding="utf-8")
                )

        self.assertEqual(result["status"], "ASR_COMPLETED")
        self.assertEqual(output["unmapped_words"], [])
        self.assertEqual(output["retried_vad_windows"][0]["quality"], "PASS")
        self.assertEqual(output["segments"][0]["word_alignment_method"], "ASR_NATIVE")
        self.assertEqual(output["segments"][0]["words"][0]["source_start_ms"], 9_950)
        self.assertFalse(any(
            word["end"] <= word["start"]
            for segment in output["segments"] for word in segment["words"]
        ))


if __name__ == "__main__":
    unittest.main()
