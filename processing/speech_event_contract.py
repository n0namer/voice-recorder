"""Validated, evidence-linked speech event candidate contract (taxonomy v0.1)."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import math
from typing import Any, Mapping
from uuid import UUID


TAXONOMY_VERSION = "stargrad-speech-events/0.1"

EVENT_TYPES = frozenset({
    "GUEST_GREETING",
    "NEED_DISCOVERY",
    "MENU_RECOMMENDATION",
    "UPSELL_OFFER",
    "PROMOTION_MENTION",
    "GUEST_QUESTION",
    "OBJECTION_OR_DECLINE",
    "OBJECTION_RESPONSE",
    "COMPLAINT_SIGNAL",
    "SERVICE_RECOVERY",
    "SERVICE_CLOSING",
    "UNCLEAR",
})

REVIEW_STATUSES = frozenset({
    "CANDIDATE",
    "HUMAN_CONFIRMED",
    "HUMAN_REJECTED",
    "UNRESOLVED",
    "NOT_APPLICABLE",
})

_FIELDS = frozenset({
    "event_candidate_id",
    "recording_id",
    "asr_run_id",
    "transcript_segment_id",
    "source_start_ms",
    "source_end_ms",
    "event_type",
    "quote_raw",
    "speaker_ref",
    "asr_confidence",
    "event_confidence",
    "classifier_id",
    "classifier_version",
    "taxonomy_version",
    "review_status",
    "reviewer_id",
    "reviewed_at_utc",
    "created_at_utc",
})


def _required_text(name: str, value: Any) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _confidence(name: str, value: Any, *, optional: bool = False) -> None:
    if value is None and optional:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a number in [0, 1]")
    if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 1.0:
        raise ValueError(f"{name} must be a finite number in [0, 1]")


def _utc_timestamp(name: str, value: Any, *, optional: bool = False) -> None:
    if value is None and optional:
        return
    _required_text(name, value)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{name} must be an ISO-8601 UTC timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"{name} must include an explicit UTC offset")


@dataclass(frozen=True)
class SpeechEventCandidate:
    event_candidate_id: str
    recording_id: str
    asr_run_id: str
    transcript_segment_id: str
    source_start_ms: int
    source_end_ms: int
    event_type: str
    quote_raw: str
    speaker_ref: str | None
    asr_confidence: float | None
    event_confidence: float
    classifier_id: str
    classifier_version: str
    taxonomy_version: str
    review_status: str
    reviewer_id: str | None
    reviewed_at_utc: str | None
    created_at_utc: str

    def validate(
        self,
        *,
        recording_duration_ms: int | None = None,
        segment_start_ms: int | None = None,
        segment_end_ms: int | None = None,
    ) -> "SpeechEventCandidate":
        try:
            UUID(self.event_candidate_id)
        except (ValueError, TypeError, AttributeError) as exc:
            raise ValueError("event_candidate_id must be a UUID") from exc

        for name in (
            "recording_id", "asr_run_id", "transcript_segment_id",
            "event_type", "quote_raw", "classifier_id",
            "classifier_version", "taxonomy_version", "review_status",
        ):
            _required_text(name, getattr(self, name))

        if self.event_type not in EVENT_TYPES:
            raise ValueError(f"unsupported event_type: {self.event_type}")
        if self.review_status not in REVIEW_STATUSES:
            raise ValueError(f"unsupported review_status: {self.review_status}")
        if self.speaker_ref is not None:
            _required_text("speaker_ref", self.speaker_ref)
        _confidence("event_confidence", self.event_confidence)
        _confidence("asr_confidence", self.asr_confidence, optional=True)
        _utc_timestamp("created_at_utc", self.created_at_utc)

        if type(self.source_start_ms) is not int or type(self.source_end_ms) is not int:
            raise ValueError("source offsets must be integers")
        if self.source_start_ms < 0 or self.source_end_ms <= self.source_start_ms:
            raise ValueError("source interval must satisfy 0 <= start < end")
        if recording_duration_ms is not None:
            if type(recording_duration_ms) is not int or recording_duration_ms < 0:
                raise ValueError("recording_duration_ms must be a non-negative integer")
            if self.source_end_ms > recording_duration_ms:
                raise ValueError("event interval exceeds recording duration")
        if segment_start_ms is not None and self.source_start_ms < segment_start_ms:
            raise ValueError("event starts before its transcript segment")
        if segment_end_ms is not None and self.source_end_ms > segment_end_ms:
            raise ValueError("event ends after its transcript segment")
        if (segment_start_ms is None) != (segment_end_ms is None):
            raise ValueError("segment_start_ms and segment_end_ms must be supplied together")
        if segment_start_ms is not None and segment_end_ms <= segment_start_ms:
            raise ValueError("transcript segment interval is invalid")

        if self.review_status == "CANDIDATE":
            if self.reviewer_id is not None or self.reviewed_at_utc is not None:
                raise ValueError("CANDIDATE must not contain reviewer fields")
        else:
            _required_text("reviewer_id", self.reviewer_id)
            _utc_timestamp("reviewed_at_utc", self.reviewed_at_utc)

        return self

    def to_mapping(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "SpeechEventCandidate":
        if not isinstance(value, Mapping):
            raise ValueError("candidate must be a mapping")
        extra = set(value) - _FIELDS
        if extra:
            raise ValueError(f"unexpected fields: {', '.join(sorted(extra))}")
        missing = _FIELDS - set(value)
        if missing:
            raise ValueError(f"missing fields: {', '.join(sorted(missing))}")
        candidate = cls(**dict(value))
        return candidate.validate()
