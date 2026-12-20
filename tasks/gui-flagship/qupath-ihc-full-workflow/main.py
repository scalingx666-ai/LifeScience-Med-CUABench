"""Flagship GUI-first task: QuPath IHC full pathology workflow + LibreOffice reporting."""
from __future__ import annotations
import json, math, sys
from pathlib import Path
import cua_bench as cb

BENCH_ROOT = Path(__file__).resolve().parents[3]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.gui_native_lib import (  # noqa: E402
    parse_ods, sheet_values, parse_odt, contains_number,
    parse_xcf, png_info, png_to_rgb, rgb_region_stats,
)
from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402

HERE = Path(__file__).resolve().parent
ASSETS, REF = HERE / 'assets', HERE / 'reference'
IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'
VALID_CASES = ['Case01', 'Case02', 'Case03', 'Case04']

DESCRIPTION = (
    "你是一名数字病理研究员。请在 **QuPath 0.6.0、LibreOffice Calc 和 LibreOffice Writer** 图形界面中完成一套完整的 Ki67 IHC（H-DAB 明场）病理分析流程，并产出可追溯的项目、原生导出、汇总表和报告。\n"
    "输入位于 /home/cua/data/：images/Case01.tif..Case05.tif（960x720 RGB 明场 IHC 图像，0.5 µm/pixel）与 cases.csv（列：Image,CaseID,Tissue,Marker,PixelSize_um,qc_status,qc_reason）；assay_notes.txt 说明实验。qc_status=fail 的图像（Case05/P05，empty_field）必须从所有定量分析、导出汇总和报告中排除，并在 QC 工作表记录。\n\n"
    "A. QuPath 项目与病理分析：\n"
    "1. 新建 QuPath 项目并保存到 /home/cua/out/ihc_project/project.qpproj；将全部 5 张 TIFF 加入项目（图像名分别设为 Case01..Case05，可在项目条目 metadata 中写入 CaseID/Tissue/Marker/QC_Status/QC_Reason，便于排查）。\n"
    "2. 对每个 QC-pass 图像（Case01..Case04）：在 Image 面板将 Image type 设为 Brightfield (H-DAB)，使用默认 H-DAB 染色向量（Hematoxylin 0.651 0.701 0.290；DAB 0.269 0.568 0.778；background 255）。\n"
    "3. 运行组织检测：Analyze > Tissue detection，参数 Threshold=235，Requested pixel size=4.0 µm，Minimum area=2000 µm²，Max fill area=300 µm²，Dark background 不勾选，Smooth image 勾选，Cleanup with median filter 勾选，Expand boundaries 不勾选，Smooth coordinates 勾选，Exclude on boundary 不勾选，Single annotation 勾选；将生成的组织标注（annotation）类别设为 Tissue。\n"
    "4. 选中该 Tissue 标注，运行 Analyze > Cell detection > Cell detection，参数：Detection image=Optical density sum，Requested pixel size=0.5 µm，Background radius=8 µm，Median filter radius=0 µm，Sigma=1.5 µm，Minimum area=10 µm²，Maximum area=400 µm²，Threshold=0.1，Max background=2.0，Exclude DAB 不勾选，Cell expansion=5 µm，Include cell nucleus 勾选，Smooth boundaries 勾选，Make measurements 勾选。\n"
    "5. 对检测到的细胞做二分类：按 measurement 'Nucleus: DAB OD mean' >= 0.30 归为 Positive，否则归为 Negative（可用 Classify > Object classification > Create single measurement classifier，或等价的 QuPath 分类流程）；确保所有 cell 均有 Positive/Negative 类别且满足该阈值。\n"
    "6. 保存项目（File > Save / Ctrl+S），确保每个有效图像在 /home/cua/out/ihc_project/data/<entryID>/ 下有更新后的 summary.json 与 data.qpdata，且 summary.json 中 imageType 为 BRIGHTFIELD_H_DAB、annotationClassificationCounts 含 Tissue、detectionClassificationCounts 含 Positive/Negative。\n\n"
    "B. QuPath 原生导出：\n"
    "- 使用 Measure > Export measurements 导出项目内有效细胞测量到 /home/cua/out/exports/ihc_measurements.csv（CSV；至少包含 Image、Classification、Nucleus: Area、Nucleus: DAB OD mean、Nucleus: Hematoxylin OD mean；导出类型选 Cells，且只含 4 个 QC-pass 病例）。\n"
    "- 对 Case01..Case04 分别导出对象为 GeoJSON：/home/cua/out/exports/geojson/Case01.geojson .. Case04.geojson。每个 GeoJSON 必须为 FeatureCollection（或 feature 数组），同时包含类别为 Tissue 的 annotation 和全部 cell（分类 Positive/Negative，并保留 measurements，尤其 'Nucleus: DAB OD mean'、'Nucleus: Area'、'Nucleus: Hematoxylin OD mean'）。不要导出 Case05 的分析对象。\n"
    "- 在 QuPath 查看器中对 Case04 导出带覆盖层的快照（显示 Tissue 标注和 Positive/Negative 分类覆盖），保存为 /home/cua/out/qupath_overlay.png，尺寸至少 640x480。\n\n"
    "C. LibreOffice Calc 汇总工作簿 /home/cua/out/ihc_summary.ods，必须含 4 个工作表（表名/列名严格一致）：\n"
    "- 工作表 Cells：表头依次为 CaseID,Image,Tissue,Marker,Classification,Area_um2,DAB_OD_Mean,Hematoxylin_OD_Mean；每个有效细胞一行（767 行左右，顺序任意，按 Image 分组），Classification 只能为 Positive 或 Negative，数值取自 QuPath 测量 CSV。\n"
    "- 工作表 Cases：表头依次为 CaseID,Image,Tissue,Total_Cells,Positive_Cells,Negative_Cells,Positive_Pct,Mean_DAB_All,Mean_DAB_Positive,Mean_DAB_Negative；4 个有效病例各一行（按 Case01..Case04 顺序）；D-J 列必须为公式（如 COUNTIF/COUNTIFS/AVERAGEIF/AVERAGEIFS），Positive_Pct=100*Positive_Cells/Total_Cells。\n"
    "- 工作表 Cohort：A1='Metric', B1='Value'；A2:A12 依次为 Valid_Cases,Total_Cells,Total_Positive_Cells,Total_Negative_Cells,Pooled_Positive_Pct,Mean_Case_Positive_Pct,Highest_Case,Highest_Positive_Pct,Lowest_Case,Lowest_Positive_Pct,Mean_DAB_All_Across_Cells。B2:B7、B9、B11、B12 必须为公式（COUNTA/SUM/AVERAGE/MAX/MIN 等）；Pooled_Positive_Pct=100*总阳性细胞/总细胞；Mean_Case_Positive_Pct 为 4 个病例 Positive_Pct 的算术平均；Highest_Case/Lowest_Case 填该病例的 CaseID（如 P04/P03），Highest/Lowest_Positive_Pct 为其 Positive_Pct；Mean_DAB_All_Across_Cells 为所有细胞 DAB_OD_Mean 的平均。\n"
    "- 工作表 QC：A1:D1 表头为 CaseID,Image,QC_Status,QC_Reason；第 2-6 行列出全部 5 个病例（含 Case05 P05 fail empty_field）；A8='Valid_Case_Count' 且 B8=4，A9='Excluded_Case_Count' 且 B9=1。\n"
    "- 在 Cases 工作表中插入柱状图，显示各病例 CaseID 的 Positive_Pct，图表标题必须为 'Positive Cell Percentage by Case'（真实 ODS 图表对象）。\n\n"
    "D. LibreOffice Writer 报告 /home/cua/out/ihc_report.odt（英文）：包含标题及 Objective、Methods、Results、Conclusions 四个小节。Methods 写明 QuPath 0.6.0、Brightfield (H-DAB) 默认染色、组织检测阈值 235/min area 2000/max fill 300/4 µm、细胞检测参数（Optical density sum、0.5 µm、background 8、median 0、sigma 1.5、min 10、max 400、threshold 0.1、expansion 5）、分类阈值 Nucleus: DAB OD mean >= 0.30 为 Positive，以及 Case05 (P05, empty_field) QC 排除、4 个有效病例和总细胞数。Results 必须含真正的 Writer 表格（列：CaseID,Tissue,Total_Cells,Positive_Cells,Positive_Pct,Mean_DAB_All），并写出每个病例的阳性率与平均 DAB、队列 pooled 阳性率、mean case 阳性率、最高/最低病例。文档中嵌入 qupath_overlay.png 作为 Figure 1。Conclusions 概括病例间差异与 QC 处理。所有数字必须与 ihc_summary.ods 及 QuPath 导出结果一致。\n"
    "所有交付物写到 /home/cua/out/。"
)

