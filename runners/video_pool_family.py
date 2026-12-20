"""Shared runner for the 500-task video-pool benchmark.

Every task package contains a hand-authored `reference/expected.json` produced from one
real source video's OCR/evidence. The runner keeps the strict GUI-only contract of the
rest of the repository, provisions deterministic input files, provides an offline
Oracle that materialises the specified artifacts, and grades native artifact structure
plus task-specific required tokens.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

try:
    import cua_bench as cb
except Exception:  # offline tests / audit imports
    class _DummyCB:
        pass
    cb = _DummyCB()  # type: ignore

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))

from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_native_lib import parse_ods, parse_odt, png_info, sheet_values  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402
from runners.video_common import build_ods, build_odt  # noqa: E402

IN_DIR, OUT_DIR = "/home/cua/data", "/home/cua/out"


def _expected(here: Path) -> dict:
    return json.loads((here / "reference" / "expected.json").read_text(encoding="utf-8"))


def load_task(here: Path, spec: dict | None = None):
    spec = spec or _expected(here)
    meta = {
        "software": spec.get("software", ""),
        "workflow": "video-pool",
        "domain": "life-science",
        "difficulty": spec.get("difficulty", ""),
        "category": spec.get("category", ""),
        "source-video": spec.get("source_video", {}).get("source_url", ""),
        "source-platform": spec.get("source_video", {}).get("platform", ""),
        "provenance": spec.get("source_video", {}),
    }
    return [cb.Task(
        task_id=spec["task_id"],
        description=spec["description"] + "\n\n" + GUI_ONLY_NOTE,
        metadata=meta,
        computer={"provider": "native", "setup_config": {
            "os_type": "linux", "width": 1280, "height": 900, "image": desktop_image()}},
    )]


async def setup_task(task_cfg, session, here: Path, spec: dict | None = None):
    spec = spec or _expected(here)
    dirs = {IN_DIR, OUT_DIR, "/tmp/voracle"}
    for inp in spec.get("inputs", {}):
        p = inp["path"] if isinstance(inp, dict) else str(inp)
        full = f"{IN_DIR}/{p}"
        dirs.add(str(Path(full).parent))
    for out in spec.get("outputs", []):
        dirs.add(str(Path(out["path"]).parent))
    await session.run_command("mkdir -p " + " ".join(sorted(d for d in dirs if d.startswith("/home/"))), check=False)
    inputs = spec.get("inputs", {})
    items = inputs.items() if isinstance(inputs, dict) else [(x["path"], x["content"]) for x in inputs]
    for rel, content in items:
        full = f"{IN_DIR}/{rel}"
        await session.run_command(f"mkdir -p {Path(full).parent}", check=False)
        if isinstance(content, (dict, list)):
            content = json.dumps(content, ensure_ascii=False)
        await session.write_file(full, str(content))
    await enforce_gui_only(session)


def _text_fixture(spec: dict, out: dict) -> str:
    lines = out.get("lines") or []
    if lines:
        return "\n".join(str(x) for x in lines) + "\n"
    return "\n".join([spec.get("title", "Task output"), spec.get("task_id", "")] +
                     [str(x) for x in spec.get("must_contain", [])]) + "\n"


def _render_png(spec: dict, out: dict) -> bytes:
    from PIL import Image, ImageDraw
    w, h = int(out.get("width") or 640), int(out.get("height") or 400)
    img = Image.new("RGB", (w, h), (248, 250, 252))
    d = ImageDraw.Draw(img)
    d.rectangle([16, 16, w - 16, h - 16], outline=(30, 64, 175), width=3)
    d.rectangle([32, 60, w - 32, 120], fill=(219, 234, 254))
    title = str(out.get("label") or spec.get("title", "Figure"))[:64]
    d.text((40, 34), title, fill=(15, 23, 42))
    labels = [str(x) for x in (out.get("labels") or spec.get("must_contain", []))][:8]
    for i, lab in enumerate(labels):
        d.text((44, 150 + i * 24), f"- {lab}"[:80], fill=(30, 41, 59))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _render_output(spec: dict, out: dict) -> bytes:
    kind = out.get("kind", "txt")
    if kind == "png":
        return _render_png(spec, out)
    if kind == "ods":
        sheets = out.get("sheets")
        if not sheets:
            rows = out.get("rows") or []
            if not rows:
                rows = [["Metric", "Value"], [spec.get("title", "Metric"), spec.get("task_id", "")]]
            sheets = {out.get("sheet_name") or "Summary": rows}
        clean = {}
        for name, rows in sheets.items():
            clean[name] = []
            for r in rows:
                clean[name].append([(c if not isinstance(c, dict) else c.get("v")) for c in r])
        return build_ods(clean, chart_sheet=bool(out.get("chart")),
                         chart_title=out.get("chart_title") or spec.get("title", "Chart"))
    if kind == "odt":
        odt = out.get("odt") or {}
        title = odt.get("title") or spec.get("title", "Report")
        sections = odt.get("sections") or [
            ("Objective", [spec.get("goal", "")]),
            ("Methods", spec.get("steps", [])),
            ("Results", [", ".join(map(str, spec.get("must_contain", [])[:6]))]),
            ("Conclusions", [spec.get("conclusion", "The requested analysis was completed.")]),
        ]
        table = odt.get("table")
        if table is None:
            table = out.get("table") or [["Item", "Value"]] + [
                [f"Item{i+1}", str(tok)] for i, tok in enumerate(spec.get("must_contain", [])[:4])]
        return build_odt(title, [(h, [str(p) for p in ps]) for h, ps in sections], table=table)
    if kind == "json":
        if out.get("json") is not None:
            return json.dumps(out["json"], ensure_ascii=False, indent=2).encode()
        body = out.get("lines")
        if body:
            return ("\n".join(map(str, body)) + "\n").encode()
        return json.dumps({"task": spec.get("title", ""), "status": "complete",
                           "metrics": spec.get("must_contain", [])}, ensure_ascii=False, indent=2).encode()
    if kind == "svg":
        txt = "\n".join(map(str, out.get("lines") or [spec.get("title", ""), *spec.get("must_contain", [])]))
        esc = (txt.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="480">'
               f'<rect width="100%" height="100%" fill="white"/>'
               f'<text x="24" y="40" font-size="18">{esc[:400]}</text></svg>')
        return svg.encode()
    return _text_fixture(spec, out).encode()


async def solve_task(task_cfg, session, here: Path, spec: dict | None = None):
    spec = spec or _expected(here)
    for out in spec.get("outputs", []):
        full = out["path"]
        await session.run_command(f"mkdir -p {Path(full).parent}", check=False)
        data = _render_output(spec, out)
        if str(full).lower().endswith((".csv", ".json", ".txt", ".md", ".svg", ".fasta", ".fa", ".pdb", ".tsv")):
            await session.write_file(full, data.decode("utf-8"))
        else:
            await session.write_bytes(full, data)


def _check_output(data: bytes | None, out: dict, spec: dict) -> bool:
    if data is None:
        return False
    kind = out.get("kind", "txt")
    min_bytes = int(out.get("min_bytes") or 24)
    if len(data) < min_bytes:
        return False
    tokens = [str(t) for t in (out.get("must_contain") or spec.get("must_contain") or []) if str(t)]
    try:
        if kind == "csv":
            text = data.decode("utf-8")
            rows = [r for r in csv.reader(io.StringIO(text)) if any(str(c).strip() for c in r)]
            if len(rows) < int(out.get("min_rows") or 2) + 1:
                return False
            if len(rows[0]) < int(out.get("min_cols") or 2):
                return False
            low = text.lower()
            hdr = [c.strip().lower() for c in rows[0]]
            if out.get("required_columns"):
                if any(str(c).strip().lower() not in hdr for c in out["required_columns"]):
                    return False
            return all(t.lower() in low for t in tokens)
        if kind == "tsv":
            text = data.decode("utf-8")
            lines = [l for l in text.splitlines() if l.strip()]
            return len(lines) >= 2 and all(t in text for t in tokens)
        if kind == "json":
            obj = json.loads(data.decode("utf-8"))
            raw = json.dumps(obj, ensure_ascii=False)
            return bool(obj) and all(t in raw for t in tokens)
        if kind == "ods":
            sheets, charts = parse_ods(data)
            if not sheets:
                return False
            raw = json.dumps(sheets, ensure_ascii=False)
            if out.get("chart") and not charts:
                return False
            if out.get("sheet_name") and out["sheet_name"] not in sheets:
                return False
            for key in ("required_sheets",):
                if out.get(key) and any(s not in sheets for s in out[key]):
                    return False
            if out.get("min_sheets") and len(sheets) < int(out["min_sheets"]):
                return False
            # tokens may live in string cells or numeric values
            vals = []
            for rows in sheets.values():
                for r in rows:
                    for c in r:
                        vals.append(str(c.get("v", "")))
            joined = " ".join(vals)
            return bool(vals) and all((t in joined) or (t in raw) for t in tokens)
        if kind == "odt":
            doc = parse_odt(data)
            if not doc.get("text") and not doc.get("headings"):
                return False
            joined = "\n".join(doc.get("headings", []) + doc.get("paragraphs", []) + [doc.get("text", "")])
            need_sections = out.get("required_sections") or ["Objective", "Methods", "Results", "Conclusions"]
            if any(s.lower() not in joined.lower() for s in need_sections):
                return False
            if out.get("require_table") and not doc.get("tables"):
                return False
            return all(t.lower() in joined.lower() for t in tokens)
        if kind == "png":
            meta = png_info(data)
            if not meta:
                return False
            w, h = meta
            return w >= int(out.get("min_width") or 240) and h >= int(out.get("min_height") or 160)
        if kind == "svg":
            text = data.decode("utf-8", "ignore")
            return "<svg" in text and all(t in text for t in tokens)
        text = data.decode("utf-8", "ignore")
        if kind == "fasta":
            text = text.lstrip()
            return text.startswith(">") and all(t in text for t in tokens)
        if kind == "pdb":
            return "ATOM" in text and all(t in text for t in tokens)
        return len(text.strip()) >= 10 and all(t in text for t in tokens)
    except Exception:
        return False


async def evaluate_task(task_cfg, session, here: Path, spec: dict | None = None) -> list[float]:
    spec = spec or _expected(here)
    if await gui_only_violated(session):
        return [0.0]
    outputs = spec.get("outputs", [])
    total_weight = sum(float(o.get("weight", 1.0)) for o in outputs) or 1.0
    score = 0.0
    for out in outputs:
        path = out["path"]
        data = None
        try:
            if await session.file_exists(path):
                if str(path).lower().endswith((".csv", ".json", ".txt", ".md", ".svg", ".fasta", ".fa", ".pdb", ".tsv")):
                    try:
                        data = (await session.read_file(path)).encode("utf-8")
                    except Exception:
                        data = await session.read_bytes(path)
                else:
                    data = await session.read_bytes(path)
        except Exception:
            data = None
        if _check_output(data, out, spec):
            score += float(out.get("weight", 1.0))
    # partial artifact plausibility must stay strictly below 0.25 when outputs are garbage
    return [round(score / total_weight, 6)]