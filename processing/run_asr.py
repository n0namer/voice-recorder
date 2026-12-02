from __future__ import annotations
import argparse, csv, hashlib, json, logging, os, shutil, subprocess, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
from temporal_contract import capture_time_from_filename, source_offsets_from_crop, event_time_from_source_offset, apply_container_creation_time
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

def transcribe_one(model, row, args, logger, vad_detector=None):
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
    audio = decode_audio_file(source, FFMPEG)
    source_duration_ms = int(round(len(audio) * 1000 / 16_000))
    container_creation_time_utc = probe_container_creation_time(source, FFPROBE)
    capture_time = apply_container_creation_time(
        capture_time, container_creation_time_utc, source_duration_ms
    )
    if source_duration_ms <= 0:
        raise ValueError(f"Decoded source has no duration: {row['file']}")
    vad_intervals = vad_detector.analyze(audio)
    asr_windows = build_asr_windows(
        vad_intervals, merge_gap_ms=1500, context_pad_ms=250,
        min_window_ms=1000, source_duration_ms=source_duration_ms,
    )

    result = {
        "schema_version": "1.2",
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
        "language": None,
        "language_probability": None,
        "audio_variant": "original_source_crops_in_memory",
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
    language_observations = []
    transcript_parts = []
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
            language=None,
            beam_size=5,
            condition_on_previous_text=False,
            word_timestamps=True,
            vad_filter=False,
        )
        language_observations.append((info, window))
        for segment in segments:
            text = (segment.text or "").strip()
            segment_start_ms, segment_end_ms = source_offsets_from_crop(
                crop_start_ms, segment.start, segment.end
            )
            if segment_start_ms < 0 or segment_end_ms <= segment_start_ms or segment_end_ms > source_duration_ms:
                raise ValueError(
                    f"ASR offsets outside original source: {segment_start_ms}-{segment_end_ms} ms / {source_duration_ms} ms"
                )
            words = []
            for word in (segment.words or []):
                if word.start is None or word.end is None:
                    unmapped_words.append({
                        "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                        "vad_window_index": window_index, "reason": "MISSING_WORD_TIMESTAMP",
                    })
                    continue
                try:
                    word_start_ms, word_end_ms = source_offsets_from_crop(
                        crop_start_ms, word.start, word.end
                    )
                except ValueError:
                    unmapped_words.append({
                        "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                        "vad_window_index": window_index, "reason": "NON_POSITIVE_WORD_INTERVAL",
                    })
                    continue
                if word_start_ms < segment_start_ms or word_end_ms > segment_end_ms:
                    unmapped_words.append({
                        "word": word.word, "raw_start_s": word.start, "raw_end_s": word.end,
                        "vad_window_index": window_index, "reason": "WORD_OUTSIDE_SEGMENT",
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
                    "word": word.word,
                    "token_raw": word.word,
                    "probability": round(float(word.probability), 4),
                    "alignment_method": "ASR_NATIVE",
                })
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
                "vad_window_kind": window["kind"],
                "vad_window_index": window_index,
            }
            packed.append(item)
            if text:
                transcript_parts.append(text)

    language, language_probability = summarize_language_observations(language_observations)
    weak_segments = [
        item for item in packed
        if item["avg_logprob"] < -0.8
        or item["compression_ratio"] > 2.4
        or item["no_speech_prob"] > 0.5
    ]
    has_uncertain = any(window["contains_uncertain"] for window in asr_windows)
    has_invalid_word_timestamps = bool(unmapped_words)
    has_capture_time_conflict = bool(capture_time.get("capture_time_conflict"))
    needs_review = (
        has_uncertain
        or has_invalid_word_timestamps
        or has_capture_time_conflict
        or not transcript_parts
        or language_probability < 0.75
        or bool(weak_segments)
    )
    status = "REVIEW_REQUIRED" if needs_review else "ASR_COMPLETED"
    result.update({
        "status": status,
        "pipeline_status": status,
        "legacy_status": "TRANSCRIBED_REVIEW" if needs_review else "TRANSCRIBED",
        "language": language,
        "language_probability": round(language_probability, 4),
        "segments": packed,
        "unmapped_words": unmapped_words,
        "transcript": "\n".join(transcript_parts),
        "needs_review": needs_review,
        "review_reasons": [
            reason for reason, active in (
                ("UNCERTAIN_VAD_INTERVAL", has_uncertain),
                ("INVALID_WORD_TIMESTAMPS", has_invalid_word_timestamps),
                ("CAPTURE_TIME_CONFLICT", has_capture_time_conflict),
                ("NO_ASR_TEXT", not transcript_parts),
                ("LOW_LANGUAGE_CONFIDENCE", language_probability < 0.75),
                ("WEAK_ASR_SEGMENT", bool(weak_segments)),
            ) if active
        ],
        "transcription_mode": "independent_vad_source_crops",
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
    from faster_whisper import WhisperModel

    rows = sorted(load_report(), key=lambda r: r["file"])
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

    logger.info("START files=%d model=%s device=%s compute=%s", len(rows), args.model, args.device, args.compute_type)
    vad_detector = SileroOnnxVAD(args.vad_model)
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                         download_root=str(ROOT / "models"), cpu_threads=8, num_workers=1)
    summary = []
    for i, row in enumerate(rows, 1):
        try:
            item = transcribe_one(model, row, args, logger, vad_detector=vad_detector)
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
        "processed": len(summary), "items": summary,
    })
    counts = {}
    for item in summary:
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    logger.info("FINISH counts=%s", counts)

if __name__ == "__main__":
    main()
