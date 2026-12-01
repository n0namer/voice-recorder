import unittest
from temporal_contract import capture_time_from_filename, seconds_to_source_ms

class CaptureTimeTests(unittest.TestCase):
    def test_android_filename_is_segment_start_and_utc(self):
        result = capture_time_from_filename("rec_midA1B2_dt20261201_tm153500+0300_ms254_utc1796128500_seq00000042.m4a")
        self.assertEqual(result["capture_time_basis"], "ANDROID_FILENAME_TM_MS_WITH_UTC_CROSSCHECK")
        self.assertEqual(result["recording_started_at_utc"], "2026-12-01T12:35:00.254Z")
        self.assertEqual(result["capture_start_epoch_ms"], 1796128500254)
        self.assertEqual(result["segment_sequence"], 42)

    def test_android_filename_accepts_six_character_device_postfix(self):
        result = capture_time_from_filename("rec_midA1B2C3_dt20261201_tm002302+0300_ms763_utc1796073782_seq00000053.m4a")
        self.assertEqual(result["capture_device_short_id"], "A1B2C3")
        self.assertEqual(result["recording_started_at_utc"], "2026-11-30T21:23:02.763Z")
        self.assertEqual(result["capture_start_epoch_ms"], 1796073782763)

    def test_legacy_filename_does_not_invent_utc(self):
        result = capture_time_from_filename("rec_20261130_183500_254_6aff054d-bb9a-4486-92de-1a0173119be7.m4a")
        self.assertIsNone(result["recording_started_at_utc"])
        self.assertEqual(result["capture_time_quality"], "UNKNOWN")
        self.assertEqual(result["capture_time_basis"], "LEGACY_FILENAME_LOCAL_UNVERIFIED")

    def test_inconsistent_android_epoch_is_rejected(self):
        with self.assertRaises(ValueError):
            capture_time_from_filename("rec_midA1B2_dt20261201_tm153500+0300_ms254_utc1796128501_seq00000042.m4a")

    def test_source_offsets_round_to_ms(self):
        self.assertEqual(seconds_to_source_ms(1.2346), 1235)
        self.assertEqual(seconds_to_source_ms(0.0), 0)

if __name__ == "__main__":
    unittest.main()

import tempfile
from pathlib import Path
import run_asr

class OutputArchiveTests(unittest.TestCase):
    def test_existing_latest_outputs_are_archived_before_next_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            original_root = run_asr.ROOT
            try:
                run_asr.ROOT = Path(tmp)
                latest = Path(tmp) / "transcripts" / "raw"
                latest.mkdir(parents=True)
                out_json = latest / "sample.json"
                out_txt = latest / "sample.txt"
                out_json.write_text('{"hypothesis": "old"}', encoding="utf-8")
                out_txt.write_text("old transcript", encoding="utf-8")
                next_run = run_asr.archive_previous_output(out_json, out_txt, "sample")
                self.assertEqual(next_run, 2)
                archives = list((Path(tmp) / "transcripts" / "versions" / "sample").iterdir())
                self.assertEqual(len(archives), 2)
                self.assertEqual({p.suffix for p in archives}, {".json", ".txt"})
                self.assertEqual(out_json.read_text(encoding="utf-8"), '{"hypothesis": "old"}')
            finally:
                run_asr.ROOT = original_root
