import unittest

from vad_gate import classify_vad_frames, build_asr_windows
from temporal_contract import source_offsets_from_crop, event_time_from_source_offset


class VadClassificationTests(unittest.TestCase):
    def test_five_minute_digital_silence_is_one_full_source_interval(self):
        frames = 300_000 // 32
        intervals = classify_vad_frames(
            [0.0] * frames,
            [-100.0] * frames,
            source_duration_ms=300_000,
        )
        self.assertEqual(len(intervals), 1)
        self.assertEqual(intervals[0]["kind"], "DIGITAL_SILENCE")
        self.assertEqual(intervals[0]["start_ms"], 0)
        self.assertEqual(intervals[0]["end_ms"], 300_000)

    def test_speech_uncertain_and_noise_are_distinguished(self):
        probabilities = [0.8] * 10 + [0.2] * 10 + [0.01] * 10
        rms = [-30.0] * 10 + [-40.0] * 10 + [-40.0] * 10
        intervals = classify_vad_frames(
            probabilities, rms, source_duration_ms=960, min_speech_duration_ms=0
        )
        self.assertEqual([x["kind"] for x in intervals], ["SPEECH", "UNCERTAIN", "NOISE"])
        self.assertEqual(intervals[0]["start_ms"], 0)
        self.assertEqual(intervals[-1]["end_ms"], 960)

    def test_last_partial_frame_is_clamped_to_original_duration(self):
        intervals = classify_vad_frames(
            [0.0, 0.0], [-100.0, -100.0], source_duration_ms=50
        )
        self.assertEqual(intervals[-1]["end_ms"], 50)

    def test_short_speech_candidate_is_retained_as_uncertain_not_dropped(self):
        intervals = classify_vad_frames(
            [0.8] * 4, [-35.0] * 4, source_duration_ms=128,
            min_speech_duration_ms=250,
        )
        self.assertEqual(intervals[0]["kind"], "UNCERTAIN")


class VadWindowTests(unittest.TestCase):
    def test_asr_windows_include_speech_and_uncertain_but_exclude_noise_and_silence(self):
        intervals = [
            {"kind": "SPEECH", "start_ms": 1000, "end_ms": 2000},
            {"kind": "UNCERTAIN", "start_ms": 2400, "end_ms": 3000},
            {"kind": "NOISE", "start_ms": 4000, "end_ms": 5000},
            {"kind": "DIGITAL_SILENCE", "start_ms": 5000, "end_ms": 9000},
        ]
        windows = build_asr_windows(intervals, merge_gap_ms=500)
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0]["start_ms"], 1000)
        self.assertEqual(windows[0]["end_ms"], 3000)
        self.assertEqual(windows[0]["kind"], "UNCERTAIN")

    def test_separated_speech_windows_keep_separate_original_offsets(self):
        intervals = [
            {"kind": "SPEECH", "start_ms": 10_000, "end_ms": 11_000},
            {"kind": "SPEECH", "start_ms": 20_000, "end_ms": 21_000},
        ]
        windows = build_asr_windows(intervals, merge_gap_ms=500)
        self.assertEqual([(x["start_ms"], x["end_ms"]) for x in windows],
                         [(10_000, 11_000), (20_000, 21_000)])


class SourceOffsetTests(unittest.TestCase):
    def test_crop_relative_times_restore_to_original_m4a_offsets(self):
        self.assertEqual(source_offsets_from_crop(60_000, 1.25, 2.5),
                         (61_250, 62_500))

    def test_source_offset_maps_to_utc_from_recording_start(self):
        self.assertEqual(
            event_time_from_source_offset("2026-12-01T12:35:00.254Z", 61_250),
            "2026-12-01T12:36:01.504Z",
        )

    def test_legacy_recording_without_utc_keeps_event_time_unknown(self):
        self.assertIsNone(event_time_from_source_offset(None, 61_250))


    def test_short_uncertain_candidate_gets_context_window_for_review_asr(self):
        windows = build_asr_windows(
            [{"kind": "UNCERTAIN", "start_ms": 5000, "end_ms": 5032}],
            context_pad_ms=250, min_window_ms=1000, source_duration_ms=10_000,
        )
        self.assertEqual(len(windows), 1)
        self.assertEqual((windows[0]["start_ms"], windows[0]["end_ms"]), (4516, 5516))
        self.assertTrue(windows[0]["contains_uncertain"])

if __name__ == "__main__":
    unittest.main()
