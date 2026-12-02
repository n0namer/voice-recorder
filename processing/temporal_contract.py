"""Capture-time parsing and canonical source-relative timeline helpers."""
from __future__ import annotations
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_CANONICAL = re.compile(
    r"^rec_mid(?P<device>(?:[A-Za-z0-9]{4}|[A-Za-z0-9]{6}))_dt(?P<date>\d{8})_"
    r"tm(?P<time>\d{6})(?P<offset>[+-]\d{4})_ms(?P<millis>\d{3})_"
    r"utc(?P<epoch>\d{10})_seq(?P<sequence>\d{8})\.m4a$", re.IGNORECASE)
_WDA_CURRENT = re.compile(
    r"^rec_mid(?P<device>(?:[A-Za-z0-9]{4}|[A-Za-z0-9]{6}))_tm(?P<date>\d{8})T"
    r"(?P<time>\d{6})(?P<offset>[+-]\d{4})_utc(?P<epoch>\d{10})_"
    r"seq(?P<sequence>\d{8})\.m4a$", re.IGNORECASE)
_WDA_LOCAL = re.compile(
    r"^rec_mid(?P<device>(?:[A-Za-z0-9]{4}|[A-Za-z0-9]{6}))_dt(?P<date>\d{8})_"
    r"tm(?P<time>\d{6})_ms(?P<millis>\d{3})_seq(?P<sequence>\d{8})\.m4a$",
    re.IGNORECASE)
_LEGACY = re.compile(
    r"^rec_(?P<date>\d{8})_(?P<time>\d{6})_(?P<millis>\d{3})_(?P<tail>[^.]+)\.m4a$",
    re.IGNORECASE)

