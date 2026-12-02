"""Independent Silero ONNX VAD gate and source-timeline interval helpers."""
from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Sequence

import numpy as np

SAMPLE_RATE = 16_000
FRAME_SAMPLES = 512
CONTEXT_SAMPLES = 64
FRAME_MS = FRAME_SAMPLES * 1000 / SAMPLE_RATE


def decode_audio_file(path: Path | str, ffmpeg_path: Path | str, sample_rate: int = SAMPLE_RATE) -> np.ndarray:
    """Decode an immutable source file to mono float32 PCM without writing a derivative."""
    command = [
        str(ffmpeg_path), "-nostdin", "-hide_banner", "-loglevel", "error",
        "-i", str(path), "-map", "0:a:0", "-vn", "-f", "f32le",
        "-ac", "1", "-ar", str(sample_rate), "pipe:1",
    ]
    completed = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=300)
    if completed.returncode:
        message = completed.stderr.decode("utf-8", errors="replace")[-2000:]
        raise RuntimeError(f"FFmpeg audio decode failed ({completed.returncode}): {message}")
    audio = np.frombuffer(completed.stdout, dtype="<f4").copy()
    if audio.size == 0:
        raise ValueError(f"No decoded audio samples: {path}")
    if not np.isfinite(audio).all():
        raise ValueError(f"Decoded audio contains non-finite samples: {path}")
    return audio


def _merge_labeled_frames(
    labels: Sequence[str],
    probabilities: Sequence[float],
    rms_dbfs: Sequence[float],
    source_duration_ms: int,
) -> list[dict]:
    intervals: list[dict] = []
    for index, kind in enumerate(labels):
        start_ms = min(source_duration_ms, int(round(index * FRAME_MS)))
        end_ms = min(source_duration_ms, int(round((index + 1) * FRAME_MS)))
        if end_ms <= start_ms:
            continue
        if intervals and intervals[-1]["kind"] == kind and intervals[-1]["end_ms"] == start_ms:
            current = intervals[-1]
            frame_count = current.pop("_frame_count") + 1
            current["mean_speech_probability"] = (
                current["mean_speech_probability"] * (frame_count - 1) + float(probabilities[index])
            ) / frame_count
            current["peak_rms_dbfs"] = max(current["peak_rms_dbfs"], float(rms_dbfs[index]))
            current["end_ms"] = end_ms
            current["_frame_count"] = frame_count
        else:
            intervals.append({
                "kind": kind,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "mean_speech_probability": float(probabilities[index]),
                "peak_rms_dbfs": float(rms_dbfs[index]),
                "_frame_count": 1,
            })
    for interval in intervals:
        interval.pop("_frame_count", None)
        interval["mean_speech_probability"] = round(interval["mean_speech_probability"], 5)
        interval["peak_rms_dbfs"] = round(interval["peak_rms_dbfs"], 2)
    return intervals


