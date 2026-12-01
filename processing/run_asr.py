from __future__ import annotations
import argparse, csv, hashlib, json, logging, os, shutil, subprocess, sys, time, uuid
from pathlib import Path
from datetime import datetime, timezone
from temporal_contract import capture_time_from_filename, seconds_to_source_ms

ROOT = Path(r"C:\StargradVoiceData")
REPO = Path(r"C:\Users\USER\Documents\DEV\Stargrad\voice-recorder")
FFMPEG = r"C:\Users\USER\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg.Essentials_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.0.2-essentials_build\bin\ffmpeg.EXE"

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

def transcribe_one(model, row, args, logger):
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
    if out_json.exists() and not args.force:
        try:
            old = json.loads(out_json.read_text(encoding="utf-8"))
            if old.get("source_sha256") == sha and old.get("status") in {"TRANSCRIBED", "TRANSCRIBED_REVIEW", "NO_SIGNAL", "NO_SPEECH"}:
                return {"file": row["file"], "status": "SKIPPED_EXISTING", "segments": len(old.get("segments", [])), "duration_s": row.get("duration_s")}
        except Exception:
            pass

    run_number = archive_previous_output(out_json, out_txt, stem)
    asr_run_id = str(uuid.uuid4())
    mean = row.get("mean_volume_db")
    peak = row.get("max_volume_db")
    capture_time = capture_time_from_filename(row["file"])
    result = {
        "schema_version": "1.1",
        "asr_run_id": asr_run_id,
        "asr_run_number": run_number,
        "recording_time_contract": "stargrad-speech-time-v1",
        "source_file": row["file"],
        "source_sha256": sha,
        "source_duration_s": row.get("duration_s"),
        "source_sample_rate": row.get("sample_rate"),
        "source_channels": row.get("channels"),
        "source_mean_volume_dbfs": mean,
        "source_peak_volume_dbfs": peak,
        "source_start_ms": 0,
        **capture_time,
        "model": args.model,
        "language": None,
        "language_probability": None,
        "audio_variant": "original",
        "gain_db": 0.0,
        "status": None,
        "segments": [],
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }

    # AAC-encoded digital silence measures exactly -91 dBFS in this batch.
    if mean is not None and peak is not None and mean <= -90 and peak <= -90:
        result["status"] = "NO_SIGNAL"
        result["note"] = "Near-digital silence by source measurement; no transcript fabricated."
        atomic_json(out_json, result)
        out_txt.write_text("[NO_SIGNAL: near-digital silence]\n", encoding="utf-8")
        logger.info("NO_SIGNAL %s", row["file"])
        return {"file": row["file"], "status": "NO_SIGNAL", "segments": 0, "duration_s": row.get("duration_s")}

    audio_input = source
    gain_db = 0.0
    if mean is not None and peak is not None and (mean <= -55 or (args.only_no_speech and mean <= -45)):
        gain_db = min(30.0, max(0.0, -6.0 - float(peak)))
        prepared = ROOT / "prepared" / "asr_gain" / f"{stem}_gain{gain_db:.1f}dB.wav"
        prepared.parent.mkdir(parents=True, exist_ok=True)
        if not prepared.exists():
            cmd = [FFMPEG, "-nostdin", "-y", "-hide_banner", "-loglevel", "error", "-i", str(source),
                   "-map", "0:a:0", "-af", f"volume={gain_db:.2f}dB", "-ar", "16000", "-ac", "1",
                   "-c:a", "pcm_s16le", str(prepared)]
            cp = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
            if cp.returncode:
                raise RuntimeError(f"FFmpeg gain preparation failed: {cp.stderr[-1000:]}")
        audio_input = prepared
        result["audio_variant"] = "derived_peak_normalized"
        result["gain_db"] = round(gain_db, 2)

    started = time.time()
    segments, info = model.transcribe(
        str(audio_input),
        task="transcribe",
        language=None,
        beam_size=5,
        condition_on_previous_text=False,
        word_timestamps=True,
        vad_filter=True,
        vad_parameters={
            "threshold": 0.35,
            "min_speech_duration_ms": 250,
            "min_silence_duration_ms": 500,
            "speech_pad_ms": 200,
        },
    )
    packed = []
    def collect_segments(segment_iter):
        collected = []
        duration_ms = seconds_to_source_ms(row.get("duration_s") or 0)
        for s in segment_iter:
            segment_start_ms = seconds_to_source_ms(s.start)
            segment_end_ms = seconds_to_source_ms(s.end)
            if segment_start_ms < 0 or segment_end_ms <= segment_start_ms or segment_end_ms > duration_ms:
                raise ValueError(f"ASR segment offsets outside original source: {segment_start_ms}-{segment_end_ms} ms / {duration_ms} ms")
            words = []
            for w in (s.words or []):
                word_start_ms = seconds_to_source_ms(w.start)
                word_end_ms = seconds_to_source_ms(w.end)
                if word_start_ms < segment_start_ms or word_end_ms <= word_start_ms or word_end_ms > segment_end_ms:
                    raise ValueError(f"ASR word offsets outside segment: {word_start_ms}-{word_end_ms} ms / {segment_start_ms}-{segment_end_ms} ms")
                words.append({
                    "start": round(float(w.start), 3),
                    "end": round(float(w.end), 3),
                    "source_start_ms": word_start_ms,
                    "source_end_ms": word_end_ms,
                    "word": w.word,
                    "token_raw": w.word,
                    "probability": round(float(w.probability), 4),
                    "alignment_method": "ASR_NATIVE",
                })
            collected.append({
                "start": round(float(s.start), 3),
                "end": round(float(s.end), 3),
                "source_start_ms": segment_start_ms,
                "source_end_ms": segment_end_ms,
                "text": s.text.strip(),
                "text_raw": s.text.strip(),
                "avg_logprob": round(float(s.avg_logprob), 4),
                "no_speech_prob": round(float(s.no_speech_prob), 4),
                "compression_ratio": round(float(s.compression_ratio), 4),
                "words": words,
            })
        return collected

    packed = collect_segments(segments)
    transcription_mode = "vad"
    if not packed and (gain_db > 0 or args.fallback_no_vad):
        logger.info("VAD_EMPTY_FALLBACK_NO_VAD %s", row["file"])
        segments, info = model.transcribe(
            str(audio_input), task="transcribe", language=None, beam_size=5,
            condition_on_previous_text=False, word_timestamps=True, vad_filter=False,
        )
        packed = collect_segments(segments)
        transcription_mode = "no_vad_fallback"

    result["transcription_mode"] = transcription_mode
    result["language"] = info.language
    result["language_probability"] = round(float(info.language_probability), 4)
    result["segments"] = packed
    result["processing_seconds"] = round(time.time() - started, 2)
    weak_segments = [s for s in packed if s["avg_logprob"] < -0.8 or s["compression_ratio"] > 2.4]
    result["needs_review"] = (
        (mean is not None and mean <= -55)
        or info.language_probability < 0.75
        or transcription_mode == "no_vad_fallback"
        or bool(weak_segments)
        or any(s["no_speech_prob"] > 0.5 for s in packed)
    )
    result["status"] = ("TRANSCRIBED_REVIEW" if result["needs_review"] else "TRANSCRIBED") if packed else "NO_SPEECH"
    atomic_json(out_json, result)
    if packed:
        lines = [f"[{s['start']:09.3f} --> {s['end']:09.3f}] {s['text']}" for s in packed]
        out_txt.write_text("\n".join(lines) + "\n", encoding="utf-8")
    else:
        out_txt.write_text("[NO_SPEECH: no speech segments detected]\n", encoding="utf-8")
    logger.info("%s %s lang=%s/%.3f segments=%d gain=%.1fdB elapsed=%.1fs",
                result["status"], row["file"], info.language, info.language_probability,
                len(packed), gain_db, result["processing_seconds"])
    return {"file": row["file"], "status": result["status"], "segments": len(packed),
            "duration_s": row.get("duration_s"), "language": info.language,
            "gain_db": gain_db, "needs_review": result.get("needs_review", False),
            "processing_seconds": result.get("processing_seconds", 0)}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="large-v3-turbo")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--compute-type", default="int8_float16")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only-quiet", action="store_true")
    ap.add_argument("--only-no-speech", action="store_true")
    ap.add_argument("--fallback-no-vad", action="store_true")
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
            if prior.exists() and json.loads(prior.read_text(encoding="utf-8")).get("status") == "NO_SPEECH":
                selected.append(r)
        rows = selected
    if args.limit:
        rows = rows[:args.limit]

    logger.info("START files=%d model=%s device=%s compute=%s", len(rows), args.model, args.device, args.compute_type)
    model = WhisperModel(args.model, device=args.device, compute_type=args.compute_type,
                         download_root=str(ROOT / "models"), cpu_threads=8, num_workers=1)
    summary = []
    for i, row in enumerate(rows, 1):
        try:
            item = transcribe_one(model, row, args, logger)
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