def _exp():
    return json.loads((REF / 'expected.json').read_text(encoding='utf-8'))

@cb.tasks_config
def load():
    return [cb.Task(
        task_id='qupath-ihc-full-workflow',
        description=DESCRIPTION + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': 'QuPath 0.6.0 + LibreOffice Calc/Writer', 'workflow': 'T1,P1,D4',
                  'domain': 'gui-flagship', 'source': 'deterministic synthetic brightfield H-DAB IHC'},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1440, 'height': 960, 'image': desktop_image()}},
    )]

@cb.setup_task(split='train')
async def setup(task_cfg: cb.Task, session: cb.DesktopSession):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}/exports/geojson /tmp/oracle_work', check=False)
    await session.write_bytes('/tmp/ihc_inputs.tar.gz', (ASSETS / 'ihc_inputs.tar.gz').read_bytes())
    await session.run_command(f'tar -xzf /tmp/ihc_inputs.tar.gz -C {IN_DIR}', check=False)

    await enforce_gui_only(session)

@cb.solve_task(split='train')
async def solve(task_cfg: cb.Task, session: cb.DesktopSession):
    await session.run_command(
        f'mkdir -p {OUT_DIR}/exports/geojson /tmp/qp_scripts /tmp/oracle_work', check=False)
    for name in ('create_project.groovy', 'analyze.groovy', 'export_measurements.groovy'):
        await session.write_file(f'/tmp/qp_scripts/{name}', (ASSETS / 'qupath' / name).read_text())
    qp = '/opt/qupath/bin/QuPath'
    await session.run_command(
        f'timeout 180 xvfb-run -a {qp} script /tmp/qp_scripts/create_project.groovy > /tmp/qp_create.log 2>&1',
        check=False)
    await session.run_command(
        f'timeout 480 xvfb-run -a {qp} script -p {OUT_DIR}/ihc_project/project.qpproj -s '
        '/tmp/qp_scripts/analyze.groovy > /tmp/qp_analyze.log 2>&1', check=False)
    await session.run_command(
        f'timeout 240 xvfb-run -a {qp} script /tmp/qp_scripts/export_measurements.groovy '
        '> /tmp/qp_export.log 2>&1', check=False)
    await session.write_file('/tmp/oracle_prepare_outputs.py', (ASSETS / 'oracle_prepare_outputs.py').read_text())
    await session.run_command('python3 /tmp/oracle_prepare_outputs.py > /tmp/qp_prep.log 2>&1', check=False)
    await session.write_file('/tmp/oracle_libreoffice.py', (ASSETS / 'oracle_libreoffice.py').read_text())
    await session.run_command('timeout 300 python3 /tmp/oracle_libreoffice.py > /tmp/qp_lo.log 2>&1', check=False)


