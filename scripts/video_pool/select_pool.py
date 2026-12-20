#!/usr/bin/env python3
"""Merge, relevance-filter, dedupe and select the video pool for 500+ CUA tasks."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

SOFTWARE = {
    "imagej": ["imagej", "fiji", "image j", "trackmate", "图像处理"],
    "pathology": ["qupath", "ilastik", "cellprofiler", "cellpose", "icy", "stellate", "halo", "aperio", "病理"],
    "genomics": ["igv", "ucsc", "ensembl", "genome browser", "genomics viewer", "基因组浏览器", "基因浏览器"],
    "structural": ["pymol", "chimerax", "vmd", "avogadro", "jmol", "swiss-pdb", "pdbsum", "分子动力学"],
    "docking": ["autodock", "pyrx", "vina", "discovery studio", "虚拟筛选", "分子对接"],
    "cloning": ["snapgene", "benchling", "primer", "blast", "geneious", "clustal", "jalview", "mega",
                "alignment", "多序列比对", "序列比对", "建树", "系统发育树", "质粒", "引物"],
    "network": ["cytoscape", "string", "gephi", "蛋白互作", "蛋白质互作", "ppi", "网络图"],
    "statistics": ["graphpad", "prism", "spss", "jasp", "jamovi", "stata", "sas", "origin", "rstudio",
                   "r语言", "r 语言", "r包", "统计", "显著性"],
    "flow": ["flowjo", "fcs express", "flow cytometry", "流式", "gating", "门控"],
    "imaging": ["3d slicer", "itk-snap", "horos", "osirix", "dicom", "ohif", "freesurfer", "fsl",
                "medical imaging", "医学影像", "影像组学"],
    "omics": ["seurat", "rstudio", "gsea", "geo2r", "cbioportal", "galaxy", "qiime", "scanpy",
              "single cell", "单细胞", "转录组", "生信", "生物信息", "差异表达", "富集分析"],
    "database": ["uniprot", "ncbi", "ensembl", "pdb", "kegg", "string", "database", "数据库"],
    "reference": ["zotero", "endnote", "mendeley", "文献管理", "参考文献"],
    "qpcr": ["qpcr", "q-pcr", "cfx", "quantstudio", "stepone", "lightcycler", "pcr"],
    "microscopy": ["las x", "nis-elements", "cellsens", "zen", "microscopy", "共聚焦", "显微镜", "荧光"],
    "data": ["knime", "orange", "libreoffice", "excel", "calc", "表格", "数据可视化"],
    "figure": ["gimp", "inkscape", "illustrator", "矢量", "绘图", "科研绘图", "组图"],
    "clinical": ["openemr", "redcap", "openmrs", "epi info", "epidata", "临床", "电子病历"],
    "chemistry": ["chemdraw", "marvinsketch", "rdkit", "化学结构", "化学绘图"],
    "western": ["western", "wb", "blot", "灰度", "凝胶"],
}

DOMAIN_TERMS = [
    "细胞", "蛋白", "基因", "基因组", "测序", "转录组", "单细胞", "生信", "生物信息", "病理", "染色", "免疫",
    "荧光", "显微镜", "共聚焦", "流式", "分子", "对接", "序列", "进化树", "质粒", "克隆", "引物", "pcr",
    "qpcr", "wb", "western", "条带", "文献", "引文", "统计", "显著性", "热图", "组学", "实验", "科研",
    "docking", "protein", "cell", "gene", "genome", "rna", "dna", "seq", "blast", "phylogen", "flow",
    "cytometry", "microscop", "fluorescen", "histolog", "patholog", "immuno", "assay", "western", "pcr",
    "variant", "alignment", "plasmid", "cloning", "molecul", "ligand", "receptor", "biolog", "bioinformatic",
    "medical", "clinical", "statistic", "prism", "microbiome", "dicom", "mri", "ct scan", "survival", "anova",
    "dose response", "ic50", "elisa", "enzyme", "metabol", "omics", "reference", "citation", "zotero",
    "endnote", "spss", "graphpad", "cytoscape", "imagej", "fiji", "pymol", "autodock", "snapgene", "igv",
]

NEG = [
    "壶铃", "健身", "美妆", "瑜伽", "舞蹈", "游戏", "音乐", "歌曲", "吉他", "钢琴", "装修", "旅游", "美食",
    "减肥", "穿搭", "搞笑", "电影", "动漫", "小说", "招聘", "带货", "直播", "kettlebell", "workout", "makeup",
    "fortnite", "minecraft", "music video", "song cover", "trailer",
]


def infer_software(text: str) -> str:
    low = text.lower()
    for key, terms in SOFTWARE.items():
        if any(t in low for t in terms):
            return key
    return "general"


def norm_title(t: str) -> str:
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", t.lower())


COMPAT = {
    "omics": {"omics", "genomics", "database", "statistics"},
    "genomics": {"genomics", "database", "omics"},
    "database": {"database", "genomics", "omics"},
    "statistics": {"statistics", "omics"},
    "microscopy": {"microscopy", "imagej", "pathology"},
    "imagej": {"imagej", "microscopy", "western"},
    "pathology": {"pathology", "imagej", "microscopy"},
    "structural": {"structural", "docking"},
    "docking": {"docking", "structural"},
    "cloning": {"cloning", "database", "genomics"},
    "reference": {"reference"},
    "qpcr": {"qpcr", "microscopy", "statistics"},
    "flow": {"flow", "statistics"},
    "imaging": {"imaging"},
    "network": {"network"},
    "data": {"data", "statistics", "figure"},
    "figure": {"figure", "data"},
    "clinical": {"clinical"},
    "chemistry": {"chemistry"},
    "western": {"western", "imagej", "statistics"},
}


def relevant(row: dict) -> bool:
    title = row.get("title", "")
    desc = row.get("description", "")
    text = (title + " " + desc).lower()
    if any(n in title.lower() for n in NEG):
        return False
    cand_cat = infer_software(text)
    query_cat = infer_software(row.get("query", "").lower())
    if cand_cat == "general":
        return False
    if query_cat != "general" and cand_cat not in COMPAT.get(query_cat, {query_cat}):
        return False
    dom = any(t in text for t in DOMAIN_TERMS)
    return dom


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-platform", type=int, default=300)
    ap.add_argument("--yt-n", type=int, default=0)
    ap.add_argument("--bili-n", type=int, default=0)
    ap.add_argument("--out", default=str(ROOT / "manifests/video_pool/selected_candidates.jsonl"))
    args = ap.parse_args()

    rows = []
    for f in ["yt_candidates.jsonl", "bili_candidates.jsonl"]:
        p = ROOT / "manifests/video_pool" / f
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))

    # dedupe by platform id and normalized title
    uniq = []
    seen_ids = set()
    seen_titles = set()
    for r in rows:
        key = (r["platform"], r["platform_id"])
        nt = norm_title(r["title"])
        if key in seen_ids or (nt and nt in seen_titles):
            continue
        if not relevant(r):
            continue
        seen_ids.add(key)
        seen_titles.add(nt)
        r["software"] = infer_software(r["title"] + " " + r.get("description", "") + " " + r.get("query", ""))
        uniq.append(r)

    by_plat = defaultdict(list)
    for r in uniq:
        by_plat[r["platform"]].append(r)

    selected = []
    targets = {"youtube": args.yt_n or args.per_platform, "bilibili": args.bili_n or args.per_platform}
    for plat, rows_p in by_plat.items():
        target = targets.get(plat, args.per_platform)
        # Prefer informative tutorial length 120-1200s and higher-view videos, keep query diversity.
        rows_p.sort(key=lambda r: (
            -int(120 <= r["duration_s"] <= 1200),
            -min(int(r.get("view_count") or 0), 500000),
        ))
        per_q = defaultdict(int)
        chosen = []
        # Relaxed passing: first pass max 12/query, second fill remainder
        for cap in (10, 25, 1000):
            for r in rows_p:
                if len(chosen) >= target:
                    break
                if r in chosen:
                    continue
                q = r.get("query", "")
                if per_q[q] >= cap:
                    continue
                chosen.append(r); per_q[q] += 1
        print(plat, "relevant:", len(rows_p), "selected:", len(chosen),
              "categories:", Counter(r["software"] for r in chosen).most_common(12))
        selected.extend(chosen)

    out = Path(args.out)
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in selected) + "\n", encoding="utf-8")
    print("wrote", len(selected), "to", out)
    print("by software:", Counter(x["software"] for x in selected).most_common())
    print("by platform:", Counter(x["platform"] for x in selected))


if __name__ == "__main__":
    main()