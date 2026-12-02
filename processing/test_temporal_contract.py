import unittest
from temporal_contract import capture_time_from_filename, seconds_to_source_ms, enrich_vad_interval_times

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


class WdaFilenameCompatibilityTests(unittest.TestCase):
    def test_existing_wda_filename_preserves_timezone_and_utc(self):
        result = capture_time_from_filename(
            "rec_mid4153_tm20261201T120002+0300_utc1796115602_seq00000087.m4a"
        )
        self.assertEqual(
            result["recording_started_at_utc"], "2026-12-01T09:00:02.000Z"
        )
        self.assertEqual(result["capture_time_quality"], "DEVICE_RECORDED")
        self.assertEqual(result["capture_device_short_id"], "4153")
        self.assertEqual(result["segment_sequence"], 87)


    def test_device_local_filename_without_timezone_does_not_invent_utc(self):
        result = capture_time_from_filename(
            "rec_mid4153_dt20261130_tm225818_ms550_seq00000036.m4a"
        )
        self.assertIsNone(result["recording_started_at_utc"])
        self.assertEqual(result["capture_time_quality"], "UNKNOWN")
        self.assertEqual(result["capture_device_short_id"], "4153")
        self.assertEqual(result["segment_sequence"], 36)


class ContainerCreationTimeTests(unittest.TestCase):
    def test_local_only_filename_derives_utc_from_m4a_end_time_minus_duration(self):
        from temporal_contract import apply_container_creation_time
        capture = capture_time_from_filename(
            "rec_mid4153_dt20261130_tm225818_ms550_seq00000036.m4a"
        )
        enriched = apply_container_creation_time(
            capture, "2026-11-30T20:03:19.000000Z", 300_800
        )
        self.assertEqual(
            enriched["recording_started_at_utc"], "2026-11-30T19:58:18.200Z"
        )
        self.assertEqual(enriched["capture_time_quality"], "DERIVED_FROM_CONTAINER_END_TIME")
        self.assertEqual(enriched["capture_time_uncertainty_ms"], 1000)

    def test_explicit_filename_utc_remains_canonical_and_is_cross_checked(self):
        from temporal_contract import apply_container_creation_time
        capture = capture_time_from_filename(
            "rec_mid4153_tm20261201T004603+0300_utc1796075163_seq00000058.m4a"
        )
        enriched = apply_container_creation_time(
            capture, "2026-11-30T21:51:04.000000Z", 300_480
        )
        self.assertEqual(
            enriched["recording_started_at_utc"], "2026-11-30T21:46:03.000Z"
        )
        self.assertEqual(enriched["container_start_crosscheck_delta_ms"], 520)
        self.assertFalse(enriched["capture_time_conflict"])

    def test_missing_container_time_does_not_invent_utc(self):
        from temporal_contract import apply_container_creation_time
        capture = capture_time_from_filename(
            "rec_mid4153_dt20261130_tm225818_ms550_seq00000036.m4a"
        )
        enriched = apply_container_creation_time(capture, None, 300_800)
        self.assertIsNone(enriched["recording_started_at_utc"])


class VadAbsoluteTimeTests(unittest.TestCase):
    def test_vad_intervals_get_utc_and_local_boundaries_from_source_offsets(self):
        intervals = [{
            "kind": "SPEECH", "start_ms": 125400, "end_ms": 128900,
            "mean_speech_probability": 0.91, "peak_rms_dbfs": -22.5,
        }]
        enriched = enrich_vad_interval_times(
            intervals, "2026-12-02T18:25:48.347Z", "+0300"
        )
        self.assertEqual(enriched[0]["start_time_utc"], "2026-12-02T18:27:53.747Z")
        self.assertEqual(enriched[0]["end_time_utc"], "2026-12-02T18:27:57.247Z")
        self.assertEqual(enriched[0]["start_local"], "2026-12-02T21:27:53.747+03:00")
        self.assertEqual(enriched[0]["end_local"], "2026-12-02T21:27:57.247+03:00")
        self.assertEqual(enriched[0]["start_ms"], 125400)
        self.assertEqual(set(intervals[0]), {"kind", "start_ms", "end_ms", "mean_speech_probability", "peak_rms_dbfs"})

    def test_legacy_interval_does_not_invent_absolute_or_local_time(self):
        intervals = [{"kind": "NOISE", "start_ms": 1000, "end_ms": 2000}]
        enriched = enrich_vad_interval_times(intervals, None, None)
        self.assertIsNone(enriched[0]["start_time_utc"])
        self.assertIsNone(enriched[0]["end_time_utc"])
        self.assertIsNone(enriched[0]["start_local"])
        self.assertIsNone(enriched[0]["end_local"])