def capture_time_from_filename(file_name: str) -> dict[str, Any]:
    """Parse Android segment-start fields. Never infer timezone for legacy names."""
    name = Path(file_name).name
    match = _CANONICAL.fullmatch(name)
    if match:
        data = match.groupdict()
        offset = data["offset"]
        raw_iso = (f'{data["date"][:4]}-{data["date"][4:6]}-{data["date"][6:]}T'
                   f'{data["time"][:2]}:{data["time"][2:4]}:{data["time"][4:]}'
                   f'.{data["millis"]}{offset[:3]}:{offset[3:]}')
        started = datetime.fromisoformat(raw_iso).astimezone(timezone.utc)
        epoch_ms = int(round(started.timestamp() * 1000))
        encoded_epoch_ms = int(data["epoch"]) * 1000
        if abs((epoch_ms // 1000) - int(data["epoch"])) > 0:
            raise ValueError(f"Android filename time fields disagree: tm/ms={epoch_ms}, utc={encoded_epoch_ms}")
        return {
            "recording_started_at_utc": started.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "capture_start_epoch_ms": epoch_ms,
            "capture_time_basis": "ANDROID_FILENAME_TM_MS_WITH_UTC_CROSSCHECK",
            "capture_time_quality": "DEVICE_RECORDED",
            "capture_time_raw": {"filename": name, "dt": data["date"], "tm": data["time"] + offset,
                                 "ms": data["millis"], "utc": data["epoch"], "seq": data["sequence"],
                                 "mid": data["device"]},
            "capture_device_short_id": data["device"].upper(),
            "segment_sequence": int(data["sequence"]),
            "timezone_offset": offset,
        }
    wda_current = _WDA_CURRENT.fullmatch(name)
    if wda_current:
        data = wda_current.groupdict()
        offset = data["offset"]
        raw_iso = (f'{data["date"][:4]}-{data["date"][4:6]}-{data["date"][6:]}T'
                   f'{data["time"][:2]}:{data["time"][2:4]}:{data["time"][4:]}'
                   f'{offset[:3]}:{offset[3:]}')
        started = datetime.fromisoformat(raw_iso).astimezone(timezone.utc)
        epoch_ms = int(round(started.timestamp() * 1000))
        if epoch_ms // 1000 != int(data["epoch"]):
            raise ValueError(f"Android WDA filename time fields disagree: tm={epoch_ms}, utc={data['epoch']}")
        return {
            "recording_started_at_utc": started.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "capture_start_epoch_ms": epoch_ms,
            "capture_time_basis": "ANDROID_WDA_TM_WITH_UTC_CROSSCHECK",
            "capture_time_quality": "DEVICE_RECORDED",
            "capture_time_raw": {"filename": name, "tm": data["date"] + "T" + data["time"] + offset,
                                 "utc": data["epoch"], "seq": data["sequence"], "mid": data["device"]},
            "capture_device_short_id": data["device"].upper(),
            "segment_sequence": int(data["sequence"]),
            "timezone_offset": offset,
        }
    wda_local = _WDA_LOCAL.fullmatch(name)
    if wda_local:
        data = wda_local.groupdict()
        local_wall_time = (f'{data["date"]}T{data["time"]}.{data["millis"]}')
        return {
            "recording_started_at_utc": None, "capture_start_epoch_ms": None,
            "capture_time_basis": "ANDROID_FILENAME_LOCAL_UNVERIFIED",
            "capture_time_quality": "UNKNOWN",
            "capture_time_raw": {"filename": name, "local_wall_time": local_wall_time,
                                 "mid": data["device"], "seq": data["sequence"]},
            "capture_device_short_id": data["device"].upper(),
            "segment_sequence": int(data["sequence"]),
            "timezone_offset": None,
        }
    legacy = _LEGACY.fullmatch(name)
    if legacy:
        data = legacy.groupdict()
        raw = f'{data["date"]}T{data["time"]}.{data["millis"]}'
        return {
            "recording_started_at_utc": None, "capture_start_epoch_ms": None,
            "capture_time_basis": "LEGACY_FILENAME_LOCAL_UNVERIFIED",
            "capture_time_quality": "UNKNOWN",
            "capture_time_raw": {"filename": name, "local_wall_time": raw},
            "capture_device_short_id": None, "segment_sequence": None, "timezone_offset": None,
        }
    return {
        "recording_started_at_utc": None, "capture_start_epoch_ms": None,
        "capture_time_basis": "UNKNOWN", "capture_time_quality": "UNKNOWN",
        "capture_time_raw": {"filename": name}, "capture_device_short_id": None,
        "segment_sequence": None, "timezone_offset": None,
    }

def seconds_to_source_ms(seconds: float) -> int:
    return int(round(float(seconds) * 1000))

def source_offsets_from_crop(crop_start_ms: int, local_start_seconds: float, local_end_seconds: float) -> tuple[int, int]:
    """Restore crop-relative ASR times to the original M4A timeline."""
    if int(crop_start_ms) < 0:
        raise ValueError("crop_start_ms must be non-negative")
    start_ms = int(crop_start_ms) + seconds_to_source_ms(local_start_seconds)
    end_ms = int(crop_start_ms) + seconds_to_source_ms(local_end_seconds)
    if start_ms < int(crop_start_ms) or end_ms <= start_ms:
        raise ValueError(f"Invalid crop-relative interval: {local_start_seconds}-{local_end_seconds}")
    return start_ms, end_ms

def event_time_from_source_offset(recording_started_at_utc: str | None, source_offset_ms: int) -> str | None:
    """Map an original-source offset to UTC; never infer UTC for legacy recordings."""
    if recording_started_at_utc is None:
        return None
    from datetime import timedelta
    raw = str(recording_started_at_utc)
    started = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if started.tzinfo is None:
        raise ValueError("recording_started_at_utc must be timezone-aware")
    event_time = started.astimezone(timezone.utc) + timedelta(milliseconds=int(source_offset_ms))
    return event_time.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def apply_container_creation_time(
    capture_time: dict,
    container_creation_time_utc: str | None,
    source_duration_ms: int,
) -> dict:
    """Use MP4 creation_time as end-of-recording metadata; derive UTC start by subtracting duration."""
    from datetime import timedelta

    result = dict(capture_time)
    result["container_creation_time_utc"] = None
    result["capture_time_conflict"] = False
    if not container_creation_time_utc:
        return result
    if int(source_duration_ms) < 0:
        raise ValueError("source_duration_ms must be non-negative")
    raw = str(container_creation_time_utc)
    created = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if created.tzinfo is None:
        raise ValueError("container creation_time must be timezone-aware")
    created = created.astimezone(timezone.utc)
    derived_start = created - timedelta(milliseconds=int(source_duration_ms))
    created_iso = created.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    derived_iso = derived_start.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    result["container_creation_time_utc"] = created_iso

    explicit_start = result.get("recording_started_at_utc")
    if explicit_start:
        explicit = datetime.fromisoformat(str(explicit_start).replace("Z", "+00:00"))
        if explicit.tzinfo is None:
            raise ValueError("recording_started_at_utc must be timezone-aware")
        delta_ms = int(round((derived_start - explicit.astimezone(timezone.utc)).total_seconds() * 1000))
        result["container_start_crosscheck_delta_ms"] = delta_ms
        result["capture_time_conflict"] = abs(delta_ms) > 1500
        result.setdefault("capture_time_uncertainty_ms", 0)
    else:
        result["recording_started_at_utc"] = derived_iso
        result["capture_start_epoch_ms"] = int(round(derived_start.timestamp() * 1000))
        result["capture_time_basis"] = "M4A_CREATION_TIME_MINUS_DURATION"
        result["capture_time_quality"] = "DERIVED_FROM_CONTAINER_END_TIME"
        result["capture_time_uncertainty_ms"] = 1000
        raw_fields = dict(result.get("capture_time_raw") or {})
        raw_fields["container_creation_time_utc"] = created_iso
        raw_fields["source_duration_ms"] = int(source_duration_ms)
        result["capture_time_raw"] = raw_fields
    return result


def enrich_vad_interval_times(
    intervals: list[dict],
    recording_started_at_utc: str | None,
    timezone_offset: str | None,
) -> list[dict]:
    """Add absolute UTC/local boundaries while retaining canonical source-relative offsets.

    UTC is emitted only when the recording start is timezone-aware. Local ISO timestamps
    additionally require the explicit numeric offset recorded by Android; no machine-local
    timezone or filesystem timestamp is ever consulted.
    """
    from datetime import timedelta, timezone
    import re

    local_tz = None
    if timezone_offset:
        match = re.fullmatch(r"([+-])(\d{2})(\d{2})", str(timezone_offset))
        if not match:
            raise ValueError(f"Invalid explicit timezone offset: {timezone_offset}")
        hours, minutes = int(match.group(2)), int(match.group(3))
        if hours > 23 or minutes > 59:
            raise ValueError(f"Invalid explicit timezone offset: {timezone_offset}")
        delta = timedelta(hours=hours, minutes=minutes)
        if match.group(1) == "-":
            delta = -delta
        local_tz = timezone(delta)

    started = None
    if recording_started_at_utc is not None:
        started = datetime.fromisoformat(str(recording_started_at_utc).replace("Z", "+00:00"))
        if started.tzinfo is None:
            raise ValueError("recording_started_at_utc must be timezone-aware")
        started = started.astimezone(timezone.utc)

    enriched = []
    for interval in intervals:
        item = dict(interval)
        start_ms, end_ms = int(item["start_ms"]), int(item["end_ms"])
        if start_ms < 0 or end_ms <= start_ms:
            raise ValueError(f"Invalid VAD interval bounds: {item}")
        start_utc = event_time_from_source_offset(recording_started_at_utc, start_ms)
        end_utc = event_time_from_source_offset(recording_started_at_utc, end_ms)
        item["start_time_utc"] = start_utc
        item["end_time_utc"] = end_utc
        item["start_local"] = None
        item["end_local"] = None
        if started is not None and local_tz is not None:
            item["start_local"] = (started + timedelta(milliseconds=start_ms)).astimezone(local_tz).isoformat(timespec="milliseconds")
            item["end_local"] = (started + timedelta(milliseconds=end_ms)).astimezone(local_tz).isoformat(timespec="milliseconds")
        enriched.append(item)
    return enriched