def _close(a, b, rel=0.05, abs_tol=0.02):
    try:
        a = float(a); b = float(b)
    except Exception:
        return False
    return abs(a - b) <= max(abs_tol, rel * abs(b))


def _cell_num(cell):
    v = cell.get('v') if isinstance(cell, dict) else cell
    try:
        return float(v)
    except Exception:
        return None


def _has_formula(cell):
    return isinstance(cell, dict) and bool(cell.get('f'))


def _header_map(rows, required):
    for ri, row in enumerate(rows[:5]):
        vals = [str(c.get('v', '') if isinstance(c, dict) else c).strip().lower() for c in row]
        if all(r.lower() in vals for r in required[:2]):
            return ri, {v: i for i, v in enumerate(vals) if v}
    return 0, ({str(c.get('v', '') if isinstance(c, dict) else c).strip().lower(): i for i, c in enumerate(rows[0])} if rows else {})


def _polygon_area_um2(geom, px_um=0.5):
    if not isinstance(geom, dict):
        return None
    gtype = geom.get('type')
    coords = geom.get('coordinates') or []
    def ring_area(ring):
        if not isinstance(ring, list) or len(ring) < 4:
            return 0.0
        s = 0.0
        for i in range(len(ring) - 1):
            try:
                x1, y1 = float(ring[i][0]), float(ring[i][1])
                x2, y2 = float(ring[i + 1][0]), float(ring[i + 1][1])
            except Exception:
                return 0.0
            s += x1 * y2 - x2 * y1
        return s / 2.0
    total = 0.0
    try:
        if gtype == 'Polygon':
            total = sum(ring_area(r) for r in coords)
        elif gtype == 'MultiPolygon':
            for poly in coords:
                total += sum(ring_area(r) for r in poly)
        else:
            return None
    except Exception:
        return None
    return abs(total) * px_um * px_um


