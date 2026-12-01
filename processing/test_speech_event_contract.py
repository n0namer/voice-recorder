import unittest
from dataclasses import replace

from speech_event_contract import SpeechEventCandidate


def candidate(**overrides):
    values = {
        "event_candidate_id": "00000000-0000-4000-8000-000000000001",
        "recording_id": "recording-001",
        "asr_run_id": "asr-run-001",
        "transcript_segment_id": "segment-001",
        "source_start_ms": 1200,
        "source_end_ms": 1900,
        "event_type": "UPSELL_OFFER",
        "quote_raw": "Могу предложить десерт?",
        "speaker_ref": None,
        "asr_confidence": 0.94,
        "event_confidence": 0.87,
        "classifier_id": "stargrad-speech-events",
        "classifier_version": "0.1.0",
        "taxonomy_version": "stargrad-speech-events/0.1",
        "review_status": "CANDIDATE",
        "reviewer_id": None,
        "reviewed_at_utc": None,
        "created_at_utc": "2026-12-01T10:00:00Z",
    }
    values.update(overrides)
    return SpeechEventCandidate(**values)


class SpeechEventContractTests(unittest.TestCase):
    def test_valid_candidate_with_unknown_speaker(self):
        value = candidate().validate(
            recording_duration_ms=60_000,
            segment_start_ms=1_000,
            segment_end_ms=2_000,
        )
        self.assertIsNone(value.speaker_ref)

    def test_rejects_unknown_event_type(self):
        with self.assertRaisesRegex(ValueError, "unsupported event_type"):
            candidate(event_type="SALE_CONFIRMED").validate()

    def test_rejects_invalid_source_interval(self):
        with self.assertRaisesRegex(ValueError, "source interval"):
            candidate(source_start_ms=1900, source_end_ms=1900).validate()

    def test_rejects_interval_outside_recording(self):
        with self.assertRaisesRegex(ValueError, "recording duration"):
            candidate(source_end_ms=70_000).validate(recording_duration_ms=60_000)

    def test_rejects_interval_outside_transcript_segment(self):
        with self.assertRaisesRegex(ValueError, "transcript segment"):
            candidate(source_start_ms=900).validate(segment_start_ms=1000, segment_end_ms=2000)

    def test_rejects_confidence_out_of_range_or_non_finite(self):
        for score in (-0.1, 1.1, float("nan"), float("inf")):
            with self.subTest(score=score):
                with self.assertRaisesRegex(ValueError, "confidence"):
                    candidate(event_confidence=score).validate()

    def test_rejects_naive_created_timestamp(self):
        with self.assertRaisesRegex(ValueError, "explicit UTC offset"):
            candidate(created_at_utc="2026-12-01T10:00:00").validate()

    def test_confirmed_candidate_requires_reviewer_and_time(self):
        with self.assertRaisesRegex(ValueError, "reviewer_id"):
            candidate(review_status="HUMAN_CONFIRMED").validate()

    def test_candidate_cannot_claim_human_review(self):
        with self.assertRaisesRegex(ValueError, "must not contain reviewer"):
            candidate(reviewer_id="manager-1").validate()

    def test_rejects_empty_quote(self):
        with self.assertRaisesRegex(ValueError, "quote_raw"):
            candidate(quote_raw="  ").validate()

    def test_mapping_round_trip_and_unknown_field_rejection(self):
        original = candidate()
        restored = SpeechEventCandidate.from_mapping(original.to_mapping())
        self.assertEqual(original, restored)
        invalid = original.to_mapping()
        invalid["order_id"] = "not-allowed"
        with self.assertRaisesRegex(ValueError, "unexpected fields"):
            SpeechEventCandidate.from_mapping(invalid)

    def test_reviewed_candidate_round_trips(self):
        reviewed = candidate(
            review_status="HUMAN_CONFIRMED",
            reviewer_id="manager-1",
            reviewed_at_utc="2026-12-01T11:00:00+00:00",
        ).validate()
        self.assertEqual("HUMAN_CONFIRMED", reviewed.review_status)


if __name__ == "__main__":
    unittest.main()
