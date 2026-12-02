from __future__ import annotations
import argparse, csv, hashlib, json, logging, math, os, shutil, subprocess, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
from temporal_contract import capture_time_from_filename, source_offsets_from_crop, event_time_from_source_offset, apply_container_creation_time, enrich_vad_interval_times
from vad_gate import decode_audio_file, build_asr_windows, SileroOnnxVAD, probe_container_creation_time

ROOT = Path(r"C:\StargradVoiceData")
REPO = Path(r"C:\Users\USER\Documents\DEV\Stargrad\voice-recorder")
FFMPEG = r"C:\Users\USER\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-essentials_build\bin\ffmpeg.EXE"
FFPROBE = str(Path(FFMPEG).with_name("ffprobe.EXE"))

def setup_cuda_dlls():
    sp = ROOT / ".venv" / "Lib" / "site-packages" / "nvidia"
    handles = []
    for p in (sp / "cublas" / "bin", sp / "cudnn" / "bin", sp / "cuda_nvrtc" / "bin"):
        if p.exists():
            handles.append(os.add_dll_directory(str(p)))
            os.environ["PATH"] = str(p) + os.pathsep + os.environ.get("PATH", "")
    return handles

def atomic_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)

def load_report():
    p = ROOT / "quality" / "audio_quality_report.json"
    return json.loads(p.read_text(encoding="utf-8-sig"))


def summarize_language_observations(observations):
    """Choose the dominant language across VAD windows, not the first/noisiest crop."""
    if not observations:
        return None, 0.0
    speech = [
        (info, window) for info, window in observations
        if window.get("kind") == "SPEECH" and not window.get("contains_uncertain")
    ]
    pool = speech or observations
    scores = {}
    for info, window in pool:
        language = getattr(info, "language", None) or "unknown"
        probability = max(0.0, min(1.0, float(getattr(info, "language_probability", 0.0))))
        duration = max(1, int(window.get("end_ms", 0)) - int(window.get("start_ms", 0)))
        scores[language] = scores.get(language, 0.0) + duration * max(probability, 0.01)
    chosen = max(scores, key=scores.get)
    chosen_observations = [
        (info, window) for info, window in pool
        if (getattr(info, "language", None) or "unknown") == chosen
    ]
    total_duration = sum(
        max(1, int(window.get("end_ms", 0)) - int(window.get("start_ms", 0)))
        for _, window in chosen_observations
    )
    probability = sum(
        max(0.0, min(1.0, float(getattr(info, "language_probability", 0.0))))
        * max(1, int(window.get("end_ms", 0)) - int(window.get("start_ms", 0)))
        for info, window in chosen_observations
    ) / total_duration
    return chosen, round(probability, 4)



def match_vad_window(segment_start_ms, segment_end_ms, asr_windows, tolerance_ms=30):
    """Match a batch segment to the VAD window with maximum temporal overlap."""
    start = float(segment_start_ms)
    end = float(segment_end_ms)
    if end <= start:
        return None
    candidates = []
    for index, window in enumerate(asr_windows, 1):
        ws = int(window["start_ms"])
        we = int(window["end_ms"])
        overlap = max(0.0, min(end, we) - max(start, ws))
        if overlap > 0:
            center_distance = abs((start + end) / 2 - (ws + we) / 2)
            candidates.append((overlap, -center_distance, index))
        elif start >= ws - tolerance_ms and end <= we + tolerance_ms:
            candidates.append((0.0, -abs((start + end) / 2 - (ws + we) / 2), index))
    return max(candidates)[2] if candidates else None



def _normalize_asr_token(value):
    return "".join(ch.casefold() for ch in str(value or "") if ch.isalnum())


def segment_requires_retry(segment):
    """Reject timestamp pathologies and obvious decoder repetition loops."""
    words = list(getattr(segment, "words", None) or [])
    if not words:
        return "MISSING_WORD_TIMESTAMPS"
    segment_start = getattr(segment, "start", None)
    segment_end = getattr(segment, "end", None)
    if (segment_start is None or segment_end is None
            or not math.isfinite(float(segment_start))
            or not math.isfinite(float(segment_end))
            or float(segment_end) <= float(segment_start)):
        return "INVALID_SEGMENT_INTERVAL"
    normalized = [_normalize_asr_token(getattr(word, "word", "")) for word in words]
    for word in words:
        start = getattr(word, "start", None)
        end = getattr(word, "end", None)
        if (start is None or end is None
                or not math.isfinite(float(start))
                or not math.isfinite(float(end))
                or float(end) <= float(start)
                or float(start) < float(segment_start) - 0.05
                or float(end) > float(segment_end) + 0.05):
            return "INVALID_WORD_INTERVAL"
    run = 1
    for previous, current in zip(normalized, normalized[1:]):
        if current and current == previous:
            run += 1
            if run >= 6:
                return "REPETITION_LOOP"
        else:
            run = 1
    meaningful = [token for token in normalized if token]
    if len(meaningful) >= 12:
        counts = {}
        for token in meaningful:
            counts[token] = counts.get(token, 0) + 1
        if max(counts.values(), default=0) / len(meaningful) >= 0.4:
            return "REPETITION_LOOP"
    return None