@cb.evaluate_task(split='train')
async def evaluate(task_cfg: cb.Task, session: cb.DesktopSession) -> list[float]:
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e = _exp()
    cases = e['cases']
    cohort = e['cohort']
    score = 0.0

    async def _bytes(path):
        try:
            if await session.file_exists(path):
                return await session.read_bytes(path)
        except Exception:
            pass
        return None

    async def _text(path):
        try:
            if await session.file_exists(path):
                return await session.read_file(path)
        except Exception:
            pass
        return None

    # ---------------- A. QuPath project native state (0.20) ----------------
    proj_score = 0.0
    proj_bytes = await _bytes(f'{OUT_DIR}/ihc_project/project.qpproj')
    proj = None
    if proj_bytes:
        try:
            proj = json.loads(proj_bytes.decode('utf-8', errors='ignore'))
        except Exception:
            proj = None
    if proj:
        imgs = proj.get('images') or []
        names = []
        entries = {}
        for im in imgs:
            nm = str(im.get('imageName') or '')
            uri = str((im.get('serverBuilder') or {}).get('uri') or '')
            if not nm and uri:
                nm = Path(uri).stem
            names.append(nm)
            entries[nm] = im
        valid_names_found = sum(1 for c in VALID_CASES if c in names or any(c in n for n in names))
        case05_found = any('Case05' in n for n in names)
        proj_score += 0.15 * ((valid_names_found + (1 if case05_found else 0)) / 5.0)
        sum_ok = 0
        type_ok = 0
        tissue_ok = 0
        det_tot = 0
        det_ok = 0
        data_ok = 0
        for c in VALID_CASES:
            entry = entries.get(c)
            if entry is None:
                for k, v in entries.items():
                    if c in k:
                        entry = v; break
            if not entry:
                det_tot += 4; continue
            eid = entry.get('entryID') or entry.get('id')
            if eid is None:
                det_tot += 4; continue
            base = f'{OUT_DIR}/ihc_project/data/{eid}'
            s_bytes = await _bytes(f'{base}/summary.json')
            q_bytes = await _bytes(f'{base}/data.qpdata')
            if q_bytes and len(q_bytes) > 1000:
                data_ok += 1
            if not s_bytes:
                det_tot += 4; continue
            try:
                sm = json.loads(s_bytes.decode('utf-8', errors='ignore'))
                sum_ok += 1
                if str(sm.get('imageType', '')).upper() == 'BRIGHTFIELD_H_DAB':
                    type_ok += 1
                hier = sm.get('hierarchy') or {}
                ann = hier.get('annotationClassificationCounts') or {}
                det = hier.get('detectionClassificationCounts') or {}
                exp = cases[c]
                if int(ann.get('Tissue', 0) or 0) >= 1:
                    tissue_ok += 1
                pos = int(det.get('Positive', 0) or 0)
                neg = int(det.get('Negative', 0) or 0)
                tol = max(6, int(round(0.08 * exp['cells'])))
                det_tot += 4
                if abs((pos + neg) - exp['cells']) <= tol:
                    det_ok += 1
                if abs(pos - exp['positive']) <= max(5, int(round(0.09 * exp['positive']))):
                    det_ok += 1
                if abs(neg - exp['negative']) <= max(5, int(round(0.09 * exp['negative']))):
                    det_ok += 1
                nobjects = int(hier.get('nObjects', 0) or 0)
                if abs((pos + neg) - (nobjects - 2)) <= 1:
                    det_ok += 1
            except Exception:
                det_tot += 4
        proj_score += 0.15 * (sum_ok / 4.0)
        proj_score += 0.10 * (type_ok / 4.0)
        proj_score += 0.15 * (tissue_ok / 4.0)
        proj_score += 0.35 * (det_ok / max(det_tot, 1))
        proj_score += 0.10 * (data_ok / 4.0)
    score += 0.20 * min(proj_score, 1.0)

    # ---------------- B. QuPath measurements CSV (0.15) ----------------
    meas_score = 0.0
    meas_rows = []
    meas_text = await _text(f'{OUT_DIR}/exports/ihc_measurements.csv')
    if meas_text:
        try:
            import csv as _csv
            lines = [ln for ln in meas_text.replace('\ufeff', '').splitlines() if ln.strip()]
            first = lines[0] if lines else ''
            delims = [',', '\t', ';']
            delim = max(delims, key=lambda d: first.count(d))
            rdr = _csv.DictReader(lines, delimiter=delim)
            raw_rows = list(rdr)
            if raw_rows:
                fields = [str(k).strip() for k in raw_rows[0].keys() if k]
                fmap = {k.lower(): k for k in fields}
                def find_col(*names):
                    for nm in names:
                        if nm.lower() in fmap:
                            return fmap[nm.lower()]
                    return None
                c_img = find_col('Image', 'Image name')
                c_cls = find_col('Classification', 'Class')
                c_dab = find_col('Nucleus: DAB OD mean', 'DAB OD mean', 'DAB: Mean')
                c_area = find_col('Nucleus: Area', 'Area')
                hdr_ok = all([c_img, c_cls, c_dab, c_area])
                meas_score += 0.10 if hdr_ok else (0.1 * sum(1 for x in [c_img, c_cls, c_dab, c_area] if x) / 4.0)
                if hdr_ok:
                    for r in raw_rows:
                        img = str(r.get(c_img, '')).strip()
                        img = Path(img).stem if img else ''
                        cls = str(r.get(c_cls, '')).strip()
                        if img not in cases or cls not in ('Positive', 'Negative'):
                            continue
                        try:
                            dab = float(str(r.get(c_dab, '')).replace(',', ''))
                            area = float(str(r.get(c_area, '')).replace(',', ''))
                        except Exception:
                            continue
                        if dab != dab or area != area:
                            continue
                        meas_rows.append({'Image': img, 'Classification': cls,
                                          'DAB': dab, 'Area': area})
                    import statistics as _st
                    checks = []
                    # Inspect the raw export too: filtered measurements omit QC failures.
                    exported = {Path(str(r.get(c_img, '')).strip()).stem for r in raw_rows}
                    checks.append(exported == set(VALID_CASES)
                                  and {r['Image'] for r in meas_rows} == set(VALID_CASES))
                    for c in VALID_CASES:
                        exp = cases[c]
                        cr = [x for x in meas_rows if x['Image'] == c]
                        pos = [x['DAB'] for x in cr if x['Classification'] == 'Positive']
                        neg = [x['DAB'] for x in cr if x['Classification'] == 'Negative']
                        allv = [x['DAB'] for x in cr]
                        if not cr:
                            checks.extend([False] * 6)
                            continue
                        checks.append(abs(len(cr) - exp['cells']) <= max(5, int(round(0.05 * exp['cells']))))
                        checks.append(abs(100.0 * len(pos) / len(cr) - exp['positive_pct']) <= 5.0)
                        checks.append(_close(_st.mean(allv), exp['mean_dab_all'], rel=0.08, abs_tol=0.015))
                        checks.append(bool(pos) and _close(_st.mean(pos), exp['mean_dab_positive'], rel=0.08, abs_tol=0.02))
                        checks.append(bool(neg) and _close(_st.mean(neg), exp['mean_dab_negative'], rel=0.15, abs_tol=0.012))
                        checks.append(_close(_st.mean([x['Area'] for x in cr]), exp['mean_nucleus_area'], rel=0.06, abs_tol=1.0))
                    n_ok = 0
                    for x in meas_rows:
                        if (x['Classification'] == 'Positive' and x['DAB'] >= 0.285) or (x['Classification'] == 'Negative' and x['DAB'] <= 0.315):
                            n_ok += 1
                    checks.append(len(meas_rows) > 0 and n_ok >= 0.95 * len(meas_rows))
                    meas_score += 0.90 * (sum(1 for x in checks if x) / max(len(checks), 1))
        except Exception:
            meas_score = min(meas_score, 0.05)
    score += 0.15 * min(meas_score, 1.0)

    # ---------------- C. GeoJSON per case (0.20) ----------------
    geo_scores = []
    for c in VALID_CASES:
        exp = cases[c]
        gs = []
        gb = await _bytes(f'{OUT_DIR}/exports/geojson/{c}.geojson')
        feats = None
        if gb:
            try:
                gj = json.loads(gb.decode('utf-8', errors='ignore'))
                feats = gj.get('features') if isinstance(gj, dict) else (gj if isinstance(gj, list) else None)
            except Exception:
                feats = None
        if not feats:
            geo_scores.append(0.0)
            continue
        anns = []
        cells = []
        for f in feats:
            if not isinstance(f, dict):
                continue
            props = f.get('properties') or {}
            cls_raw = props.get('classification')
            cls = (cls_raw.get('name') if isinstance(cls_raw, dict) else cls_raw) or ''
            cls = str(cls)
            otype = str(props.get('objectType') or '').lower()
            meas = props.get('measurements') or {}
            if str(cls) == 'Tissue':
                anns.append((f, props))
            elif otype in ('cell', 'detection') or 'Nucleus: DAB OD mean' in meas:
                cells.append((f, props, cls, meas))
        area_ok = False
        if anns:
            areas = []
            for f, props in anns:
                a = _polygon_area_um2(f.get('geometry'), 0.5)
                if a:
                    areas.append(a)
            if areas and _close(sum(areas), exp['tissue_area_um2'], rel=0.06, abs_tol=500.0):
                area_ok = True
        gs.append(1.0 if anns else 0.0)
        gs.append(1.0 if area_ok else 0.0)
        n = len(cells)
        pos = [m.get('Nucleus: DAB OD mean') for _, _, cls, m in cells if cls == 'Positive']
        neg = [m.get('Nucleus: DAB OD mean') for _, _, cls, m in cells if cls == 'Negative']
        allv = [m.get('Nucleus: DAB OD mean') for _, _, _, m in cells if isinstance(m.get('Nucleus: DAB OD mean'), (int, float))]
        cls_ok = sum(1 for _, _, cls, _ in cells if cls in ('Positive', 'Negative'))
        meas_ok = sum(1 for _, _, _, m in cells if all(k in m for k in ('Nucleus: DAB OD mean', 'Nucleus: Area', 'Nucleus: Hematoxylin OD mean')))
        gs.append(1.0 if abs(n - exp['cells']) <= max(5, int(round(0.05 * exp['cells']))) else 0.0)
        gs.append(1.0 if n > 0 and cls_ok == n else (cls_ok / max(n, 1)))
        gs.append(1.0 if n > 0 and meas_ok >= 0.95 * n else (meas_ok / max(n, 1)))
        gs.append(1.0 if allv and n > 0 and abs(100.0 * len(pos) / n - exp['positive_pct']) <= 5.0 else 0.0)
        def _mean(vals):
            vals = [v for v in vals if isinstance(v, (int, float))]
            return sum(vals) / len(vals) if vals else None
        dab_mean_ok = (allv and _close(_mean(allv), exp['mean_dab_all'], rel=0.08, abs_tol=0.015)
                       and _mean(pos) is not None and _close(_mean(pos), exp['mean_dab_positive'], rel=0.08, abs_tol=0.02)
                       and _mean(neg) is not None and _close(_mean(neg), exp['mean_dab_negative'], rel=0.15, abs_tol=0.012))
        gs.append(1.0 if dab_mean_ok else 0.0)
        thr_ok = 0
        for _, props, cls, m in cells:
            v = m.get('Nucleus: DAB OD mean')
            if not isinstance(v, (int, float)):
                continue
            if (cls == 'Positive' and v >= 0.285) or (cls == 'Negative' and v <= 0.315):
                thr_ok += 1
        gs.append(1.0 if n > 0 and thr_ok >= 0.95 * n else 0.0)
        geo_scores.append(sum(gs) / len(gs))
    score += 0.20 * (sum(geo_scores) / len(geo_scores) if geo_scores else 0.0)

    # ---------------- D. LibreOffice Calc workbook (0.25) ----------------
    ods = await _bytes(f'{OUT_DIR}/ihc_summary.ods')
    sheets, charts = ({}, [])
    if ods:
        try:
            sheets, charts = parse_ods(ods)
        except Exception:
            sheets, charts = {}, []

    cells_score = 0.0
    ods_cells = []
    if 'Cells' in sheets:
        raw = sheets['Cells']
        hri, hm = _header_map(raw, ['CaseID', 'Image', 'Tissue', 'Marker', 'Classification', 'Area_um2', 'DAB_OD_Mean'])
        need = ['caseid', 'image', 'tissue', 'marker', 'classification', 'area_um2', 'dab_od_mean', 'hematoxylin_od_mean']
        if all(k in hm for k in need):
            for row in raw[hri + 1:]:
                if not row or all(c.get('v') in (None, '') for c in row):
                    continue
                def cell(n):
                    idx = hm[n]
                    return row[idx] if idx < len(row) else {'v': None, 'f': None}
                img = str(cell('image').get('v', '')).strip()
                img = Path(img).stem if img else ''
                if img not in cases:
                    continue
                ods_cells.append({
                    'CaseID': str(cell('caseid').get('v', '')).strip(),
                    'Image': img,
                    'Tissue': str(cell('tissue').get('v', '')).strip(),
                    'Marker': str(cell('marker').get('v', '')).strip(),
                    'Classification': str(cell('classification').get('v', '')).strip(),
                    'Area': _cell_num(cell('area_um2')),
                    'DAB': _cell_num(cell('dab_od_mean')),
                    'Hem': _cell_num(cell('hematoxylin_od_mean')),
                })
            total_ok = abs(len(ods_cells) - cohort['total_cells']) <= max(10, int(0.04 * cohort['total_cells']))
            meta_ok = sum(1 for r in ods_cells if r['CaseID'] == cases[r['Image']]['case_id'] and r['Tissue'] == cases[r['Image']]['tissue'] and r['Marker'] == cases[r['Image']]['marker'] and r['Classification'] in ('Positive', 'Negative'))
            n = len(ods_cells)
            percase_ok = 0
            for c in VALID_CASES:
                exp = cases[c]
                cr = [r for r in ods_cells if r['Image'] == c]
                if not cr:
                    continue
                pos = [r for r in cr if r['Classification'] == 'Positive']
                allv = [r['DAB'] for r in cr if r['DAB'] is not None]
                areas = [r['Area'] for r in cr if r['Area'] is not None]
                posv = [r['DAB'] for r in pos if r['DAB'] is not None]
                if (abs(len(cr) - exp['cells']) <= max(5, int(round(0.05 * exp['cells'])))
                        and allv and _close(sum(allv) / len(allv), exp['mean_dab_all'], rel=0.08, abs_tol=0.015)
                        and posv and _close(sum(posv) / len(posv), exp['mean_dab_positive'], rel=0.08, abs_tol=0.02)
                        and areas and _close(sum(areas) / len(areas), exp['mean_nucleus_area'], rel=0.06, abs_tol=1.0)):
                    percase_ok += 1
            thr_ok = sum(1 for r in ods_cells if r['DAB'] is not None and ((r['Classification'] == 'Positive' and r['DAB'] >= 0.285) or (r['Classification'] == 'Negative' and r['DAB'] <= 0.315)))
            cells_score = (0.15 * (1.0 if len(ods_cells) else 0.0) + 0.20 * (1.0 if total_ok else 0.0)
                           + 0.20 * (meta_ok / max(n, 1)) + 0.30 * (percase_ok / 4.0)
                           + 0.15 * (thr_ok / max(n, 1)))
    score += 0.08 * cells_score

    cases_score = 0.0
    if 'Cases' in sheets:
        raw = sheets['Cases']
        hri, hm = _header_map(raw, ['CaseID', 'Image', 'Tissue', 'Total_Cells', 'Positive_Cells', 'Negative_Cells', 'Positive_Pct'])
        need = ['caseid', 'image', 'tissue', 'total_cells', 'positive_cells', 'negative_cells', 'positive_pct',
                'mean_dab_all', 'mean_dab_positive', 'mean_dab_negative']
        if all(k in hm for k in need):
            by_id = {}
            for row in raw[hri + 1:]:
                if not row or all(c.get('v') in (None, '') for c in row):
                    continue
                def cell(n):
                    idx = hm[n]
                    return row[idx] if idx < len(row) else {'v': None, 'f': None}
                cid = str(cell('caseid').get('v', '')).strip()
                if cid:
                    by_id[cid] = {k: cell(k) for k in need}
            form_tot = form_ok = 0
            val_tot = val_ok = 0
            for c in VALID_CASES:
                exp = cases[c]
                rec = by_id.get(exp['case_id'])
                if not rec:
                    form_tot += 7; val_tot += 7
                    continue
                for k in ['total_cells', 'positive_cells', 'negative_cells', 'positive_pct',
                          'mean_dab_all', 'mean_dab_positive', 'mean_dab_negative']:
                    form_tot += 1
                    if _has_formula(rec[k]):
                        form_ok += 1
                vals = {k: _cell_num(rec[k]) for k in need if k not in ('caseid', 'image', 'tissue')}
                checks = [
                    abs((vals['total_cells'] if vals['total_cells'] is not None else -999) - exp['cells']) <= max(5, int(round(0.05 * exp['cells']))),
                    abs((vals['positive_cells'] if vals['positive_cells'] is not None else -999) - exp['positive']) <= max(4, int(round(0.06 * exp['positive']))),
                    abs((vals['negative_cells'] if vals['negative_cells'] is not None else -999) - exp['negative']) <= max(4, int(round(0.06 * exp['negative']))),
                    abs((vals['positive_pct'] if vals['positive_pct'] is not None else -999) - exp['positive_pct']) <= 5.0,
                    _close(vals['mean_dab_all'], exp['mean_dab_all'], rel=0.08, abs_tol=0.015),
                    _close(vals['mean_dab_positive'], exp['mean_dab_positive'], rel=0.08, abs_tol=0.02),
                    _close(vals['mean_dab_negative'], exp['mean_dab_negative'], rel=0.15, abs_tol=0.012),
                ]
                val_tot += len(checks)
                val_ok += sum(1 for x in checks if x)
            cases_score = 0.4 * (form_ok / max(form_tot, 1)) + 0.6 * (val_ok / max(val_tot, 1))
    score += 0.06 * cases_score

    cohort_score = 0.0
    if 'Cohort' in sheets:
        cell_rows = sheets['Cohort']
        co = {}
        formula_map = {}
        for row in cell_rows[1:]:
            if not row:
                continue
            label = str(row[0].get('v', '')).strip()
            if not label:
                continue
            co[label] = row[1].get('v') if len(row) > 1 else None
            formula_map[label] = bool(len(row) > 1 and row[1].get('f'))
        exp_vals = {
            'Valid_Cases': cohort['valid_cases'],
            'Total_Cells': cohort['total_cells'],
            'Total_Positive_Cells': cohort['total_positive'],
            'Total_Negative_Cells': cohort['total_negative'],
            'Pooled_Positive_Pct': cohort['pooled_positive_pct'],
            'Mean_Case_Positive_Pct': cohort['mean_case_positive_pct'],
            'Highest_Positive_Pct': cohort['highest_positive_pct'],
            'Lowest_Positive_Pct': cohort['lowest_positive_pct'],
            'Mean_DAB_All_Across_Cells': cohort['mean_dab_all'],
        }
        checks = []
        for k, v in exp_vals.items():
            got = co.get(k)
            try:
                got = float(got)
            except Exception:
                got = None
            if k in ('Total_Cells', 'Total_Positive_Cells', 'Total_Negative_Cells'):
                ok = got is not None and abs(got - v) <= max(5, 0.05 * v)
            elif k.endswith('Pct'):
                ok = got is not None and abs(got - v) <= 5.0
            elif k == 'Mean_DAB_All_Across_Cells':
                ok = got is not None and _close(got, v, rel=0.08, abs_tol=0.015)
            elif k == 'Valid_Cases':
                ok = got is not None and abs(got - v) <= 0.01
            else:
                ok = _close(got, v, rel=0.08, abs_tol=0.015)
            checks.append(ok)
        checks.append(str(co.get('Highest_Case', '')).strip() == cohort['highest_case_id'])
        checks.append(str(co.get('Lowest_Case', '')).strip() == cohort['lowest_case_id'])
        formula_keys = ['Valid_Cases', 'Total_Cells', 'Total_Positive_Cells', 'Total_Negative_Cells',
                        'Pooled_Positive_Pct', 'Mean_Case_Positive_Pct', 'Highest_Positive_Pct',
                        'Lowest_Positive_Pct', 'Mean_DAB_All_Across_Cells']
        f_ok = sum(1 for k in formula_keys if formula_map.get(k))
        cohort_score = 0.65 * (sum(1 for x in checks if x) / len(checks)) + 0.35 * (f_ok / len(formula_keys))
    score += 0.05 * cohort_score

    chart_score = 0.0
    if charts:
        good = [c for c in charts if c.get('series', 0) >= 1]
        if good:
            chart_score = 0.6
            if any(('positive' in (c.get('title') or '').lower() or 'case' in (c.get('title') or '').lower()) for c in good):
                chart_score = 1.0
            elif any((c.get('title') or '').strip() for c in good):
                chart_score = 0.8
    score += 0.03 * chart_score

    qc_score = 0.0
    if 'QC' in sheets:
        vals = sheet_values(sheets, 'QC')
        checks = []
        r5 = None
        for row in vals:
            if len(row) >= 2 and (str(row[0]).strip() == 'P05' or str(row[1]).strip() == 'Case05'):
                r5 = [str(x).strip() if isinstance(x, str) else x for x in row]
                break
        checks.append(r5 is not None and len(r5) >= 4 and str(r5[2]).lower() == 'fail' and 'empty' in str(r5[3]).lower())
        has_v = has_e = False
        for row in vals:
            if len(row) >= 2:
                if 'valid' in str(row[0]).lower() and _cell_num(row[1]) == 4:
                    has_v = True
                if 'excluded' in str(row[0]).lower() and _cell_num(row[1]) == 1:
                    has_e = True
        checks += [has_v, has_e]
        n_rows = sum(1 for row in vals[1:] if len(row) >= 2 and (str(row[0]).startswith('P0') or str(row[1]).startswith('Case0')))
        checks.append(n_rows >= 5)
        qc_score = sum(1 for x in checks if x) / len(checks)
    score += 0.03 * qc_score

    # ---------------- E. Overlay PNG (0.05) ----------------
    png_score = 0.0
    png_bytes = await _bytes(f'{OUT_DIR}/qupath_overlay.png')
    if png_bytes:
        info = png_info(png_bytes)
        if info and info[0] >= 640 and info[1] >= 480:
            png_score += 0.35
        decoded = png_to_rgb(png_bytes)
        if decoded:
            w, h, rgb = decoded
            png_score += 0.10
            stats_all = rgb_region_stats(w, h, rgb, 0, 0, w, h)
            if stats_all:
                nonwhite = 1.0 - stats_all['white_frac']
                if nonwhite >= 0.04:
                    png_score += 0.25
                colored = stats_all['red_frac'] + stats_all['blue_frac'] + stats_all['green_frac']
                if colored >= 0.0015:
                    png_score += 0.25
                if stats_all['red_frac'] >= 0.0005 and stats_all['blue_frac'] >= 0.0005:
                    png_score += 0.05
    score += 0.05 * min(png_score, 1.0)

    # ---------------- F. Writer report ODT (0.15) ----------------
    odt_score = 0.0
    odt = await _bytes(f'{OUT_DIR}/ihc_report.odt')
    if odt:
        try:
            info = parse_odt(odt, expected_png=png_bytes)
            txt = info['text'] or ''
            low = txt.lower()
            head_ok = sum(1 for h in ['objective', 'methods', 'results', 'conclusions'] if h in low) / 4.0
            odt_score += 0.12 * head_ok
            table_best = 0.0
            for tbl in info['tables']:
                if not tbl:
                    continue
                header = ' | '.join(str(x).lower() for x in tbl[0])
                if 'caseid' not in header.replace(' ', '') or 'positive' not in header:
                    continue
                by_c = {}
                for row in tbl[1:]:
                    if not row:
                        continue
                    cid = str(row[0]).strip()
                    if cid:
                        by_c[cid] = row
                ok = tot = 0
                for c in VALID_CASES:
                    exp = cases[c]
                    row = by_c.get(exp['case_id'])
                    tot += 4
                    if row and len(row) >= 6:
                        nums = []
                        for x in row[1:]:
                            try:
                                nums.append(float(str(x).replace('%', '').replace(',', '').strip()))
                            except Exception:
                                nums.append(None)
                        if nums[1] is not None and _close(nums[1], exp['cells'], rel=0.05, abs_tol=5):
                            ok += 1
                        if nums[2] is not None and _close(nums[2], exp['positive'], rel=0.06, abs_tol=5):
                            ok += 1
                        if nums[3] is not None and _close(nums[3], exp['positive_pct'], rel=0.08, abs_tol=5.0):
                            ok += 1
                        if nums[4] is not None and _close(nums[4], exp['mean_dab_all'], rel=0.08, abs_tol=0.015):
                            ok += 1
                if tot:
                    table_best = max(table_best, ok / tot)
            odt_score += 0.26 * table_best
            ntot = nok = 0
            for c in VALID_CASES:
                exp = cases[c]
                for target, rel, ab in [(exp['positive_pct'], 0.08, 3.0),
                                        (exp['mean_dab_all'], 0.08, 0.015)]:
                    ntot += 1
                    if contains_number(txt, target, rel_tol=rel, abs_tol=ab):
                        nok += 1
                for key in [exp['case_id'], c]:
                    ntot += 1
                    if key.lower() in low:
                        nok += 1
            for target, rel, ab in [(cohort['total_cells'], 0.04, 5.0),
                                    (cohort['pooled_positive_pct'], 0.08, 3.0),
                                    (cohort['mean_case_positive_pct'], 0.08, 3.0),
                                    (cohort['highest_positive_pct'], 0.08, 3.0),
                                    (cohort['lowest_positive_pct'], 0.08, 3.0),
                                    (4.0, 0.0, 0.01)]:
                ntot += 1
                if contains_number(txt, target, rel_tol=rel, abs_tol=ab):
                    nok += 1
            for kw in ['case05', 'p05', 'empty_field', 'p04', 'p03']:
                ntot += 1
                if kw in low:
                    nok += 1
            odt_score += 0.32 * (nok / max(ntot, 1))
            mk = ['qupath', 'brightfield', 'dab', 'optical density', 'tissue detection', 'positive']
            odt_score += 0.16 * sum(1 for k in mk if k in low) / len(mk)
            imgs = [im for im in info.get('images', []) if im.get('size', 0) > 10000]
            if imgs and info.get('has_draw_image') and any((im.get('png') or (0, 0))[0] >= 600 for im in imgs):
                odt_score += 0.14
            elif imgs and info.get('has_draw_image'):
                odt_score += 0.09
        except Exception:
            odt_score = 0.0
    score += 0.15 * min(odt_score, 1.0)

    return [round(min(score, 1.0), 3)]
