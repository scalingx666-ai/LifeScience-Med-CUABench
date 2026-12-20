#!/usr/bin/env python3
"""Harvest real life-science / medical GUI tutorial videos from YouTube and Bilibili.

Outputs one JSON object per candidate video to manifests/video_pool/raw_candidates.jsonl.
The script is discovery-only: no video files are downloaded here.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

YOUTUBE_QUERIES = [
    "ImageJ Fiji tutorial cell counting",
    "ImageJ tutorial fluorescence intensity analysis",
    "ImageJ batch processing macro tutorial",
    "ImageJ colocalization analysis tutorial",
    "ImageJ western blot densitometry tutorial",
    "ImageJ wound healing assay analysis",
    "ImageJ 3D reconstruction tutorial",
    "Fiji TrackMate tutorial",
    "CellProfiler tutorial cell analysis",
    "Cellpose tutorial segmentation",
    "QuPath tutorial immunohistochemistry",
    "QuPath brightfield analysis tutorial",
    "IGV tutorial variant visualization",
    "IGV RNA-seq track tutorial",
    "UCSC Genome Browser tutorial",
    "PyMOL tutorial protein structure",
    "PyMOL tutorial ligand binding site",
    "ChimeraX tutorial protein structure",
    "AutoDock Vina tutorial docking",
    "PyRx virtual screening tutorial",
    "SnapGene tutorial cloning",
    "Benchling tutorial plasmid",
    "MEGA software phylogenetic tree tutorial",
    "NCBI BLAST tutorial",
    "Clustal Omega multiple sequence alignment tutorial",
    "Jalview tutorial alignment",
    "Cytoscape tutorial network biology",
    "STRING database tutorial protein interaction",
    "GraphPad Prism survival curve tutorial",
    "GraphPad Prism one-way ANOVA tutorial",
    "SPSS biomedical statistics tutorial",
    "FlowJo tutorial flow cytometry gating",
    "Zotero tutorial literature library",
    "EndNote tutorial references",
    "3D Slicer tutorial segmentation",
    "ITK-SNAP tutorial segmentation",
    "Horos OsiriX DICOM tutorial",
    "ilastik tutorial pixel classification",
    "Icy bioimage analysis tutorial",
    "Galaxy platform bioinformatics tutorial",
    "QIIME2 tutorial microbiome",
    "RStudio tutorial RNA-seq analysis",
    "RStudio tutorial volcano plot",
    "Seurat tutorial single cell RNA-seq",
    "GSEA tutorial gene set enrichment",
    "GEO2R tutorial differential expression",
    "cBioPortal tutorial cancer genomics",
    "Ensembl genome browser tutorial",
    "UniProt tutorial protein annotation",
    "KNIME tutorial data analysis biology",
    "Orange data mining tutorial bioinformatics",
    "ChemDraw tutorial chemical structure",
    "Avogadro molecular modeling tutorial",
    "VMD molecular dynamics visualization tutorial",
    "Bio-Rad CFX Maestro qPCR tutorial",
    "QuantStudio qPCR analysis tutorial",
    "LAS X microscopy software tutorial",
    "NIS-Elements microscopy tutorial",
    "CellSens microscopy software tutorial",
    "OpenEMR tutorial patient workflow",
    "OHIF viewer DICOM tutorial",
    "REDCap tutorial data entry",
    "JASP tutorial statistics",
    "jamovi tutorial statistics",
    "LibreOffice Calc biomedical data tutorial",
    "GIMP scientific figure tutorial",
    "Inkscape scientific figure tutorial",
]

BILIBILI_QUERIES = [
    "ImageJ 教程 细胞计数",
    "Fiji 图像处理 教程",
    "ImageJ 荧光强度 分析 教程",
    "ImageJ 批量处理 宏",
    "ImageJ WB 灰度分析",
    "ImageJ 划痕实验 分析",
    "ImageJ 共定位 分析",
    "CellProfiler 教程",
    "Cellpose 细胞分割 教程",
    "QuPath 病理 教程",
    "IGV 使用教程",
    "IGV 基因组 可视化",
    "UCSC Genome Browser 教程",
    "PyMOL 教程 蛋白",
    "PyMOL 分子对接 可视化",
    "ChimeraX 教程",
    "AutoDock Vina 教程",
    "PyRx 虚拟筛选 教程",
    "SnapGene 教程",
    "Benchling 教程 质粒",
    "MEGA 建树 教程",
    "NCBI BLAST 教程",
    "多序列比对 教程",
    "Jalview 教程",
    "Cytoscape 教程 网络",
    "STRING 蛋白互作 教程",
    "GraphPad Prism 教程",
    "SPSS 医学统计 教程",
    "FlowJo 流式细胞 教程",
    "流式细胞术 门控 分析",
    "Zotero 教程 文献管理",
    "EndNote 文献管理 教程",
    "3D Slicer 教程",
    "ITK-SNAP 教程",
    "医学影像 软件 教程 DICOM",
    "ilastik 教程",
    "Icy 图像分析 教程",
    "Galaxy 生信 教程",
    "QIIME2 教程",
    "R语言 生信 分析 教程",
    "RStudio 转录组 分析",
    "Seurat 单细胞 教程",
    "GSEA 富集分析 教程",
    "GEO2R 差异表达 分析",
    "cBioPortal 教程",
    "Ensembl 基因 浏览器 教程",
    "UniProt 数据库 教程",
    "KNIME 教程",
    "Orange 数据挖掘 教程",
    "ChemDraw 教程",
    "Avogadro 分子 教程",
    "VMD 分子动力学 教程",
    "qPCR 数据分析 软件 教程",
    "共聚焦显微镜 软件 教程",
    "激光共聚焦 图像 分析",
    "OpenEMR 教程",
    "医学影像 阅片 软件 教程",
    "LibreOffice Calc 科研 数据",
    "GIMP 科研 绘图 教程",
    "Inkscape 科研 绘图 教程",
]

NEGATIVE = [
    "直播回放", "带货", "广告", "开箱", "游戏", "搞笑", "music", "song", "reaction",
    "trailer", "movie", "vlog", "shorts", "compilation", "ai generated", "news",
    "招聘", "课程介绍", "宣传片",
]


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def clean_text(s: str) -> str:
    for a, b in (("\\u002F", "/"), ("\\u003C", "<"), ("\\u003E", ">"), ('\\"', '"')):
        s = s.replace(a, b)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def parse_duration(s: str | int | float | None) -> int | None:
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return int(s)
    s = str(s).strip()
    if not s:
        return None
    try:
        parts = [int(x) for x in s.split(":")]
    except ValueError:
        return None
    total = 0
    for p in parts:
        total = total * 60 + p
    return total


def acceptable(title: str, duration: int | None, min_s: int = 60, max_s: int = 2100) -> bool:
    if duration is None or not (min_s <= duration <= max_s):
        return False
    low = title.lower()
    return not any(n.lower() in low for n in NEGATIVE)


def harvest_youtube(per_query: int, out: list[dict], seen: set[str]):
    for qi, query in enumerate(YOUTUBE_QUERIES):
        cmd = [
            sys.executable, "-m", "yt_dlp", "--flat-playlist", "--dump-json",
            "--playlist-end", str(per_query), "--socket-timeout", "20",
            "--retries", "2", f"ytsearch{per_query}:{query}",
        ]
        try:
            p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            print(f"[yt] timeout {query}", flush=True)
            continue
        got = 0
        for line in p.stdout.splitlines():
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            vid = str(d.get("id") or "").strip()
            if not vid or vid in seen:
                continue
            title = clean_text(d.get("title") or "")
            dur = parse_duration(d.get("duration"))
            if not acceptable(title, dur):
                continue
            seen.add(vid)
            out.append({
                "video_id": f"yt_{vid}", "platform": "youtube", "platform_id": vid,
                "source_url": f"https://www.youtube.com/watch?v={vid}",
                "title": title, "channel": d.get("channel") or d.get("uploader") or "",
                "duration_s": dur, "view_count": d.get("view_count"),
                "language": "en", "query": query, "harvested_at": now(),
            })
            got += 1
        print(f"[yt {qi+1}/{len(YOUTUBE_QUERIES)}] {query!r}: +{got} (total {len(out)})", flush=True)
        time.sleep(0.6)


def fetch_bili_page(query: str, page: int = 1) -> str | None:
    url = "https://search.bilibili.com/all?" + urllib.parse.urlencode({"keyword": query, "page": page})
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": "https://www.bilibili.com/",
    })
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                if r.status == 200:
                    return r.read().decode("utf-8", "ignore")
        except Exception as e:
            print(f"[bili] {query!r} p{page} attempt{attempt+1} error {e}", flush=True)
        time.sleep(2.5 + attempt * 2)
    return None


def js_string(raw: str) -> str:
    """Decode a JS/JSON string body that may contain \\uXXXX and \\\" escapes."""
    try:
        return json.loads('"' + raw + '"')
    except Exception:
        return raw