def classify_vad_frames(
    speech_probabilities: Sequence[float],
    rms_dbfs: Sequence[float],
    *,
    source_duration_ms: int,
    speech_threshold: float = 0.35,
    uncertain_threshold: float = 0.05,
    digital_silence_dbfs: float = -90.0,
    min_speech_duration_ms: int = 250,
) -> list[dict]:
    """Classify every VAD frame; short speech candidates become uncertain, never disappear."""
    if source_duration_ms < 0:
        raise ValueError("source_duration_ms must be non-negative")
    if len(speech_probabilities) != len(rms_dbfs):
        raise ValueError("speech probability and RMS frame counts must match")
    if not 0 <= uncertain_threshold < speech_threshold <= 1:
        raise ValueError("VAD thresholds must satisfy 0 <= uncertain < speech <= 1")
    if any(not math.isfinite(float(x)) or not 0 <= float(x) <= 1 for x in speech_probabilities):
        raise ValueError("speech probabilities must be finite values in [0, 1]")
    if any(not math.isfinite(float(x)) for x in rms_dbfs):
        raise ValueError("RMS values must be finite")

    labels: list[str] = []
    for probability, level in zip(speech_probabilities, rms_dbfs):
        probability = float(probability)
        level = float(level)
        if probability >= speech_threshold:
            labels.append("SPEECH")
        elif probability >= uncertain_threshold:
            labels.append("UNCERTAIN")
        elif level <= digital_silence_dbfs:
            labels.append("DIGITAL_SILENCE")
        else:
            labels.append("NOISE")

    intervals = _merge_labeled_frames(labels, speech_probabilities, rms_dbfs, source_duration_ms)
    for interval in intervals:
        if interval["kind"] == "SPEECH" and interval["end_ms"] - interval["start_ms"] < min_speech_duration_ms:
            interval["kind"] = "UNCERTAIN"
    # Re-merge adjacent intervals if short speech was conservatively reclassified.
    merged: list[dict] = []
    for interval in intervals:
        if merged and merged[-1]["kind"] == interval["kind"] and merged[-1]["end_ms"] == interval["start_ms"]:
            previous = merged[-1]
            left_duration = previous["end_ms"] - previous["start_ms"]
            right_duration = interval["end_ms"] - interval["start_ms"]
            total = left_duration + right_duration
            previous["mean_speech_probability"] = round(
                (previous["mean_speech_probability"] * left_duration
                 + interval["mean_speech_probability"] * right_duration) / total, 5
            )
            previous["peak_rms_dbfs"] = max(previous["peak_rms_dbfs"], interval["peak_rms_dbfs"])
            previous["end_ms"] = interval["end_ms"]
        else:
            merged.append(dict(interval))
    return merged


def build_asr_windows(
    intervals: Sequence[dict],
    *,
    merge_gap_ms: int = 500,
    context_pad_ms: int = 0,
    min_window_ms: int = 0,
    source_duration_ms: int | None = None,
) -> list[dict]:
    """Build bounded source-relative ASR windows; uncertain candidates get context, noise/silence do not."""
    if min(merge_gap_ms, context_pad_ms, min_window_ms) < 0:
        raise ValueError("window durations must be non-negative")
    inferred_duration = max((int(x["end_ms"]) for x in intervals), default=0)
    duration_ms = inferred_duration if source_duration_ms is None else int(source_duration_ms)
    if duration_ms < inferred_duration or duration_ms < 0:
        raise ValueError("source_duration_ms must cover every VAD interval")
    candidates = sorted(
        (item for item in intervals if item.get("kind") in {"SPEECH", "UNCERTAIN"}),
        key=lambda item: (int(item["start_ms"]), int(item["end_ms"])),
    )
    raw_windows: list[dict] = []
    for item in candidates:
        start_ms, end_ms = int(item["start_ms"]), int(item["end_ms"])
        if start_ms < 0 or end_ms <= start_ms or end_ms > duration_ms:
            raise ValueError(f"Invalid VAD interval: {item}")
        uncertain = item["kind"] == "UNCERTAIN"
        if raw_windows and start_ms - raw_windows[-1]["end_ms"] <= merge_gap_ms:
            raw_windows[-1]["end_ms"] = max(raw_windows[-1]["end_ms"], end_ms)
            raw_windows[-1]["contains_uncertain"] |= uncertain
            raw_windows[-1]["kind"] = "UNCERTAIN" if raw_windows[-1]["contains_uncertain"] else "SPEECH"
        else:
            raw_windows.append({
                "start_ms": start_ms, "end_ms": end_ms,
                "kind": "UNCERTAIN" if uncertain else "SPEECH",
                "contains_uncertain": uncertain,
            })

    padded: list[dict] = []
    for item in raw_windows:
        start_ms = max(0, item["start_ms"] - context_pad_ms)
        end_ms = min(duration_ms, item["end_ms"] + context_pad_ms)
        target_ms = min(min_window_ms, duration_ms)
        if end_ms - start_ms < target_ms:
            center = (start_ms + end_ms) / 2
            start_ms = max(0, int(round(center - target_ms / 2)))
            end_ms = min(duration_ms, start_ms + target_ms)
            start_ms = max(0, end_ms - target_ms)
        current = {**item, "start_ms": start_ms, "end_ms": end_ms}
        if padded and current["start_ms"] <= padded[-1]["end_ms"]:
            previous = padded[-1]
            previous["end_ms"] = max(previous["end_ms"], current["end_ms"])
            previous["contains_uncertain"] |= current["contains_uncertain"]
            previous["kind"] = "UNCERTAIN" if previous["contains_uncertain"] else "SPEECH"
        else:
            padded.append(current)
    return padded