def retry_vad_window(model, audio, window, language):
    """Retry a suspect VAD window with bounded decode strategies and validate each result."""
    start_ms = int(window["start_ms"])
    end_ms = int(window["end_ms"])
    crop = audio[int(start_ms * 16):int(end_ms * 16)]
    if crop.size == 0:
        raise ValueError(f"Empty retry crop {start_ms}-{end_ms} ms")

    strategies = (
        {"beam_size": 5, "best_of": 5, "temperature": 0.0,
         "repetition_penalty": 1.05, "no_repeat_ngram_size": 0,
         "compression_ratio_threshold": 2.4},
        {"beam_size": 1, "best_of": 1, "temperature": 0.0,
         "repetition_penalty": 1.2, "no_repeat_ngram_size": 3,
         "compression_ratio_threshold": 2.0},
    )
    last_entries, last_info, last_issue = [], None, "NO_RETRY_RESULT"
    for attempt, strategy in enumerate(strategies, 1):
        segments, info = model.transcribe(
            crop,
            task="transcribe",
            language=language,
            condition_on_previous_text=False,
            word_timestamps=True,
            vad_filter=False,
            **strategy,
        )
        current = list(segments)
        issues = [segment_requires_retry(segment) for segment in current]
        issues = [issue for issue in issues if issue]
        last_entries = [(segment, start_ms, None) for segment in current]
        last_info = info
        last_issue = ",".join(sorted(set(issues))) if issues else None
        if current and not last_issue:
            return last_entries, last_info, {
                "attempts": attempt, "quality": "PASS", "issue": None,
            }
        if not current:
            last_issue = "RETRY_RETURNED_NO_SEGMENTS"
    return last_entries, last_info, {
        "attempts": len(strategies), "quality": "UNRESOLVED", "issue": last_issue,
    }


