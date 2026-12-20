#!/usr/bin/env python3
"""Compile hand-authored per-video task specs into cua-bench task packages.

Input:  manifests/video_pool/tasks.jsonl  (one authored task per line, each bound to a real video)
Output: tasks/video-pool/{easy,medium,hard}/<task_id>/{main.py,test_task.py,reference/expected.json}
        manifests/video_pool/compiled_tasks.jsonl, manifests/video_pool/pipeline_stats.json
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TASKS_ROOT = ROOT / "tasks" / "video-pool"
EVIDENCE = ROOT / "evidence" / "video_pool"

CATEGORY_SOFTWARE = {
    "imagej": "ImageJ/Fiji + LibreOffice Calc/Writer",
    "pathology": "QuPath/CellProfiler/Cellpose/ilastik + LibreOffice",
    "genomics": "IGV/UCSC/Ensembl + LibreOffice Calc/Writer",
    "structural": "PyMOL/ChimeraX/VMD/Avogadro + LibreOffice",
    "docking": "AutoDock Vina/PyRx + PyMOL + LibreOffice",
    "cloning": "SnapGene/Benchling/MEGA/BLAST/Clustal/Jalview + LibreOffice",
    "network": "Cytoscape/STRING + LibreOffice Calc/Writer",
    "statistics": "GraphPad Prism/SPSS/RStudio/JASP + LibreOffice",
    "flow": "FlowJo/flow cytometry gating + LibreOffice",
    "imaging": "3D Slicer/ITK-SNAP/Horos/OHIF + LibreOffice",
    "omics": "RStudio/Seurat/GSEA/GEO2R/cBioPortal/Galaxy + LibreOffice",
    "database": "UniProt/NCBI/Ensembl/PDB + LibreOffice Calc/Writer",
    "reference": "Zotero/EndNote + LibreOffice Calc/Writer",
    "qpcr": "CFX Maestro/QuantStudio/qPCR analysis + LibreOffice",
    "microscopy": "Leica LAS X/NIS-Elements/cellSens/ZEN + LibreOffice",
    "data": "KNIME/Orange/LibreOffice Calc",
    "figure": "GIMP/Inkscape + LibreOffice",
    "clinical": "OpenEMR/REDCap + LibreOffice Calc/Writer",
    "chemistry": "ChemDraw/Avogadro + LibreOffice",
    "western": "ImageJ/LibreOffice Western blot analysis",
    "general": "Desktop GUI application + LibreOffice",
}

MAIN_TEMPLATE = '''"""Video-pool task: {task_id} (hand-authored from {platform} video {vid})."""
from __future__ import annotations
import sys
from pathlib import Path
import cua_bench as cb
BENCH_ROOT = Path(__file__).resolve().parents[4]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.video_pool_family import load_task, setup_task, solve_task, evaluate_task, _expected  # noqa: E402
HERE = Path(__file__).resolve().parent

@cb.tasks_config
def load():
    return load_task(HERE)

@cb.setup_task(split='train')
async def setup(task_cfg: cb.Task, session: cb.DesktopSession):
    await setup_task(task_cfg, session, HERE)

@cb.solve_task(split='train')
async def solve(task_cfg: cb.Task, session: cb.DesktopSession):
    await solve_task(task_cfg, session, HERE)

@cb.evaluate_task(split='train')
async def evaluate(task_cfg: cb.Task, session: cb.DesktopSession) -> list[float]:
    return await evaluate_task(task_cfg, session, HERE)
'''

TEST_TEMPLATE = '''import asyncio, importlib.util
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('task_mod', HERE / 'main.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
class MockSession:
    def __init__(self, files=None): self.files = dict(files or {})
    async def run_command(self, cmd, check=False):
        class R: stdout=''; stderr=''; return_code=0
        return R()
    async def write_file(self, path, content): self.files[path] = content.encode()
    async def write_bytes(self, path, data): self.files[path] = bytes(data)
    async def read_file(self, path): return self.files[path].decode()
    async def read_bytes(self, path): return self.files[path]
    async def file_exists(self, path): return path in self.files
def test_config():
    t = mod.load(); assert len(t) == 1 and t[0].task_id == HERE.name
def test_empty_zero():
    assert asyncio.run(mod.evaluate(mod.load()[0], MockSession())) == [0.0]
def test_corrupt_low():
    exp = mod._expected(HERE)
    files = {{o['path'].replace('/home/cua/out/', '/home/cua/out/'): b'garbage' for o in exp['outputs']}}
    assert asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0] < 0.25
'''


def clean_text(s) -> str:
    s = str(s or "")
    s = re.sub(r"\\u[0-9a-fA-F]{4}", "", s)
    s = re.sub(r"<[^>]*>", "", s)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def slugify(s: str) -> str:
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:48]


def infer_kind(path: str) -> str:
    ext = Path(path).suffix.lower()
    return {".csv": "csv", ".tsv": "tsv", ".ods": "ods", ".odt": "odt", ".png": "png",
            ".svg": "svg", ".json": "json", ".fasta": "fasta", ".fa": "fasta", ".pdb": "pdb",
            ".md": "txt", ".txt": "txt", ".py": "txt", ".r": "txt"}.get(ext, "txt")


def norm_out(p: str) -> str:
    p = str(p).strip().replace("\\", "/")
    if p.startswith("/home/cua/out/"):
        return p
    return "/home/cua/out/" + p.lstrip("/")


def parse_csv_lines(content: str) -> list[list[str]]:
    rows = [r for r in csv.reader(io.StringIO(content)) if any(str(c).strip() for c in r)]
    return [[str(c).strip() for c in r] for r in rows]


def tokens_from_rows(rows: list[list[str]], max_n: int = 8) -> list[str]:
    toks = []
    if rows:
        for c in rows[0]:
            if 2 <= len(c) <= 40 and c not in toks:
                toks.append(c)
        for r in rows[1:]:
            for c in r[:2]:
                if 2 <= len(c) <= 40 and not re.fullmatch(r"[-+]?\d+(\.\d+)?", c) and c not in toks:
                    toks.append(c)
    return toks[:max_n]


def synth_input(path: str, spec: dict, base_csv: list[list[str]] | None) -> str:
    seed = int(hashlib.sha1(f"{spec['video_id']}:{path}".encode()).hexdigest()[:8], 16)
    ext = Path(path).suffix.lower()
    if ext in (".csv", ".tsv"):
        delim = "\t" if ext == ".tsv" else ","
        if base_csv and len(base_csv) >= 2:
            rows = [list(r) for r in base_csv]
            # add one placeholder/noise row and one duplicate so cleaning is a real GUI task
            n = len(rows[0])
            rows.append([f"Noise{(seed % 90) + 10}"] + ["0"] * (n - 1))
            rows.append(list(rows[1]))
            header = rows[0]
            data = rows[1:]
            # deterministic non-trivial ordering
            if data:
                k = seed % len(data)
                data = data[k:] + data[:k]
            buf = io.StringIO()
            w = csv.writer(buf, delimiter=delim, lineterminator="\n")
            w.writerow(header); w.writerows(data)
            return buf.getvalue()
        rows = [["ID", "Group", "Value", "QC_Status"],
                [f"S{seed%899+100}", "Control", f"{12.0 + seed%7:.1f}", "pass"],
                [f"S{seed%899+101}", "Treated", f"{7.5 + seed%5:.1f}", "pass"],
                [f"S{seed%899+102}", "Control", "9.1", "fail"]]
        buf = io.StringIO(); csv.writer(buf, delimiter=delim, lineterminator="\n").writerows(rows)
        return buf.getvalue()
    if ext in (".fasta", ".fa"):
        return (f">seq_{seed%900+100} target_sequence\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEKAVQVKVKALPDA\n"
                f">seq_{seed%900+101} reference_sequence\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEKAVQVKVKALPDG\n")
    if ext == ".pdb":
        return ("HEADER    SYNTHETIC MODEL FROM VIDEO WORKFLOW\n"
                "ATOM      1  N   ALA A   1      11.104  13.207   2.099  1.00 20.00           N\n"
                "ATOM      2  CA  ALA A   1      12.560  13.540   2.120  1.00 20.00           C\n"
                "ATOM      3  C   ALA A   1      13.010  14.980   2.000  1.00 20.00           C\n"
                "ATOM      4  N   GLY A   2      14.000  15.300   1.800  1.00 20.00           N\n"
                "ATOM      5  CA  GLY A   2      15.300  15.900   2.000  1.00 20.00           C\n"
                "HETATM    6  O   HOH A 101      18.200  19.100   3.200  1.00 30.00           O\nEND\n")
    if ext == ".json":
        return json.dumps({"task": spec.get("title", ""), "items": spec.get("must", []) or
                           ["sample_1", "sample_2"], "seed": seed}, ensure_ascii=False, indent=1)
    if ext in (".txt", ".md"):
        toks = spec.get("must", []) or [spec.get("title", "task")]
        return "\n".join([f"# Input for {spec.get('title', '')}"] + [f"- {t}" for t in toks] +
                         ["Note: inspect this file in the GUI before producing the deliverables."]) + "\n"
    return f"{spec.get('title', 'task')} input fixture {seed % 1000}\n"


def build_evidence_excerpt(video_id: str) -> tuple[dict, list[float], list[str]]:
    p = EVIDENCE / f"{video_id}.json"
    ev = json.loads(p.read_text(encoding="utf-8"))
    frames = ev.get("frames", [])
    picks = []
    if frames:
        idxs = sorted({0, len(frames) // 2, len(frames) - 1})
        picks = [frames[i] for i in idxs]
    ts = [float(f["t"]) for f in picks]
    excerpt = []
    for f in picks:
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in f.get("lines", []) if ln.strip()]
        excerpt.append(f"t={f['t']}s: " + " | ".join(lines[:8])[:260])
    src = {
        "video_id": video_id, "platform": ev.get("platform", ""), "platform_id": ev.get("platform_id", ""),
        "url": ev.get("source_url", ""), "title": ev.get("title", ""), "channel": ev.get("channel", ""),
        "duration_s": ev.get("duration_s", 0), "language": ev.get("language", ""),
        "evidence_kind": ev.get("evidence_kind", "frame_ocr"),
        "evidence_ts": ts, "ocr_excerpt": excerpt,
    }
    return src, ts, excerpt


def describe_inputs(inputs: dict) -> list[str]:
    lines = []
    for path, content in inputs.items():
        ext = Path(path).suffix.lower()
        if ext in (".csv", ".tsv"):
            rows = parse_csv_lines(str(content))
            cols = ", ".join(rows[0]) if rows else ""
            lines.append(f"- `/home/cua/data/{path}`: 表格（{len(rows)-1 if rows else 0} 行数据；列：{cols}）")
        elif ext in (".fasta", ".fa"):
            n = str(content).count(">")
            lines.append(f"- `/home/cua/data/{path}`: FASTA 序列文件（{n} 条序列）")
        elif ext == ".pdb":
            lines.append(f"- `/home/cua/data/{path}`: PDB 结构文件（含蛋白 ATOM 与 HETATM 记录）")
        elif ext == ".json":
            lines.append(f"- `/home/cua/data/{path}`: JSON 数据文件")
        else:
            lines.append(f"- `/home/cua/data/{path}`: 输入文件（{ext or '文本'}）")
    return lines


def compile_one(spec: dict, seq: int) -> dict:
    vid = spec["video_id"]
    src, ts, excerpt = build_evidence_excerpt(vid)
    cat = spec.get("category") or ""
    if not cat:
        evp = json.loads((EVIDENCE / f"{vid}.json").read_text())
        cat = evp.get("software", "general")
    software = spec.get("software") or CATEGORY_SOFTWARE.get(cat, CATEGORY_SOFTWARE["general"])
    difficulty = spec.get("difficulty", "medium")
    if difficulty not in ("easy", "medium", "hard"):
        difficulty = "medium"
    # task id
    if spec.get("task_id"):
        task_id = slugify(spec["task_id"])
    else:
        tail = src.get("platform_id", vid).lower()
        task_id = f"vp-{seq:03d}-{slugify(cat)}-{slugify(tail)}"
    task_id = re.sub(r"-{2,}", "-", task_id)[:80]
    spec_title = clean_text(spec.get("title", task_id))
    spec_goal = clean_text(spec.get("goal", ""))
    spec_steps = [clean_text(x) for x in spec.get("steps", [])]
    spec_must = [clean_text(x) for x in (spec.get("must", []) or []) if clean_text(x)]
    spec = dict(spec)
    spec["title"], spec["goal"], spec["steps"], spec["must"] = spec_title, spec_goal, spec_steps, spec_must

    files_auth = spec.get("files") or {}
    if not files_auth:
        raise ValueError(f"{vid}: no files authored")
    outputs = []
    base_csv = None
    first_csv_path = None
    for rel, content in files_auth.items():
        full = norm_out(rel)
        kind = infer_kind(full)
        out = {"path": full, "kind": kind, "weight": 1.0}
        if kind in ("csv", "tsv"):
            rows = parse_csv_lines(str(content))
            if not rows:
                raise ValueError(f"{vid}: empty csv {rel}")
            if base_csv is None:
                base_csv = rows; first_csv_path = full
            out["lines"] = [",".join(r) if kind == "csv" else "\t".join(r) for r in rows]
            out["must_contain"] = tokens_from_rows(rows)
            out["min_rows"] = max(1, len(rows) - 1)
            out["required_columns"] = [c for c in rows[0][:3] if c]
        elif kind == "ods":
            rows = parse_csv_lines(str(content)) if str(content).strip() else (base_csv or [["Metric", "Value"], ["Score", "1"]])
            out["sheets"] = {spec.get("sheet_name") or "Summary": rows}
            out["sheet_name"] = spec.get("sheet_name") or "Summary"
            out["chart"] = bool(spec.get("chart", False))
            out["must_contain"] = tokens_from_rows(rows)
            out["min_sheets"] = 1
        elif kind == "odt":
            rows = parse_csv_lines(str(content)) if str(content).strip() else (base_csv or [["Item", "Value"], ["Score", "1"]])
            toks = spec.get("must", []) or tokens_from_rows(rows)
            out["odt"] = {
                "title": spec.get("title", "Analysis Report"),
                "sections": [
                    ("Objective", [spec.get("goal", "")]),
                    ("Methods", list(spec.get("steps", []))),
                    ("Results", ["; ".join(map(str, toks[:6]))]),
                    ("Conclusions", [spec.get("conclusion") or "All requested GUI workflows and exports are complete."]),
                ],
                "table": rows,
            }
            out["required_sections"] = ["Objective", "Methods", "Results", "Conclusions"]
            out["require_table"] = True
            out["must_contain"] = toks[:5]
        elif kind == "png":
            out["width"] = 640; out["height"] = 400
            out["label"] = spec.get("title", "Figure")
            out["labels"] = spec.get("must", []) or tokens_from_rows(base_csv or [])
            out["min_width"] = 240; out["min_height"] = 160
        elif kind == "json":
            text = str(content)
            if text.strip():
                out["lines"] = text.splitlines()
                toks = [t for t in (spec.get("must") or []) if str(t) in text]
                if not toks:
                    toks = ["status"] if '"status"' in text else tokens_from_rows(base_csv or [])[:3]
                out["must_contain"] = toks[:5]
            else:
                toks = spec.get("must", []) or tokens_from_rows(base_csv or [])
                out["must_contain"] = toks[:5]
        elif kind == "svg":
            if not str(content).strip():
                out["lines"] = [spec.get("title", "Diagram")] + (spec.get("must", []) or [])
            else:
                out["lines"] = str(content).splitlines()
            out["must_contain"] = (spec.get("must", []) or tokens_from_rows(base_csv or []))[:5]
        else:
            if str(content).strip():
                out["lines"] = str(content).splitlines()
            toks = spec.get("must", []) or tokens_from_rows(base_csv or [])
            out["must_contain"] = toks[:5]
        outputs.append(out)

    # Inputs: explicit dict, list of paths, or default first csv raw file
    auth_inputs = spec.get("inputs")
    inputs = {}
    if isinstance(auth_inputs, dict):
        for rel, content in auth_inputs.items():
            inputs[str(rel).lstrip("/home/cua/data/").lstrip("/")] = content
    else:
        paths = list(auth_inputs or [])
        if not paths:
            if first_csv_path:
                paths = [Path(first_csv_path).name.replace(".csv", "_raw.csv")]
            else:
                paths = ["input_data.csv"]
        for rel in paths:
            rel = str(rel).replace("/home/cua/data/", "").lstrip("/")
            inputs[rel] = synth_input(rel, spec, base_csv)

    inputs_desc = describe_inputs(inputs)
    out_paths = [o["path"] for o in outputs]
    must = spec.get("must", []) or []
    desc_lines = [
        f"你是一名生命科学研究员。本任务取材自 {src['platform']} 真实科研软件教程「{src['title']}」"
        f"（{src['url']}，作者/频道：{src['channel'] or '未知'}，时长约 {src['duration_s']}s，"
        f"证据类型：{src['evidence_kind']}，证据时间点：{', '.join(str(x) for x in ts)}s）。",
        f"任务目标：{spec.get('goal', '')}",
        "输入位于 /home/cua/data/：",
        *inputs_desc,
        "请仅通过图形界面完成以下步骤（严格 GUI-only，不得使用终端/shell/命令行脚本）：",
    ]
    for i, st in enumerate(spec.get("steps", []), 1):
        desc_lines.append(f"{i}. {st}")
    desc_lines.append("交付物（全部保存到 /home/cua/out/）：")
    for o in outputs:
        extra = ""
        if o["kind"] == "csv":
            extra = f"（CSV，含表头与 {o.get('min_rows', 1)} 行数据，列名/字段需与任务步骤一致）"
        elif o["kind"] == "ods":
            extra = "（ODS 工作簿，含 Sheet 与可核查数据/公式）"
        elif o["kind"] == "odt":
            extra = "（英文 Writer 报告，含 Objective、Methods、Results、Conclusions 四节、表格与关键数值）"
        elif o["kind"] == "png":
            extra = "（PNG 图，至少 240x160）"
        elif o["kind"] == "svg":
            extra = "（SVG 矢量图）"
        elif o["kind"] == "json":
            extra = "（JSON 结构文件）"
        elif o["kind"] == "fasta":
            extra = "（FASTA 序列文件）"
        elif o["kind"] == "pdb":
            extra = "（PDB 结构文件）"
        desc_lines.append(f"- `{o['path']}`{extra}")
    if must:
        desc_lines.append("关键结果/标注必须包含：" + "、".join(map(str, must)) + "。")
    desc_lines.append("说明：输入练习表为按视频工作流构造的合成样本（含 1 行 Noise 占位与重复行），软件界面术语、步骤与证据时间戳来自上述真实视频的画面 OCR、字幕或简介元数据。")
    desc_lines.append("报告中的数值、sample 名和结论必须与导出的表格/图件一致；完成后确认所有文件存在且格式可打开。")
    description = "\n".join(desc_lines)

    expected = {
        "schema_version": "video_pool_v1",
        "task_id": task_id,
        "title": spec.get("title", task_id),
        "description": description,
        "goal": spec.get("goal", ""),
        "steps": spec.get("steps", []),
        "software": software,
        "category": cat,
        "difficulty": difficulty,
        "source_video": src,
        "inputs": inputs,
        "outputs": outputs,
        "must_contain": must,
        "evidence": {"timestamps": ts, "ocr_excerpt": excerpt},
        "provenance": {"video_id": vid, "platform": src["platform"], "source_url": src["url"],
                       "evidence_kind": src["evidence_kind"],
                       "evidence_file": f"evidence/video_pool/{vid}.json"},
    }
    return expected


def write_task_package(exp: dict) -> None:
    d = TASKS_ROOT / exp["difficulty"] / exp["task_id"]
    if d.exists():
        shutil.rmtree(d)
    (d / "reference").mkdir(parents=True, exist_ok=True)
    (d / "main.py").write_text(MAIN_TEMPLATE.format(
        task_id=exp["task_id"], platform=exp["source_video"]["platform"], vid=exp["source_video"]["video_id"]),
        encoding="utf-8")
    test_src = TEST_TEMPLATE.replace("{{", "{").replace("}}", "}")
    (d / "test_task.py").write_text(test_src, encoding="utf-8")
    (d / "reference" / "expected.json").write_text(json.dumps(exp, ensure_ascii=False, indent=2), encoding="utf-8")


def self_check(exp: dict) -> tuple[bool, str]:
    """Run MockSession setup -> solve -> evaluate and empty/corrupt checks."""
    import asyncio, importlib.util
    d = TASKS_ROOT / exp["difficulty"] / exp["task_id"]
    spec = importlib.util.spec_from_file_location("vp_mod", d / "main.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    class MockSession:
        def __init__(self): self.files = {}
        async def run_command(self, cmd, check=False):
            class R: stdout = ''; stderr = ''; return_code = 0
            return R()
        async def write_file(self, path, content): self.files[path] = content.encode()
        async def write_bytes(self, path, data): self.files[path] = bytes(data)
        async def read_file(self, path): return self.files[path].decode()
        async def read_bytes(self, path): return self.files[path]
        async def file_exists(self, path): return path in self.files
    t = mod.load()[0]
    s = MockSession()
    asyncio.run(mod.setup(t, s))
    asyncio.run(mod.solve(t, s))
    score = asyncio.run(mod.evaluate(t, s))[0]
    if abs(score - 1.0) > 1e-6:
        return False, f"oracle score {score}"
    if asyncio.run(mod.evaluate(t, MockSession()))[0] != 0.0:
        return False, "empty not zero"
    bad = MockSession()
    for o in exp["outputs"]:
        bad.files[o["path"]] = b'garbage'
    if asyncio.run(mod.evaluate(t, bad))[0] >= 0.25:
        return False, "corrupt not low"
    return True, "ok"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--specs", default=str(ROOT / "manifests/video_pool/tasks.jsonl"))
    ap.add_argument("--clean", action="store_true")
    args = ap.parse_args()
    if args.clean and TASKS_ROOT.exists():
        shutil.rmtree(TASKS_ROOT)
    specs = [json.loads(l) for l in Path(args.specs).read_text(encoding="utf-8").splitlines() if l.strip()]
    if args.clean:
        seen_vid = {}
        for s in specs:
            if s["video_id"] in seen_vid:
                raise SystemExit(f"duplicate video_id in authored specs: {s['video_id']}")
            seen_vid[s["video_id"]] = 1
    compiled = []
    failures = []
    for i, sp in enumerate(specs, 1):
        try:
            exp = compile_one(sp, i)
            write_task_package(exp)
            ok, msg = self_check(exp)
            if not ok:
                failures.append((exp["task_id"], exp["source_video"]["video_id"], msg))
            compiled.append(exp)
        except Exception as e:
            failures.append((sp.get("video_id", f"#{i}"), sp.get("video_id", ""), f"compile: {e}"))
    out = ROOT / "manifests/video_pool/compiled_tasks.jsonl"
    out.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in compiled) + "\n", encoding="utf-8")
    stats = {
        "generated_at": __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"),
        "n_authored_specs": len(specs), "n_compiled_tasks": len(compiled),
        "n_failures": len(failures),
        "difficulty": Counter(x["difficulty"] for x in compiled),
        "platform": Counter(x["source_video"]["platform"] for x in compiled),
        "category": Counter(x["category"] for x in compiled),
        "n_unique_source_videos": len({x["source_video"]["video_id"] for x in compiled}),
        "n_videos_in_evidence_dir": len(list(EVIDENCE.glob("*.json"))),
        "failures": failures[:20],
    }
    (ROOT / "manifests/video_pool/pipeline_stats.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(f"{len(failures)} task(s) failed self-check")


if __name__ == "__main__":
    main()