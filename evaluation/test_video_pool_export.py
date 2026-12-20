"""Structural validation for the 500-task video-pool export (no GUI required)."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "manifests" / "video_pool" / "compiled_tasks.jsonl"
AUTHORED = ROOT / "manifests" / "video_pool" / "tasks.jsonl"
TASKS_ROOT = ROOT / "tasks" / "video-pool"
EVIDENCE = ROOT / "evidence" / "video_pool"


def _load():
    return [json.loads(l) for l in MANIFEST.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_manifest_has_500_unique_video_tasks():
    tasks = _load()
    assert len(tasks) == 500
    assert len({t["task_id"] for t in tasks}) == 500
    assert len({t["source_video"]["video_id"] for t in tasks}) == 500
    diff = Counter(t["difficulty"] for t in tasks)
    assert diff == {"easy": 166, "medium": 168, "hard": 166}
    platforms = Counter(t["source_video"]["platform"] for t in tasks)
    assert platforms["bilibili"] >= 400 and platforms["youtube"] >= 50
    assert len({t["category"] for t in tasks}) >= 15


def test_every_task_package_and_provenance_exists():
    tasks = _load()
    for t in tasks:
        d = TASKS_ROOT / t["difficulty"] / t["task_id"]
        assert (d / "main.py").is_file(), t["task_id"]
        assert (d / "test_task.py").is_file(), t["task_id"]
        exp_path = d / "reference" / "expected.json"
        assert exp_path.is_file(), t["task_id"]
        exp = json.loads(exp_path.read_text(encoding="utf-8"))
        assert exp["task_id"] == t["task_id"]
        assert exp["description"].strip()
        assert "GUI-only" in exp["description"]
        src = exp["source_video"]
        assert src["url"].startswith(("https://www.bilibili.com/", "https://www.youtube.com/"))
        assert src["title"].strip()
        assert exp["provenance"]["video_id"] == src["video_id"]
        ev_file = ROOT / exp["provenance"]["evidence_file"]
        assert ev_file.is_file(), ev_file
        ev = json.loads(ev_file.read_text(encoding="utf-8"))
        assert ev["video_id"] == src["video_id"] and ev["frames"]
        assert exp["evidence"]["timestamps"]
        assert exp["evidence"]["ocr_excerpt"]
        assert exp["outputs"] and all(o["path"].startswith("/home/cua/out/") for o in exp["outputs"])
        # each difficulty has a distinct deliverable envelope
        kinds = {o["kind"] for o in exp["outputs"]}
        assert {"csv", "odt", "png"} <= kinds
        if exp["difficulty"] == "easy":
            assert "ods" not in kinds and "json" not in kinds
        elif exp["difficulty"] == "medium":
            assert "ods" in kinds and "json" not in kinds
        else:
            assert {"ods", "json"} <= kinds


def test_authored_specs_cover_compiled_tasks():
    authored = [json.loads(l) for l in AUTHORED.read_text(encoding="utf-8").splitlines() if l.strip()]
    compiled = _load()
    assert len(authored) == len(compiled) == 500
    assert {s["video_id"] for s in authored} == {t["source_video"]["video_id"] for t in compiled}


def test_no_raw_video_files_committed_in_video_pool():
    for root in (TASKS_ROOT, EVIDENCE):
        bad = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov", ".flv", ".avi"}]
        assert not bad, bad[:3]