def probe_container_creation_time(path: Path | str, ffprobe_path: Path | str) -> str | None:
    """Read embedded MP4 creation_time; absent or unreadable metadata is non-fatal."""
    try:
        completed = subprocess.run(
            [str(ffprobe_path), "-v", "quiet",
             "-show_entries", "format_tags=creation_time:stream_tags=creation_time",
             "-of", "json", str(path)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", timeout=30,
        )
        if completed.returncode:
            return None
        payload = json.loads(completed.stdout or "{}")
        tags = (payload.get("format") or {}).get("tags") or {}
        value = tags.get("creation_time")
        if value:
            return str(value)
        for stream in payload.get("streams") or []:
            value = (stream.get("tags") or {}).get("creation_time")
            if value:
                return str(value)
    except (OSError, subprocess.SubprocessError, ValueError, json.JSONDecodeError):
        return None
    return None


class SileroOnnxVAD:
    """Standalone Silero ONNX inference; deliberately independent of any ASR package."""

    def __init__(self, model_path: Path | str):
        model_path = Path(model_path)
        if not model_path.is_file():
            raise FileNotFoundError(f"Silero VAD ONNX model not found: {model_path}")
        try:
            import onnxruntime
        except ImportError as exc:
            raise RuntimeError("Independent VAD requires onnxruntime") from exc
        options = onnxruntime.SessionOptions()
        options.inter_op_num_threads = 1
        options.intra_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        options.log_severity_level = 4
        self.session = onnxruntime.InferenceSession(
            str(model_path), providers=["CPUExecutionProvider"], sess_options=options
        )

    def analyze(self, audio: np.ndarray, *, sample_rate: int = SAMPLE_RATE) -> list[dict]:
        if sample_rate != SAMPLE_RATE:
            raise ValueError(f"Silero VAD expects {SAMPLE_RATE} Hz audio")
        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if audio.size == 0 or not np.isfinite(audio).all():
            raise ValueError("Audio must contain finite samples")
        frame_count = int(math.ceil(audio.size / FRAME_SAMPLES))
        padded = np.pad(audio, (0, frame_count * FRAME_SAMPLES - audio.size))
        frames = padded.reshape(frame_count, FRAME_SAMPLES)
        context = frames[:, -CONTEXT_SAMPLES:].copy()
        context[-1] = 0
        context = np.roll(context, 1, axis=0)
        model_input = np.concatenate((context, frames), axis=1).astype(np.float32, copy=False)

        hidden = np.zeros((1, 1, 128), dtype=np.float32)
        cell = np.zeros((1, 1, 128), dtype=np.float32)
        outputs = []
        for offset in range(0, frame_count, 10_000):
            output, hidden, cell = self.session.run(
                None,
                {"input": model_input[offset:offset + 10_000], "h": hidden, "c": cell},
            )
            outputs.append(np.asarray(output, dtype=np.float32).reshape(-1))
        probabilities = np.concatenate(outputs).tolist()

        rms = np.sqrt(np.mean(np.square(frames, dtype=np.float32), axis=1))
        rms_dbfs = (20.0 * np.log10(np.maximum(rms, 1e-10))).tolist()
        duration_ms = int(round(audio.size * 1000 / sample_rate))
        return classify_vad_frames(
            probabilities, rms_dbfs, source_duration_ms=duration_ms
        )
