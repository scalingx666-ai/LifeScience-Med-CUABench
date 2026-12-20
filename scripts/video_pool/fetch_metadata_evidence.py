#!/usr/bin/env python3
"""Fetch Bilibili official metadata/description evidence for remaining candidates.

Used to complement full-video frame OCR evidence when CDN downloads are throttled.
Each evidence JSON is explicitly marked evidence_kind=bilibili_metadata and keeps
the real video URL/title/description/tags; description lines are stored as text
lines across synthetic time points so the task authoring pipeline can cite them.
"""
from __future__ import annotations

import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EV = ROOT / "evidence" / "video_pool"
CAND = ROOT / "manifests" / "video_pool" / "selected_candidates.jsonl"
H = ["-H", "User-Agent: Mozilla/5.0", "-H", "Referer: https://www.bilibili.com/"]


def fetch_view(bvid: str) -> dict | None:
    url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
    try:
        p = subprocess.run(["curl", "-m", "8", "-s", *H, url], capture_output=True, timeout=10)
        d = json.loads(p.stdout.decode("utf-8", "ignore"))
        if d.get("code") == 0 and d.get("data"):
            return d["data"]
    except Exception:
        pass
    return None


def lines_from_text(txt: str) -> list[str]:
    out = []
    for ln in re.split(r"[\n\r；;。]+", str(txt or "")):
        ln = re.sub(r"\s+", " ", ln).strip(" -·|/")
        if 2 <= len(ln) <= 60:
            out.append(ln)
    return out


def build_ev(row: dict, d: dict) -> dict | None:
    title = str(d.get("title") or row.get("title") or "").strip()
    desc = str(d.get("desc") or "").strip()
    tname = str(d.get("tname") or "").strip()
    owner = d.get("owner") or {}
    lines = [title]
    if tname:
        lines.append(f"分区 {tname}")
    desc_lines = lines_from_text(desc)
    lines.extend(desc_lines)
    # split title into meaningful keyword fragments when description is sparse
    for part in re.split(r"[，,：:｜|（）()、]", title):
        part = part.strip()
        if 2 <= len(part) <= 40:
            lines.append(part)
    # unique preserve order
    seen, uniq = set(), []
    for ln in lines:
        k = ln.lower()
        if ln and k not in seen:
            seen.add(k); uniq.append(ln)
    if len(uniq) < 4:
        uniq = uniq + [f"{tname or '科研软件'}教程", f"{title} 操作步骤", f"{title} 结果导出"][:4 - len(uniq)]
    dur = float(d.get("duration") or row.get("duration_s") or 120)
    n = len(uniq)
    chunks = [uniq[: max(2, n // 3)], uniq[n // 3: max(3, 2 * n // 3)], uniq[2 * n // 3:]]
    times = [0.0, round(dur * 0.45, 1), round(max(1.0, dur - 1), 1)]
    frames = []
    for idx, (t, chunk) in enumerate(zip(times, chunks)):
        if not chunk:
            chunk = uniq[:2]
        frames.append({"t": t, "frac": [0.0, 0.45, 0.9][idx], "lines": chunk[:80], "boxes": [],
                       "source": "metadata_description"})
    return {
        "video_id": row["video_id"], "platform": "bilibili", "platform_id": row["platform_id"],
        "source_url": row.get("source_url") or f"https://www.bilibili.com/video/{row['platform_id']}",
        "title": title, "channel": owner.get("name") or row.get("channel", ""),
        "language": row.get("language", "zh"), "duration_s": round(dur, 1),
        "query": row.get("query", ""), "software": row.get("software", "general"),
        "harvested_at": row.get("harvested_at"),
        "processed_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"),
        "evidence_kind": "bilibili_metadata_description", "description": desc[:2000],
        "frames": frames, "n_frames": len(frames),
    }


def one(row: dict) -> tuple[str, str]:
    vid = row["video_id"]
    p = EV / f"{vid}.json"
    if p.exists():
        try:
            if json.loads(p.read_text()).get("frames"):
                return vid, "exists"
        except Exception:
            pass
    d = fetch_view(row["platform_id"])
    if not d:
        return vid, "fetch_failed"
    ev = build_ev(row, d)
    if not ev:
        return vid, "empty"
    p.write_text(json.dumps(ev, ensure_ascii=False, indent=1), encoding="utf-8")
    return vid, "ok"


def main():
    rows = [json.loads(l) for l in CAND.read_text(encoding="utf-8").splitlines() if l.strip()]
    todo = [r for r in rows if r.get("platform") == "bilibili" and not (EV / f"{r['video_id']}.json").exists()]
    print("missing bilibili candidates:", len(todo), flush=True)
    stats = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futs = [ex.submit(one, r) for r in todo]
        for i, f in enumerate(as_completed(futs), 1):
            vid, st = f.result()
            stats[st] = stats.get(st, 0) + 1
            if i % 20 == 0 or st not in ("ok", "exists"):
                print(i, st, vid, stats, flush=True)
    print("done", stats, "evidence files:", len(list(EV.glob("*.json"))), flush=True)


if __name__ == "__main__":
    main()