def forced_align_segment_words(model, audio, text, segment_start_ms, segment_end_ms,
                                source_duration_ms, language):
    """Align recognized text, retrying zero-duration tokens in local audio context."""
    from faster_whisper.tokenizer import Tokenizer
    from faster_whisper.transcribe import merge_punctuations

    if not text or segment_end_ms <= segment_start_ms:
        return None
    pad_ms = 500
    crop_start_ms = max(0, int(segment_start_ms) - pad_ms)
    crop_end_ms = min(int(source_duration_ms), int(segment_end_ms) + pad_ms)
    crop = audio[int(crop_start_ms * 16):int(crop_end_ms * 16)]
    if crop.size == 0:
        return None

    tokenizer = Tokenizer(
        model.hf_tokenizer,
        model.model.is_multilingual,
        task="transcribe",
        language=language,
    )
    tokens = [token for token in tokenizer.encode(text) if token < tokenizer.eot]
    if not tokens:
        return None
    word_texts, word_token_groups = tokenizer.split_to_word_tokens(tokens)
    features = model.feature_extractor(crop)
    encoder_output = model.encode(features)

    candidates = []
    for width in (1, 3, 5, 7):
        aligned = model.find_alignment(
            tokenizer, [tokens], encoder_output, features.shape[-1] - 1,
            median_filter_width=width,
        )[0]
        if len(aligned) != len(word_texts):
            continue
        zero_count = sum(float(item["end"]) <= float(item["start"]) for item in aligned)
        candidates.append((zero_count, width != 3, width, aligned))
    if not candidates:
        return None
    aligned = min(candidates, key=lambda item: (item[0], item[1], item[2]))[3]

    # Re-align each zero-duration word with a smaller token group and a local
    # audio crop. This often resolves token collisions in otherwise good speech.
    zero_indexes = [
        index for index, item in enumerate(aligned)
        if float(item["end"]) <= float(item["start"])
    ]
    for index in zero_indexes:
        left_index = max(0, index - 2)
        right_index = min(len(aligned), index + 3)
        left = float(aligned[left_index]["start"])
        right = float(aligned[right_index - 1]["end"])
        center = (float(aligned[index]["start"]) + float(aligned[index]["end"])) / 2
        if right <= left:
            left = max(0.0, center - 1.2)
            right = min(len(crop) / 16000.0, center + 1.2)
        else:
            left = max(0.0, left - 0.35)
            right = min(len(crop) / 16000.0, right + 0.35)
        if right <= left:
            continue
        sub_start_ms = crop_start_ms + int(round(left * 1000))
        sub_end_ms = crop_start_ms + int(round(right * 1000))
        sub_crop = audio[int(sub_start_ms * 16):int(sub_end_ms * 16)]
        sub_tokens = [
            token for group in word_token_groups[left_index:right_index]
            for token in group
        ]
        if sub_crop.size == 0 or not sub_tokens:
            continue
        sub_features = model.feature_extractor(sub_crop)
        sub_encoder = model.encode(sub_features)
        for width in (1, 3, 5):
            local = model.find_alignment(
                tokenizer, [sub_tokens], sub_encoder, sub_features.shape[-1] - 1,
                median_filter_width=width,
            )[0]
            target_index = index - left_index
            if (len(local) == right_index - left_index
                    and float(local[target_index]["end"]) > float(local[target_index]["start"])):
                aligned[index]["start"] = left + float(local[target_index]["start"])
                aligned[index]["end"] = left + float(local[target_index]["end"])
                aligned[index]["probability"] = local[target_index].get("probability", 0.0)
                break

        if float(aligned[index]["end"]) <= float(aligned[index]["start"]):
            center = float(aligned[index]["start"])
            for chunk_size in (1, 2, 3):
                if float(aligned[index]["end"]) > float(aligned[index]["start"]):
                    break
                left_index = max(0, index - chunk_size // 2)
                right_index = min(len(aligned), left_index + chunk_size)
                left_index = max(0, right_index - chunk_size)
                sub_tokens = [
                    token for group in word_token_groups[left_index:right_index]
                    for token in group
                ]
                target_index = index - left_index
                for radius in (0.4, 0.8, 1.2):
                    if float(aligned[index]["end"]) > float(aligned[index]["start"]):
                        break
                    sub_left = max(0.0, center - radius)
                    sub_right = min(len(crop) / 16000.0, center + radius)
                    sub_start_ms = crop_start_ms + int(round(sub_left * 1000))
                    sub_end_ms = crop_start_ms + int(round(sub_right * 1000))
                    sub_crop = audio[int(sub_start_ms * 16):int(sub_end_ms * 16)]
                    if sub_crop.size == 0 or not sub_tokens:
                        continue
                    sub_features = model.feature_extractor(sub_crop)
                    sub_encoder = model.encode(sub_features)
                    for width in (1, 3, 5, 7):
                        local = model.find_alignment(
                            tokenizer, [sub_tokens], sub_encoder,
                            sub_features.shape[-1] - 1, median_filter_width=width,
                        )[0]
                        if (len(local) == right_index - left_index
                                and float(local[target_index]["end"]) > float(local[target_index]["start"])):
                            aligned[index]["start"] = sub_left + float(local[target_index]["start"])
                            aligned[index]["end"] = sub_left + float(local[target_index]["end"])
                            aligned[index]["probability"] = local[target_index].get("probability", 0.0)
                            break

    merge_punctuations(aligned, "\"'“¿([{-", "\"'.。,，!！?？:：”)]}、")
    result = []
    for item in aligned:
        token = item.get("word", "")
        if not any(char.isalnum() for char in token):
            continue
        start_ms = crop_start_ms + int(round(float(item["start"]) * 1000))
        end_ms = crop_start_ms + int(round(float(item["end"]) * 1000))
        result.append({
            "word": token,
            "source_start_ms": start_ms,
            "source_end_ms": end_ms,
            "probability": float(item.get("probability", 0.0)),
        })
    return result or None


def capture_date_from_filename(file_name: str) -> str:
    """Return the source capture date encoded in a supported filename; never use download/FS time."""
    capture = capture_time_from_filename(file_name)
    raw = capture.get("capture_time_raw") or {}
    date = raw.get("dt")
    if not date:
        tm = raw.get("tm")
        if tm:
            date = str(tm)[:8]
    if not date:
        local = raw.get("local_wall_time")
        if local:
            digits = "".join(ch for ch in str(local) if ch.isdigit())
            date = digits[:8]
    if not date or len(str(date)) != 8 or not str(date).isdigit():
        raise ValueError(f"Capture date is unavailable in recording filename: {file_name}")
    value = str(date)
    try:
        datetime.strptime(value, "%Y%m%d")
    except ValueError as exc:
        raise ValueError(f"Invalid capture date in recording filename: {file_name}") from exc
    return f"{value[:4]}-{value[4:6]}-{value[6:8]}"


def capture_time_sort_key(row: dict):
    """Stable local-wall-clock sort key; UTC-capable formats are already cross-checked by the parser."""
    file_name = row["file"]
    capture = capture_time_from_filename(file_name)
    raw = capture.get("capture_time_raw") or {}
    local = raw.get("local_wall_time")
    if local:
        sortable = "".join(ch for ch in str(local) if ch.isdigit())
    elif raw.get("dt"):
        sortable = str(raw["dt"]) + "".join(ch for ch in str(raw.get("tm", "")) if ch.isdigit())[:6]
        sortable += str(raw.get("ms", "000"))
    elif raw.get("tm"):
        sortable = "".join(ch for ch in str(raw["tm"]) if ch.isdigit())[:14]
    else:
        sortable = ""
    sequence = capture.get("segment_sequence")
    if sequence is None:
        sequence = int(raw.get("seq", 0) or 0)
    return sortable, int(sequence), file_name


def sort_rows_by_capture_time(rows, *, newest_first: bool = True):
    """Sort by capture time from filename, not by download order or filesystem timestamps."""
    return sorted(rows, key=capture_time_sort_key, reverse=bool(newest_first))


def archive_previous_output(out_json: Path, out_txt: Path, stem: str) -> int:
    """Preserve the previous hypothesis before the compatibility 'latest' file is replaced."""
    versions = ROOT / "transcripts" / "versions" / stem
    versions.mkdir(parents=True, exist_ok=True)
    if out_json.exists() or out_txt.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        archive_id = f"{stamp}_{uuid.uuid4().hex[:8]}"
        if out_json.exists():
            shutil.copy2(out_json, versions / f"{archive_id}.json")
        if out_txt.exists():
            shutil.copy2(out_txt, versions / f"{archive_id}.txt")
    return len(list(versions.glob("*.json"))) + 1

def transcribe_one(model, row, args, logger, vad_detector=None, batch_pipeline=None):
    source = ROOT / "incoming" / row["file"]
    stem = source.stem
    out_json = ROOT / "transcripts" / "raw" / f"{stem}.json"
    out_txt = ROOT / "transcripts" / "raw" / f"{stem}.txt"
    sha = row.get("sha256")
    if not source.exists():
        raise FileNotFoundError(source)
    if sha:
        h = hashlib.sha256()
        with source.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        actual_sha = h.hexdigest()
        if actual_sha != sha:
            raise RuntimeError(f"Source SHA-256 mismatch: expected {sha}, got {actual_sha}")
    completed_statuses = {
        "ASR_COMPLETED", "REVIEW_REQUIRED", "VAD_NO_SPEECH",
        "TRANSCRIBED", "TRANSCRIBED_REVIEW", "NO_SIGNAL", "NO_SPEECH",
    }
    if out_json.exists() and not args.force:
        try:
            old = json.loads(out_json.read_text(encoding="utf-8"))
            if old.get("source_sha256") == sha and old.get("status") in completed_statuses:
                return {
                    "file": row["file"], "status": "SKIPPED_EXISTING",
                    "segments": len(old.get("segments", [])),
                    "duration_s": row.get("duration_s"),
                }
        except Exception:
            pass

    run_number = archive_previous_output(out_json, out_txt, stem)
    asr_run_id = str(uuid.uuid4())
    capture_time = capture_time_from_filename(row["file"])
    if vad_detector is None:
        vad_detector = SileroOnnxVAD(ROOT / "models" / "silero_vad_v6.onnx")

    started = time.time()
    requested_language = getattr(args, "language", "ru")
    language_mode = "auto" if requested_language == "auto" else "forced"
    inference_language = None if language_mode == "auto" else requested_language
    batch_size = int(getattr(args, "batch_size", 16))
    audio = decode_audio_file(source, FFMPEG)
    source_duration_ms = int(round(len(audio) * 1000 / 16_000))
    container_creation_time_utc = probe_container_creation_time(source, FFPROBE)
    capture_time = apply_container_creation_time(
        capture_time, container_creation_time_utc, source_duration_ms
    )
    if source_duration_ms <= 0:
        raise ValueError(f"Decoded source has no duration: {row['file']}")
    raw_vad_intervals = vad_detector.analyze(audio)
    asr_windows = build_asr_windows(
        raw_vad_intervals, merge_gap_ms=1500, context_pad_ms=250,
        min_window_ms=1000, source_duration_ms=source_duration_ms,
    )
    vad_intervals = enrich_vad_interval_times(
        raw_vad_intervals,
        capture_time.get("recording_started_at_utc"),
        capture_time.get("timezone_offset"),
    )

    result = {
        "schema_version": "1.3",
        "asr_run_id": asr_run_id,
        "asr_run_number": run_number,
        "recording_time_contract": "stargrad-speech-time-v1",
        "source_file": row["file"],
        "source_sha256": sha,
        "source_duration_s": source_duration_ms / 1000.0,
        "source_duration_ms": source_duration_ms,
        "source_sample_rate": 16_000,
        "source_channels": 1,
        "source_mean_volume_dbfs": row.get("mean_volume_db"),
        "source_peak_volume_dbfs": row.get("max_volume_db"),
        "source_start_ms": 0,
        "source_end_ms": source_duration_ms,
        **capture_time,
        "model": args.model,
        "vad_model": "Silero VAD v6 ONNX",
        "vad_engine": "onnxruntime",
        "language": requested_language if language_mode == "forced" else None,
        "language_mode": language_mode,
        "language_probability": None,
        "batch_size": batch_size if batch_pipeline is not None else None,
        "audio_variant": "original_source_vad_clips_in_memory" if batch_pipeline is not None else "original_source_crops_in_memory",
        "gain_db": 0.0,
        "status": None,
        "pipeline_status": None,
        "vad_intervals": vad_intervals,
        "speech_intervals": [x for x in vad_intervals if x["kind"] == "SPEECH"],
        "uncertain_intervals": [x for x in vad_intervals if x["kind"] == "UNCERTAIN"],
        "noise_intervals": [x for x in vad_intervals if x["kind"] == "NOISE"],
        "silence_intervals": [x for x in vad_intervals if x["kind"] == "DIGITAL_SILENCE"],
        "asr_windows": asr_windows,
        "segments": [],
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    if not asr_windows:
        kinds = {item["kind"] for item in vad_intervals}
        signal_class = (
            "DIGITAL_SILENCE" if kinds <= {"DIGITAL_SILENCE"} else
            "NOISE" if kinds <= {"NOISE", "DIGITAL_SILENCE"} else
            "NON_SPEECH"
        )
        result.update({
            "status": "VAD_NO_SPEECH",
            "pipeline_status": "VAD_NO_SPEECH",
            "signal_class": signal_class,
            "needs_review": bool(capture_time.get("capture_time_conflict")),
            "review_reasons": ["CAPTURE_TIME_CONFLICT"] if capture_time.get("capture_time_conflict") else [],
            "transcription_mode": "independent_vad_no_speech",
            "processing_seconds": round(time.time() - started, 2),
            "note": "No speech or uncertain intervals detected; ASR was not invoked.",
        })
        atomic_json(out_json, result)
        out_txt.write_text(f"[VAD_NO_SPEECH: {signal_class}]\n", encoding="utf-8")
        logger.info("VAD_NO_SPEECH %s class=%s", row["file"], signal_class)
        return {
            "file": row["file"], "status": "VAD_NO_SPEECH",
            "segments": 0, "duration_s": result["source_duration_s"],
            "signal_class": signal_class,
        }

    packed = []
    unmapped_words = []
    unmapped_segments = []
    language_observations = []
    transcript_parts = []
    inference_entries = []
    batch_info = None
    retried_window_indexes = set()
    retry_reasons = {}
    retry_quality = {}

    if batch_pipeline is not None:
        clip_timestamps = []
        for window in asr_windows:
            clip_start_ms = int(window["start_ms"])
            clip_end_ms = int(window["end_ms"])
            cursor_ms = clip_start_ms
            while cursor_ms < clip_end_ms:
                stop_ms = min(cursor_ms + 30_000, clip_end_ms)
                clip_timestamps.append({"start": round(cursor_ms / 1000.0, 3),
                                        "end": round(stop_ms / 1000.0, 3)})
                cursor_ms = stop_ms
        segments, batch_info = batch_pipeline.transcribe(
            audio,
            batch_size=batch_size,
            language=inference_language,
            beam_size=5,
            condition_on_previous_text=False,
            word_timestamps=True,
            without_timestamps=False,
            vad_filter=False,
            clip_timestamps=clip_timestamps,
        )
        batch_entries_by_window = {index: [] for index in range(1, len(asr_windows) + 1)}
        for segment in segments:
            matched_window_index = match_vad_window(
                segment.start * 1000, segment.end * 1000, asr_windows
            )
            if matched_window_index is None:
                unmapped_segments.append({
                    "raw_start_s": segment.start, "raw_end_s": segment.end,
                    "text": segment.text, "reason": "SEGMENT_OUTSIDE_VAD_WINDOW",
                })
                continue
            batch_entries_by_window[matched_window_index].append(
                (segment, 0, matched_window_index)
            )

        retry_language_observations = []
        for window_index, window in enumerate(asr_windows, 1):
            entries = batch_entries_by_window[window_index]
            reasons = [segment_requires_retry(entry[0]) for entry in entries]
            reasons = [reason for reason in reasons if reason]
            window_start = int(window["start_ms"])
            window_end = int(window["end_ms"])
            if any(
                entry[0].start * 1000 < window_start - 30
                or entry[0].end * 1000 > window_end + 30
                for entry in entries
            ):
                reasons.append("SEGMENT_CROSSES_VAD_WINDOW")
            if not entries:
                reasons.append("BATCH_RETURNED_NO_SEGMENTS")
            if reasons:
                retry_reason = ",".join(sorted(set(reasons)))
                logger.warning(
                    "BATCH_WINDOW_RETRY file=%s window=%d reason=%s",
                    row["file"], window_index, retry_reason,
                )
                try:
                    retried_entries, retry_info, retry_diagnostics = retry_vad_window(
                        model, audio, window, inference_language
                    )
                except Exception:
                    logger.exception(
                        "BATCH_WINDOW_RETRY_FAILED file=%s window=%d",
                        row["file"], window_index,
                    )
                    inference_entries.extend(entries)
                    retry_reasons[window_index] = retry_reason + ";RETRY_FAILED"
                    retry_quality[window_index] = {
                        "attempts": 0, "quality": "FAILED", "issue": "EXCEPTION",
                    }
                    continue
                if retried_entries:
                    inference_entries.extend(
                        (segment, crop_start_ms, window_index)
                        for segment, crop_start_ms, _ in retried_entries
                    )
                else:
                    # A failed retry must not erase the original batch hypothesis.
                    inference_entries.extend(entries)
                retried_window_indexes.add(window_index)
                retry_reasons[window_index] = retry_reason
                retry_quality[window_index] = retry_diagnostics
                retry_language_observations.append((retry_info, window))
            else:
                inference_entries.extend(entries)
        language_observations = [
            (batch_info, asr_windows[0])
        ] if batch_info is not None else []
        language_observations.extend(retry_language_observations)
    else:
        for window_index, window in enumerate(asr_windows, 1):
            crop_start_ms = int(window["start_ms"])
            crop_end_ms = int(window["end_ms"])
            sample_start = int(round(crop_start_ms * 16_000 / 1000))
            sample_end = int(round(crop_end_ms * 16_000 / 1000))
            crop_audio = audio[sample_start:sample_end]
            if crop_audio.size == 0:
                raise ValueError(f"Empty VAD crop {crop_start_ms}-{crop_end_ms} ms in {row['file']}")
            segments, info = model.transcribe(
                crop_audio,
                task="transcribe",
                language=inference_language,
                beam_size=5,
                condition_on_previous_text=False,
                word_timestamps=True,
                vad_filter=False,
            )
            language_observations.append((info, window))
            inference_entries.extend((segment, crop_start_ms, window_index) for segment in segments)

    for segment, crop_start_ms, window_index in inference_entries:
        window = asr_windows[window_index - 1]
        text = (segment.text or "").strip()
        try:
            segment_start_ms, segment_end_ms = source_offsets_from_crop(
                crop_start_ms, segment.start, segment.end
            )
        except ValueError:
            unmapped_segments.append({
                "raw_start_s": segment.start, "raw_end_s": segment.end,
                "text": text, "reason": "INVALID_SEGMENT_INTERVAL",
            })
            continue
        if -30 <= segment_start_ms < 0:
            segment_start_ms = 0
        if source_duration_ms < segment_end_ms <= source_duration_ms + 30:
            segment_end_ms = source_duration_ms
        if segment_start_ms < 0 or segment_end_ms <= segment_start_ms or segment_end_ms > source_duration_ms:
            unmapped_segments.append({
                "raw_start_s": segment.start, "raw_end_s": segment.end,
                "text": text, "reason": "SEGMENT_OUTSIDE_SOURCE",
            })
            continue
        native_words = []
        native_unmapped = []
        for word in (segment.words or []):
            if word.start is None or word.end is None:
                native_unmapped.append({
                    "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                    "vad_window_index": window_index, "reason": "MISSING_WORD_TIMESTAMP",
                })
                continue
            try:
                word_start_ms, word_end_ms = source_offsets_from_crop(
                    crop_start_ms, word.start, word.end
                )
            except (ValueError, TypeError):
                native_unmapped.append({
                    "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                    "vad_window_index": window_index, "reason": "NON_POSITIVE_WORD_INTERVAL",
                })
                continue
            if word_end_ms <= word_start_ms:
                native_unmapped.append({
                    "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                    "vad_window_index": window_index, "reason": "NON_POSITIVE_WORD_INTERVAL",
                })
                continue
            if word_start_ms < segment_start_ms or word_end_ms > segment_end_ms:
                native_unmapped.append({
                    "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                    "vad_window_index": window_index, "reason": "WORD_OUTSIDE_SEGMENT",
                })
                continue
            native_words.append({
                "start": round(word_start_ms / 1000.0, 3),
                "end": round(word_end_ms / 1000.0, 3),
                "source_offset_ms": word_start_ms,
                "source_start_ms": word_start_ms,
                "source_end_ms": word_end_ms,
                "event_time_utc": event_time_from_source_offset(
                    capture_time.get("recording_started_at_utc"), word_start_ms
                ),
                "event_end_utc": event_time_from_source_offset(
                    capture_time.get("recording_started_at_utc"), word_end_ms
                ),
                "word": word.word,
                "token_raw": word.word,
                "probability": round(float(word.probability), 4),
                "alignment_method": "ASR_NATIVE",
            })

        word_alignment_method = "ASR_NATIVE"
        words = native_words
        if native_unmapped or not segment.words:
            try:
                aligned_words = forced_align_segment_words(
                    model, audio, text, segment_start_ms, segment_end_ms,
                    source_duration_ms, inference_language,
                )
            except Exception as exc:
                logger.warning(
                    "FORCED_ALIGNMENT_FAILED file=%s window=%s segment=%.3f-%.3f error=%s",
                    row["file"], window_index, segment_start_ms / 1000.0,
                    segment_end_ms / 1000.0, exc,
                )
                aligned_words = None

            if aligned_words:
                words = []
                word_alignment_method = "FORCED_ALIGNMENT"
                for aligned_word in aligned_words:
                    word_start_ms = aligned_word["source_start_ms"]
                    word_end_ms = aligned_word["source_end_ms"]
                    if (word_end_ms <= word_start_ms or word_start_ms < 0
                            or word_end_ms > source_duration_ms):
                        unmapped_words.append({
                            "word": aligned_word["word"],
                            "raw_start_s": word_start_ms / 1000.0,
                            "raw_end_s": word_end_ms / 1000.0,
                            "vad_window_index": window_index,
                            "reason": "ZERO_DURATION_AFTER_FORCED_ALIGNMENT",
                        })
                        continue
                    words.append({
                        "start": round(word_start_ms / 1000.0, 3),
                        "end": round(word_end_ms / 1000.0, 3),
                        "source_offset_ms": word_start_ms,
                        "source_start_ms": word_start_ms,
                        "source_end_ms": word_end_ms,
                        "event_time_utc": event_time_from_source_offset(
                            capture_time.get("recording_started_at_utc"), word_start_ms
                        ),
                        "event_end_utc": event_time_from_source_offset(
                            capture_time.get("recording_started_at_utc"), word_end_ms
                        ),
                        "word": aligned_word["word"],
                        "token_raw": aligned_word["word"],
                        "probability": round(float(aligned_word["probability"]), 4),
                        "alignment_method": "FORCED_ALIGNMENT",
                    })
                if words:
                    segment_start_ms = min(
                        segment_start_ms, min(word["source_start_ms"] for word in words)
                    )
                    segment_end_ms = max(
                        segment_end_ms, max(word["source_end_ms"] for word in words)
                    )
            else:
                unmapped_words.extend(native_unmapped or [{
                    "word": text,
                    "raw_start_s": segment.start,
                    "raw_end_s": segment.end,
                    "vad_window_index": window_index,
                    "reason": "MISSING_WORD_TIMESTAMPS",
                }])

        item = {
            "start": round(segment_start_ms / 1000.0, 3),
            "end": round(segment_end_ms / 1000.0, 3),
            "source_offset_ms": segment_start_ms,
            "source_start_ms": segment_start_ms,
            "source_end_ms": segment_end_ms,
            "event_time_utc": event_time_from_source_offset(
                capture_time.get("recording_started_at_utc"), segment_start_ms
            ),
            "event_end_utc": event_time_from_source_offset(
                capture_time.get("recording_started_at_utc"), segment_end_ms
            ),
            "text": text,
            "text_raw": text,
            "avg_logprob": round(float(segment.avg_logprob), 4),
            "no_speech_prob": round(float(segment.no_speech_prob), 4),
            "compression_ratio": round(float(segment.compression_ratio), 4),
            "words": words,
            "word_alignment_method": word_alignment_method,
            "window_retry_reason": retry_reasons.get(window_index),
            "window_retry_quality": retry_quality.get(window_index, {}).get("quality"),
            "window_retry_attempts": retry_quality.get(window_index, {}).get("attempts"),
            "window_retry_issue": retry_quality.get(window_index, {}).get("issue"),
            "vad_window_kind": window["kind"],
            "vad_window_index": window_index,
        }
        packed.append(item)
        if text:
            transcript_parts.append(text)

    if language_mode == "forced":
        language = requested_language
        if batch_info is not None:
            language_probability = float(getattr(batch_info, "language_probability", 0.0))
        else:
            _, language_probability = summarize_language_observations(language_observations)
    elif batch_info is not None:
        language = getattr(batch_info, "language", None) or "unknown"
        language_probability = float(getattr(batch_info, "language_probability", 0.0))
    else:
        language, language_probability = summarize_language_observations(language_observations)
    weak_segments = [
        item for item in packed
        if item["avg_logprob"] < -0.8
        or item["compression_ratio"] > 2.4
        or item["no_speech_prob"] > 0.5
    ]
    for retry_index, diagnostic in retry_quality.items():
        if diagnostic.get("quality") == "UNRESOLVED":
            retry_segments = [
                segment for segment in packed
                if segment.get("vad_window_index") == retry_index
            ]
            has_unmapped = any(
                item.get("vad_window_index") == retry_index for item in unmapped_words
            ) or any(
                item.get("vad_window_index") == retry_index for item in unmapped_segments
            )
            if retry_segments and not has_unmapped and all(
                segment.get("words") for segment in retry_segments
            ):
                diagnostic["quality"] = "PASS_FORCED_ALIGNMENT"
                diagnostic["issue"] = None

    has_uncertain = any(window["contains_uncertain"] for window in asr_windows)
    has_invalid_word_timestamps = bool(unmapped_words or unmapped_segments)
    has_retry_quality_failures = any(
        item.get("quality") not in {"PASS", "PASS_FORCED_ALIGNMENT"}
        for item in retry_quality.values()
    )
    has_capture_time_conflict = bool(capture_time.get("capture_time_conflict"))
    has_low_language_confidence = language_mode == "auto" and language_probability < 0.75
    needs_review = (
        has_uncertain
        or has_invalid_word_timestamps
        or has_retry_quality_failures
        or has_capture_time_conflict
        or not transcript_parts
        or has_low_language_confidence
        or bool(weak_segments)
    )
    status = "REVIEW_REQUIRED" if needs_review else "ASR_COMPLETED"
    result.update({
        "status": status,
        "pipeline_status": status,
        "legacy_status": "TRANSCRIBED_REVIEW" if needs_review else "TRANSCRIBED",
        "language": language,
        "language_mode": language_mode,
        "language_probability": round(language_probability, 4),
        "batch_size": batch_size if batch_pipeline is not None else None,
        "segments": packed,
        "unmapped_words": unmapped_words,
        "unmapped_segments": unmapped_segments,
        "retried_vad_windows": [
            {
                "window_index": index,
                "reason": retry_reasons[index],
                **retry_quality.get(index, {}),
            }
            for index in sorted(retried_window_indexes)
        ],
        "transcript": "\n".join(transcript_parts),
        "needs_review": needs_review,
        "review_reasons": [
            reason for reason, active in (
                ("UNCERTAIN_VAD_INTERVAL", has_uncertain),
                ("INVALID_WORD_TIMESTAMPS", has_invalid_word_timestamps),
                ("CAPTURE_TIME_CONFLICT", has_capture_time_conflict),
                ("NO_ASR_TEXT", not transcript_parts),
                ("LOW_LANGUAGE_CONFIDENCE", has_low_language_confidence),
                ("WEAK_ASR_SEGMENT", bool(weak_segments)),
            ) if active
        ],
        "transcription_mode": "independent_vad_batched_source_clips" if batch_pipeline is not None else "independent_vad_source_crops",
        "processing_seconds": round(time.time() - started, 2),
    })
    atomic_json(out_json, result)
    if packed:
        lines = [
            f"[{item['start']:09.3f} --> {item['end']:09.3f}] {item['text']}"
            for item in packed if item["text"]
        ]
        out_txt.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    else:
        out_txt.write_text("[REVIEW_REQUIRED: VAD detected candidate audio but ASR returned no text]\n", encoding="utf-8")
    logger.info(
        "%s %s lang=%s/%.3f segments=%d windows=%d elapsed=%.1fs",
        status, row["file"], language, language_probability, len(packed),
        len(asr_windows), result["processing_seconds"],
    )
    return {
        "file": row["file"], "status": status, "segments": len(packed),
        "duration_s": result["source_duration_s"], "language": language,
        "needs_review": needs_review, "processing_seconds": result["processing_seconds"],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="large-v3-turbo")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute-type", default="int8_float16")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--language", default="ru", help="ASR language code; use 'auto' only for mixed-language diagnostics")
    ap.add_argument("--batch-size", type=int, default=16, choices=(1, 4, 8, 16, 32))
    ap.add_argument("--newest-first", action=argparse.BooleanOptionalAction, default=True)
    ap.add_argument("--created-date", help="Filter by source capture date YYYY-MM-DD from the recording filename")
    ap.add_argument("--only-quiet", action="store_true")
    ap.add_argument("--only-no-speech", action="store_true")
    ap.add_argument("--vad-model", default=str(ROOT / "models" / "silero_vad_v6.onnx"))
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    (ROOT / "logs").mkdir(exist_ok=True)
    logpath = ROOT / "logs" / "asr_run.log"
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.FileHandler(logpath, encoding="utf-8"), logging.StreamHandler(sys.stdout)])
    logger = logging.getLogger("stargrad_asr")
    dll_handles = setup_cuda_dlls()
    from faster_whisper import WhisperModel, BatchedInferencePipeline

    rows = list(load_report())
    if args.created_date:
        try:
            requested_date = datetime.strptime(args.created_date, "%Y-%m-%d").date().isoformat()
        except ValueError as exc:
            raise SystemExit(f"--created-date must be YYYY-MM-DD: {exc}")
        selected = []
        unparseable = []
        for row in rows:
            try:
                source_date = capture_date_from_filename(row["file"])
            except ValueError:
                unparseable.append(row["file"])
                continue
            if source_date == requested_date:
                selected.append(row)
        if unparseable:
            logger.warning("DATE_FILTER_EXCLUDED_UNPARSEABLE files=%d examples=%s",
                           len(unparseable), unparseable[:5])
        rows = selected
    rows = sort_rows_by_capture_time(rows, newest_first=args.newest_first)
    if args.only_quiet:
        rows = [r for r in rows if r.get("mean_volume_db") is not None and -90 < r["mean_volume_db"] <= -55]
    if args.only_no_speech:
        selected = []
        for r in rows:
            prior = ROOT / "transcripts" / "raw" / f"{Path(r['file']).stem}.json"
            if prior.exists() and json.loads(prior.read_text(encoding="utf-8")).get("status") in {"NO_SPEECH", "VAD_NO_SPEECH"}:
                selected.append(r)
        rows = selected
    if args.limit:
        rows = rows[:args.limit]

    logger.info("START files=%d model=%s device=%s compute=%s language=%s batch_size=%d newest_first=%s created_date=%s",
                len(rows), args.model, args.device, args.compute_type, args.language,
                args.batch_size, args.newest_first, args.created_date)
    vad_detector = SileroOnnxVAD(args.vad_model)
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                         download_root=str(ROOT / "models"), cpu_threads=8, num_workers=1)
    batch_pipeline = BatchedInferencePipeline(model=model)
    summary = []
    for i, row in enumerate(rows, 1):
        try:
            item = transcribe_one(model, row, args, logger, vad_detector=vad_detector,
                                  batch_pipeline=batch_pipeline)
        except Exception as e:
            item = {"file": row["file"], "status": "ERROR", "error": f"{type(e).__name__}: {e}"}
            logger.exception("ERROR %s", row["file"])
        summary.append(item)
        logger.info("PROGRESS %d/%d %s", i, len(rows), item["status"])
        atomic_json(ROOT / "reports" / "asr_progress.json", {
            "processed": i, "total": len(rows), "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            "items": summary,
        })
    atomic_json(ROOT / "reports" / "asr_batch_summary.json", {
        "model": args.model, "device": args.device, "compute_type": args.compute_type,
        "language": args.language, "batch_size": args.batch_size,
        "newest_first": args.newest_first, "created_date": args.created_date,
        "processed": len(summary), "items": summary,
    })
    counts = {}
    for item in summary:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    logger.info("FINISH counts=%s", counts)

if __name__ == "__main__":
    main()
