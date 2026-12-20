#!/usr/bin/env python3
"""Download low-res videos, extract screen frames, OCR them, save evidence, delete videos.

Evidence is stored per video in evidence/video_pool/<video_id>.json; raw video files are
transient and removed immediately after OCR. Safe to re-run: existing evidence is skipped.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YTDLP = [sys.executable, "-m", "yt_dlp"]
YOUTUBE_FRACTIONS = [0.12, 0.38, 0.64, 0.88]

_OCR = None
_CV2 = None


def _get_ocr():
    global _OCR, _CV2
    if _OCR is None:
        # Must be set BEFORE importing onnxruntime: 1.32 on macOS creates a shared SQLite
        # telemetry DB (onnxruntime.db) at import time, which deadlocks parallel workers.
        os.environ["ORT_DISABLE_TELEMETRY"] = "1"
        import cv2
        import onnxruntime as ort
        try:
            ort.disable_telemetry_events()
        except Exception:
            pass
        from rapidocr_onnxruntime import RapidOCR
        _CV2 = cv2
        _OCR = RapidOCR()
    return _OCR, _CV2


def download_video(row: dict, outdir: Path) -> tuple[Path | None, str]:
    """Try platform-specific yt-dlp invocations; return downloaded media path."""
    vid = row["video_id"]
    url = row["source_url"]
    outtmpl = str(outdir / f"{vid}.%(ext)s")
    common = ["--no-warnings", "--no-progress", "--socket-timeout", "12", "--retries", "1",
              "--fragment-retries", "1", "--merge-output-format", "mp4", "-o", outtmpl, url]
    if row["platform"] == "bilibili":
        # OCR only needs the video stream; avoid audio + 480p to keep downloads small and fast.
        attempts = [
            ["-f", "30032/30016/bv*[height<=480]/best[height<=480]/best"],
            ["-f", "30016/bv*[height<=360]/worse"],
        ]
    else:
        attempts = [
            ["--extractor-args", "youtube:player_client=tv_embedded",
             "-f", "bv*[height<=360]/b[height<=360]/worst/bv*[height<=480]"],
            ["--extractor-args", "youtube:player_client=android_vr",
             "-f", "18/b[height<=360]/worst"],
        ]
    last_err = ""
    for extra in attempts:
        # Clean partial outputs between attempts
        for f in outdir.glob(f"{vid}.*"):
            try:
                f.unlink()
            except OSError:
                pass
        cmd = YTDLP + common[:1] + extra + common[1:]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=22)
        except subprocess.TimeoutExpired:
            last_err = "timeout"
            continue
        files = [f for f in outdir.glob(f"{vid}.*") if f.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
        if files:
            return max(files, key=lambda p: p.stat().st_size), ""
        last_err = (p.stderr or p.stdout or "")[-400:].replace("\n", " ")
    return None, last_err


def _ocr_image(img, ocr, cv2, t: float, frac: float) -> dict | None:
    h, w = img.shape[:2]
    if w < 760:
        scale = min(1.6, 900.0 / max(w, 1))
        img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    res, _ = ocr(img)
    lines, boxes = [], []
    for item in (res or []):
        try:
            box, text, conf = item
        except Exception:
            continue
        try:
            conf = float(conf)
        except Exception:
            conf = 0.0
        text = str(text).strip()
        if text and conf >= 0.45:
            lines.append(text)
            ys = [pt[1] for pt in box]
            xs = [pt[0] for pt in box]
            boxes.append([round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys)), round(conf, 2)])
    if not lines:
        return None
    return {"t": round(t, 1), "frac": frac, "lines": lines[:90], "boxes": boxes[:90]}


def _extract_ffmpeg(video: Path, duration: float, ocr, cv2) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor

    frames = []
    seen_sig = None
    with tempfile.TemporaryDirectory(prefix="vpf_") as td:
        jobs = []
        for idx, frac in enumerate(YOUTUBE_FRACTIONS):
            t = max(0.0, min(max(duration - 0.5, 0.0), duration * frac))
            out = Path(td) / f"f{idx}.jpg"
            jobs.append((t, frac, out))
        # Fast-seek all frames concurrently: each ffmpeg call is I/O-bound and ~3-5s.
        def _grab(job):
            t, frac, out = job
            try:
                subprocess.run(
                    ["/opt/homebrew/bin/ffmpeg", "-v", "error", "-threads", "1", "-ss", f"{t:.2f}",
                     "-i", str(video), "-frames:v", "1", "-vf", "scale=960:-2", "-q:v", "3",
                     "-y", str(out)],
                    capture_output=True, timeout=25)
            except Exception:
                pass
        with ThreadPoolExecutor(max_workers=len(jobs)) as ex:
            list(ex.map(_grab, jobs))
        for t, frac, out in jobs:
            if not out.exists() or out.stat().st_size == 0:
                continue
            img = cv2.imread(str(out))
            if img is None:
                continue
            rec = _ocr_image(img, ocr, cv2, t, frac)
            if rec:
                sig = "|".join(rec["lines"][:20])
                if sig != seen_sig:
                    frames.append(rec); seen_sig = sig
    return frames


def extract_and_ocr(video: Path, duration: float, fps: int) -> list[dict]:
    # Use ffmpeg fast-seek for all containers/codecs. OpenCV's AVFoundation reader can
    # block indefinitely inside multiprocessing workers on macOS.
    ocr, cv2 = _get_ocr()
    return _extract_ffmpeg(video, duration, ocr, cv2)


def process_one(row: dict, evidence_dir: Path, work_root: Path, force: bool = False) -> dict:
    vid = row["video_id"]
    ev_path = evidence_dir / f"{vid}.json"
    if ev_path.exists() and not force:
        try:
            old = json.loads(ev_path.read_text(encoding="utf-8"))
            if old.get("frames"):
                return {"video_id": vid, "status": "cached", "n_frames": len(old["frames"])}
        except Exception:
            pass
    workdir = work_root / vid
    if workdir.exists():
        shutil.rmtree(workdir, ignore_errors=True)
    workdir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    video, err = download_video(row, workdir)
    if video is None:
        shutil.rmtree(workdir, ignore_errors=True)
        return {"video_id": vid, "status": "download_failed", "error": err[:300]}
    try:
        cap_dur = 0.0
        try:
            probe = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(video)],
                capture_output=True, text=True, timeout=15)
            cap_dur = float((probe.stdout or "0").strip() or 0)
        except Exception:
            pass
        duration = cap_dur or float(row.get("duration_s") or 0)
        frames = extract_and_ocr(video, duration, 0)
        if not frames:
            shutil.rmtree(workdir, ignore_errors=True)
            return {"video_id": vid, "status": "ocr_failed", "error": "no readable frames"}
        ev = {
            "video_id": vid, "platform": row["platform"], "platform_id": row["platform_id"],
            "source_url": row["source_url"], "title": row["title"], "channel": row.get("channel", ""),
            "language": row.get("language", ""), "duration_s": round(duration, 1),
            "query": row.get("query", ""), "software": row.get("software", "general"),
            "harvested_at": row.get("harvested_at"), "processed_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "frames": frames, "n_frames": len(frames),
        }
        ev_path.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
        return {"video_id": vid, "status": "ok", "n_frames": len(frames),
                "seconds": round(time.time() - t0, 1), "duration_s": round(duration, 1)}
    finally:
        # Raw video/frames are not retained after evidence extraction.
        shutil.rmtree(workdir, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default=str(ROOT / "manifests/video_pool/selected_candidates.jsonl"))
    ap.add_argument("--evidence-dir", default=str(ROOT / "evidence/video_pool"))
    ap.add_argument("--work-root", default="/tmp/video_pool_work")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--platform", choices=["all", "youtube", "bilibili"], default="all")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    rows = [json.loads(l) for l in Path(args.input).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.platform != "all":
        rows = [r for r in rows if r["platform"] == args.platform]
    ev_dir = Path(args.evidence_dir); ev_dir.mkdir(parents=True, exist_ok=True)
    work = Path(args.work_root); work.mkdir(parents=True, exist_ok=True)
    # Filter out already-done to prioritize missing
    todo = []
    for r in rows:
        p = ev_dir / f"{r['video_id']}.json"
        if p.exists() and not args.force:
            try:
                if json.loads(p.read_text(encoding="utf-8")).get("frames"):
                    continue
            except Exception:
                pass
        todo.append(r)
    if args.limit:
        todo = todo[:args.limit]
    # Short clips first: maximizes evidence coverage per minute.
    todo.sort(key=lambda r: float(r.get("duration_s") or 9999))
    print(f"processing {len(todo)} videos with {args.workers} workers", flush=True)

    stats = {"ok": 0, "failed": 0, "cached": 0}
    if args.workers <= 1:
        for i, r in enumerate(todo, 1):
            res = process_one(r, ev_dir, work, args.force)
            stats[res["status"]] = stats.get(res["status"], 0) + 1
            print(i, res, flush=True)
    else:
        with ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = {ex.submit(process_one, r, ev_dir, work, args.force): r for r in todo}
            for i, fut in enumerate(as_completed(futs), 1):
                r = futs[fut]
                try:
                    res = fut.result()
                except Exception as e:
                    res = {"video_id": r["video_id"], "status": "error", "error": str(e)[:300]}
                stats[res.get("status", "error")] = stats.get(res.get("status", "error"), 0) + 1
                if i % 10 == 0 or res.get("status") not in ("ok", "cached"):
                    print(f"[{i}/{len(todo)}] {res}", flush=True)
    print("done", stats, flush=True)


if __name__ == "__main__":
    main()