def parse_bili_html(page: str) -> list[dict]:
    items = []
    # Search-result records start with `{type:f,id:...,author:"..."` and carry bvid/title/description/duration.
    for part in page.split("{type:f,")[1:]:
        chunk = part.split("},{type:")[0]
        bm = re.search(r'bvid:"(BV[0-9A-Za-z]+)"', chunk)
        tm = re.search(r'title:"((?:\\(?:u[0-9a-fA-F]{4}|["\\/bfnrt])|[^"\\])*)"', chunk)
        if not bm or not tm:
            continue
        def field(name: str) -> str:
            m = re.search(name + r':"((?:\\(?:u[0-9a-fA-F]{4}|["\\/bfnrt])|[^"\\])*)"', chunk)
            return js_string(m.group(1)) if m else ""
        title = html.unescape(re.sub(r"<[^>]+>", "", field("title"))).strip()
        if not title:
            continue
        dm = re.search(r'duration:"([^"]*)"', chunk)
        pmm = re.search(r"pubdate:(\d+)", chunk)
        vmm = re.search(r"play:(\d+)", chunk)
        items.append({
            "bvid": bm.group(1),
            "title": title,
            "description": html.unescape(re.sub(r"<[^>]+>", "", field("description"))).strip(),
            "author": html.unescape(re.sub(r"<[^>]+>", "", field("author"))).strip(),
            "duration": parse_duration(dm.group(1)) if dm else None,
            "pubdate": int(pmm.group(1)) if pmm else None,
            "play": int(vmm.group(1)) if vmm else None,
        })
    seen = set()
    out = []
    for x in items:
        if x["bvid"] not in seen:
            seen.add(x["bvid"])
            out.append(x)
    return out


