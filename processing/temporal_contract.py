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
