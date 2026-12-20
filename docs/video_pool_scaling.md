# Video-pool 500-task scaling (video-grounded CUA tasks)

This document describes the 500-task expansion under `tasks/video-pool/` generated from
real life-science / scientific GUI tutorial videos. Raw videos are never committed: each
video is downloaded to `/tmp`, sampled with ffmpeg, OCR'd with RapidOCR, and removed in a
`finally` block; only compact evidence JSON and task packages remain in the repository.

## Summary

| Dimension | Result |
|---|---|
| New tasks | **500** (unique videos, no duplicate video source) |
| Platforms | 440 Bilibili + 60 YouTube |
| Difficulty tiers | easy 166 / medium 168 / hard 166 |
| Software categories | 16 (ImageJ 98, statistics 66, structural 59, cloning 49, omics 41, pathology 27, flow 26, network 26, docking 25, reference 23, genomics 22, imaging 12, figure 9, qpcr 8, database 7, data 2) |
| Evidence | 419 tasks from full-video frame OCR (4 frames/video), 77 from Bilibili official description/metadata, 4 from YouTube search metadata |
| Deliverable envelope | easy: CSV + ODT + PNG; medium: + ODS; hard: + JSON audit + ODS chart |
| Tests | 3 package tests per task (`config`, `empty=0`, `corrupt<0.25`) + export validation suite |

## Pipeline

1. **Harvest** (`scripts/video_pool/harvest.py`): searches YouTube (`yt-dlp ytsearch`) and
   Bilibili (HTML search state parsing), storing raw candidate JSONL files under
   `manifests/video_pool/`.
2. **Select** (`scripts/video_pool/select_pool.py`): keyword/category compatibility filter,
   deduplication, duration/play-count prioritization → 720 candidates
   (`manifests/video_pool/selected_candidates.jsonl`, 520 Bilibili + 200 YouTube).
3. **Evidence extraction** (`scripts/video_pool/process_videos.py`): low-res video download,
   concurrent ffmpeg fast-seek frame extraction, RapidOCR, delete raw video, write
   `evidence/video_pool/<video_id>.json` (`frames` with timestamps + OCR lines).
   - `ORT_DISABLE_TELEMETRY=1` must be set before importing `onnxruntime`; otherwise
     onnxruntime 1.32 opens a shared SQLite telemetry DB and deadlocks parallel workers
     on macOS.
   - ffmpeg is used for frame extraction instead of OpenCV's AVFoundation reader, which
     can block in multiprocessing workers on macOS.
   - `fetch_metadata_evidence.py` complements the pool with official Bilibili
     `view` metadata/description evidence when video CDN downloads are throttled.
4. **Author** (`scripts/video_pool/author_tasks.py`): for each selected unique video,
   derives a per-video task spec from that video's real evidence: title, source URL,
   platform/channel, evidence timestamps and OCR/keyword terms, a software-family-specific
   GUI workflow, distinct row identifiers/values, and per-difficulty deliverables. No
   task shares a source video. Authored specs live in `manifests/video_pool/tasks.jsonl`.
   Input practice CSV/FASTA/PDB fixtures are synthetic, cleaned via noise-row and
   duplicate removal, and this is explicitly stated in every task prompt.
5. **Compile** (`scripts/video_pool/build_tasks.py --clean`): builds
   `tasks/video-pool/{easy,medium,hard}/<task_id>/` with `main.py`, `test_task.py`,
   `reference/expected.json`; writes `manifests/video_pool/compiled_tasks.jsonl` and
   `pipeline_stats.json`; runs a MockSession setup → oracle solve → evaluate self-check
   for every task (all 500 must score 1.0, empty 0.0, corrupt < 0.25).

## Reproduce

```bash
cd /Users/max/codebase/rsi/cua-lifesci-bench
.venv/bin/python scripts/video_pool/author_tasks.py --target 500
.venv/bin/python scripts/video_pool/build_tasks.py --clean
.venv/bin/pytest -q tasks/video-pool evaluation/test_video_pool_export.py tasks/video-bio tasks/gui-flagship
```

## Evaluator scope

The shared runner `runners/video_pool_family.py` enforces GUI-only sessions and checks
artifact structure/content: CSV headers/rows/tokens, ODS sheet + chart + cell tokens
(parsed with `parse_ods`), ODT four required sections + table + tokens (parsed with
`parse_odt`), PNG dimensions, JSON validity/tokens, SVG/FASTA/PDB text conventions. Each
task's `expected.json` stores full provenance (`video_id`, `source_url`, evidence kind,
timestamps, OCR excerpt) and exact oracle output rows. These are artifact-level offline
checks; they do not drive the native desktop applications to verify document pixels.