def harvest_bilibili(out: list[dict], seen: set[str], max_pages: int = 1):
    for qi, query in enumerate(BILIBILI_QUERIES):
        got = 0
        for page_no in range(1, max_pages + 1):
            page = fetch_bili_page(query, page_no)
            if not page:
                continue
            items = parse_bili_html(page)
            for it in items:
                if it["bvid"] in seen:
                    continue
                if not acceptable(it["title"] or it["description"], it["duration"], 45, 2400):
                    continue
                seen.add(it["bvid"])
                out.append({
                    "video_id": f"bili_{it['bvid']}", "platform": "bilibili", "platform_id": it["bvid"],
                    "source_url": f"https://www.bilibili.com/video/{it['bvid']}/",
                    "title": it["title"], "channel": it["author"],
                    "duration_s": it["duration"], "view_count": it["play"],
                    "language": "zh", "query": query, "harvested_at": now(),
                    "description": it["description"][:500],
                })
                got += 1
            if not items:
                break
            time.sleep(1.8)
        print(f"[bili {qi+1}/{len(BILIBILI_QUERIES)}] {query!r}: +{got} (total {len(out)})", flush=True)
        time.sleep(0.8)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yt-per-query", type=int, default=20)
    ap.add_argument("--bili-pages", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "manifests/video_pool/raw_candidates.jsonl"))
    ap.add_argument("--only", choices=["all", "youtube", "bilibili"], default="all")
    args = ap.parse_args()

    out: list[dict] = []
    seen: set[str] = set()
    # Resume-friendly: merge existing file first.
    p = Path(args.out)
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                key = d["platform_id"]
                if key not in seen:
                    seen.add(key); out.append(d)
        print(f"resume with {len(out)} existing candidates")

    if args.only in ("all", "youtube"):
        harvest_youtube(args.yt_per_query, out, seen)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n", encoding="utf-8")
    if args.only in ("all", "bilibili"):
        harvest_bilibili(out, seen, args.bili_pages)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in out) + "\n", encoding="utf-8")
    print(f"wrote {len(out)} candidates to {p}")
    by = {}
    for x in out:
        by[x["platform"]] = by.get(x["platform"], 0) + 1
    print("by platform:", by)


if __name__ == "__main__":
    main()