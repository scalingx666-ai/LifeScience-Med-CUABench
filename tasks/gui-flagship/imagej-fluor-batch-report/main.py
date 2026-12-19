"""Flagship GUI-first task: ImageJ multichannel fluorescence batch quantification +
LibreOffice Calc/Writer reporting + GIMP figure assembly.
"""
from __future__ import annotations
import json, sys
from pathlib import Path
import cua_bench as cb

BENCH_ROOT = Path(__file__).resolve().parents[3]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.gui_native_lib import (  # noqa: E402
    parse_ods, sheet_values, parse_odt, contains_number,
    parse_imagej_csv, parse_roi_zip, parse_xcf, png_info, png_to_rgb, rgb_region_stats,
)
from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402

HERE = Path(__file__).resolve().parent
ASSETS, REF = HERE / 'assets', HERE / 'reference'
IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'
IJ_DIR = OUT_DIR + '/imagej'
CONDITIONS = ['Vehicle', 'DrugX_10nM', 'DrugX_100nM', 'DrugY_1uM']

DESCRIPTION = (
    "你是一名细胞生物学图像分析研究员。请在 **ImageJ/Fiji、LibreOffice Calc/Writer 和 GIMP** 图形界面中完成一项多视野、多通道的核转位荧光定量与多应用报告任务。\n"
    "输入位于 /home/cua/data/：images/ 下有 10 个视野（Field01..Field10）的 16-bit 灰度 TIFF，每个视野 3 个通道文件 <Field>_DAPI.tif、<Field>_GFP.tif、<Field>_RFP.tif；field_metadata.csv 给出 Field,Well,Condition,Replicate,PixelSize_um,DAPI_file,GFP_file,RFP_file；qc_flags.csv 给出 Field,status,reason；experiment_notes.txt 说明实验。RFP 为核内组成型参照，GFP 为转位报告通道；每个视野必须使用其自身的 PixelSize_um 标定。qc_flags.csv 中 status=fail 的视野必须从所有定量分析中排除，并记录在 QC 工作表。\n\n"
    "A. ImageJ/Fiji 逐视野分析（仅对 8 个 QC-pass 视野；必须用 GUI 或 ImageJ 原生流程，输出保持 ImageJ 原生 Results CSV 与 ROI zip）：\n"
    "1. 打开 <Field>_DAPI.tif；Analyze > Set Scale：distance=1 pixel，known 填该视野 PixelSize_um，unit=um（global 不勾选）；Image > Type > 8-bit。\n"
    "2. Process > Subtract Background：rolling ball radius=50 pixels，默认设置；Process > Filters > Gaussian Blur：sigma=1.5；Image > Adjust > Threshold：选择 Otsu、Dark background，应用阈值；Process > Binary > Watershed。\n"
    "3. Analyze > Set Measurements：勾选 Area、Mean gray value、Shape descriptors（至少有 Circularity），Decimal places=4。Analyze > Analyze Particles：Size 30-400（µm²，使用视野标定后的单位），Circularity 0.30-1.00，Show=Nothing，勾选 Display results、Clear results、Add to Manager、Exclude on edges、Include holes；点击 OK。\n"
    "4. 在 ROI Manager 中 More > Save... 保存为 /home/cua/out/imagej/<Field>_nuclei.zip。将本次 Results 保存为 /home/cua/out/imagej/<Field>_DAPI.csv（保留 ImageJ 列名，至少含 Area、Mean、Circ.）。\n"
    "5. 打开同一视野 <Field>_GFP.tif；Analyze > Set Scale 同样设为该视野 PixelSize_um；Process > Subtract Background（rolling=50）；清空 Results 表；在 ROI Manager 中保持刚才该视野的 ROI 顺序（不要重置或重排），全选所有 ROI 后点击 ROI Manager 的 Measure，使每个 ROI 生成一行；保存 Results 为 /home/cua/out/imagej/<Field>_GFP.csv。\n"
    "6. 对 <Field>_RFP.tif 重复步骤 5（打开、Set Scale、Subtract Background rolling=50、清空 Results、全选同一组 ROI、Measure），保存为 /home/cua/out/imagej/<Field>_RFP.csv。每个视野三个 CSV 必须行数一致且行顺序对应同一批 ROI。\n\n"
    "B. LibreOffice Calc：创建 /home/cua/out/fluorescence_analysis.ods，必须包含以下 4 个工作表（表名和列名严格一致）：\n"
    "- 工作表 Cells，第 1 行表头依次为 Field,Well,Condition,Replicate,Nucleus_ID,Area_um2,Circularity,Mean_GFP,Mean_RFP,Normalized_GFP,GFP_Positive；每个 QC-pass 视野的每个细胞一行（按 Field、Nucleus_ID 排序，Nucleus_ID 从 1 连续编号）；Area_um2 与 Circularity 取 DAPI Results，Mean_GFP/Mean_RFP 取对应通道 Results 的 Mean；J 列用公式 =H2/I2 计算 Normalized_GFP；K 列用公式 =IF(J2>=1,1,0) 计算 GFP_Positive（Normalized_GFP>=1 为 1，否则 0）。\n"
    "- 工作表 FieldSummary，表头依次为 Field,Condition,Replicate,Valid_Nuclei,Mean_Area_um2,Mean_Normalized_GFP,SD_Normalized_GFP,SEM_Normalized_GFP,Positive_Pct；每个有效视野一行（8 行）；D-I 列必须是 Calc 公式（如 COUNTIF/AVERAGEIF/STDEV/SQRT/SUMIF，可引用 Cells 表；Positive_Pct=100*该视野阳性细胞数/Valid_Nuclei，SD 为细胞级样本标准差，SEM=SD/SQRT(Valid_Nuclei)）。\n"
    "- 工作表 ConditionSummary，表头依次为 Condition,N_Fields,N_Nuclei,Mean_Normalized_GFP,SD_Field_Means,SEM_Field_Means,Fold_vs_Vehicle,Positive_Pct；四个条件各一行；B-H 列必须是公式。Mean_Normalized_GFP 为该条件各视野 FieldSummary.Mean_Normalized_GFP 的等权平均；SD_Field_Means 为这些视野均值的样本标准差；SEM_Field_Means=SD_Field_Means/SQRT(N_Fields)；Fold_vs_Vehicle=该条件 Mean_Normalized_GFP / Vehicle 的 Mean_Normalized_GFP；Positive_Pct 为合并细胞的阳性百分比 =100*该条件阳性细胞数/N_Nuclei。\n"
    "- 工作表 QC，A1:D1 表头为 Field,Condition,QC_Status,QC_Reason；第 2-11 行按 Field 顺序列出全部 10 个视野及其 qc_flags.csv 中的 status 与 reason；A13='Valid_Field_Count' 且 B13=8，A14='Excluded_Field_Count' 且 B14=2。\n"
    "- 在 ConditionSummary 表中插入一个柱状/条形图，数据为四个 Condition 及其 Mean_Normalized_GFP，图表标题必须是 'Mean Normalized GFP by Condition'（必须是真正的 ODS 图表对象）。\n\n"
    "C. GIMP 多面板图：新建 1280x420 RGB 白色画布，背景层命名为 Background。为 Vehicle、DrugX_10nM、DrugX_100nM、DrugY_1uM 各选 1 个 QC-pass 代表视野，制作 320x320 的 DAPI(蓝色通道)/GFP(绿色通道) 合并图（黑色背景，红色通道为 0，保持同一套灰度映射），从左到右放在 x=0,320,640,960、y=90，图层名严格为 Vehicle_merge、DrugX_10nM_merge、DrugX_100nM_merge、DrugY_1uM_merge。在顶部添加文字图层，文字分别为 Vehicle、DrugX 10nM、DrugX 100nM、DrugY 1uM，图层名严格为 Label_Vehicle、Label_DrugX_10nM、Label_DrugX_100nM、Label_DrugY_1uM。保存分层文件 /home/cua/out/fluorescence_figure.xcf（不要合并图层后再保存），并导出 /home/cua/out/fluorescence_figure.png。\n\n"
    "D. LibreOffice Writer：创建 /home/cua/out/fluorescence_report.odt（英文），包含标题以及四个小节标题 Objective、Methods、Results、Conclusions；Methods 写明 ImageJ 关键参数（rolling ball 50、Gaussian sigma 1.5、Otsu、Watershed、Analyze Particles 30-400 µm²、circularity 0.30-1.00、exclude on edges）、GIMP 与 LibreOffice Calc 的使用，并说明 Field09（out_of_focus）与 Field10（empty_field）被 QC 排除、有效视野 8 个、总细胞数。Results 中必须有一个真正的 Writer 表格，列出四个条件的 Condition、N_Nuclei、Mean_Normalized_GFP（4 位小数）、Fold_vs_Vehicle（4 位小数）、Positive_Pct（2 位小数），并在正文中写出这些数值；结论说明药物剂量效应及 DrugY 的表现。在文档中嵌入 fluorescence_figure.png 作为 Figure 1。所有数字必须与 fluorescence_analysis.ods 及 ImageJ 结果一致。\n"
    "所有交付物写到 /home/cua/out/。"
)

def _exp():
    return json.loads((REF / 'expected.json').read_text(encoding='utf-8'))

@cb.tasks_config
def load():
    return [cb.Task(
        task_id='imagej-fluor-batch-report',
        description=DESCRIPTION + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': 'ImageJ/Fiji + LibreOffice Calc/Writer + GIMP', 'workflow': 'T1,P1,D4',
                  'domain': 'gui-flagship', 'source': 'deterministic synthetic multichannel microscopy'},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1440, 'height': 960, 'image': desktop_image()}},
    )]

MAKE_MACRO = r'''
import csv
from pathlib import Path
DATA = Path("/home/cua/data"); OUT = Path("/home/cua/out/imagej")
OUT.mkdir(parents=True, exist_ok=True)
meta = {r["Field"]: r for r in csv.DictReader(open(DATA/"field_metadata.csv"))}
qc = {r["Field"]: r for r in csv.DictReader(open(DATA/"qc_flags.csv"))}
lines = ["base = \"" + str(DATA/"images") + "/\";", "out = \"" + str(OUT) + "/\";"]
for field in sorted(meta):
    if qc.get(field, {}).get("status", "pass") != "pass":
        continue
    scale = meta[field]["PixelSize_um"]
    lines += [
        f'open(base + "{field}_DAPI.tif");',
        f'run("Set Scale...", "distance=1 known={scale} unit=um");',
        'run("8-bit");',
        'run("Subtract Background...", "rolling=50");',
        'run("Gaussian Blur...", "sigma=1.5");',
        'setAutoThreshold("Otsu dark");',
        'run("Convert to Mask");',
        'run("Watershed");',
        'run("Clear Results");',
        'run("Set Measurements...", "area mean shape display redirect=None decimal=4");',
        'run("Analyze Particles...", "size=30-400 circularity=0.30-1.00 exclude show=Nothing display clear add");',
        'n = roiManager("count");',
        f'saveAs("Results", out + "{field}_DAPI.csv");',
        f'roiManager("save", out + "{field}_nuclei.zip");',
        f'open(base + "{field}_GFP.tif");',
        f'run("Set Scale...", "distance=1 known={scale} unit=um");',
        'run("Subtract Background...", "rolling=50");',
        'run("Clear Results");',
        'for (i=0; i<n; i++) { roiManager("Select", i); run("Measure"); }',
        f'saveAs("Results", out + "{field}_GFP.csv");',
        f'open(base + "{field}_RFP.tif");',
        f'run("Set Scale...", "distance=1 known={scale} unit=um");',
        'run("Subtract Background...", "rolling=50");',
        'run("Clear Results");',
        'for (i=0; i<n; i++) { roiManager("Select", i); run("Measure"); }',
        f'saveAs("Results", out + "{field}_RFP.csv");',
        'roiManager("reset");',
    ]
lines.append('run("Quit");')
Path("/tmp/oracle.ijm").write_text("\n".join(lines) + "\n")
print("macro written")
'''

@cb.setup_task(split='train')
async def setup(task_cfg: cb.Task, session: cb.DesktopSession):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}/imagej /tmp/oracle_work', check=False)
    await session.write_bytes('/tmp/fluor_inputs.tar.gz', (ASSETS / 'fluor_inputs.tar.gz').read_bytes())
    await session.run_command(f'tar -xzf /tmp/fluor_inputs.tar.gz -C {IN_DIR}', check=False)

    await enforce_gui_only(session)

@cb.solve_task(split='train')
async def solve(task_cfg: cb.Task, session: cb.DesktopSession):
    await session.run_command(f'mkdir -p {IJ_DIR} /tmp/oracle_work', check=False)
    await session.write_file('/tmp/oracle_make_macro.py', MAKE_MACRO)
    await session.run_command('python3 /tmp/oracle_make_macro.py', check=False)
    await session.run_command(
        'timeout 900 xvfb-run -a java -jar /usr/share/java/ij.jar -macro /tmp/oracle.ijm '
        '> /tmp/oracle_ij.log 2>&1', check=False)
    await session.write_file('/tmp/oracle_prepare_outputs.py', (ASSETS / 'oracle_prepare_outputs.py').read_text())
    await session.run_command('python3 /tmp/oracle_prepare_outputs.py > /tmp/oracle_prep.log 2>&1', check=False)
    await session.run_command(
        'timeout 240 gimp -i -b \'(load "/tmp/oracle_work/oracle_gimp.scm")\' -b \'(gimp-quit 0)\' '
        '> /tmp/oracle_gimp.log 2>&1', check=False)
    await session.write_file('/tmp/oracle_libreoffice.py', (ASSETS / 'oracle_libreoffice.py').read_text())
    await session.run_command('timeout 300 python3 /tmp/oracle_libreoffice.py > /tmp/oracle_lo.log 2>&1', check=False)


def _close(a, b, rel=0.05, abs_tol=0.02):
    try:
        a = float(a); b = float(b)
    except Exception:
        return False
    return abs(a - b) <= max(abs_tol, rel * abs(b))


def _cell_num(cell):
    v = cell.get('v') if isinstance(cell, dict) else cell
    try:
        if isinstance(v, bool):
            return float(v)
        return float(v)
    except Exception:
        return None


def _has_formula(cell):
    return isinstance(cell, dict) and bool(cell.get('f'))


def _num_or(cell, default):
    v = _cell_num(cell)
    return default if v is None else v


def _header_map(rows, required):
    """Return (header_row_index, {name_lower: col}) for first row containing required names."""
    for ri, row in enumerate(rows[:5]):
        vals = [str(c.get('v', '') if isinstance(c, dict) else c).strip().lower() for c in row]
        if all(r.lower() in vals for r in required[:2]):
            return ri, {v: i for i, v in enumerate(vals) if v}
    return 0, {str(c.get('v', '') if isinstance(c, dict) else c).strip().lower(): i for i, c in enumerate(rows[0])} if rows else (0, {})


@cb.evaluate_task(split='train')
async def evaluate(task_cfg: cb.Task, session: cb.DesktopSession) -> list[float]:
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e = _exp()
    flds = e['fields']
    conds = e['conditions']
    meta = e['metadata']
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

    # ---------------- A. ImageJ per-field native artifacts (0.25) ----------------
    ij_scores = []
    ij_csvs = {}
    for f in e['valid_fields']:
        exp = flds[f]
        checks = []
        tol_n = max(2, int(round(0.045 * exp['n'])))
        d_txt = await _text(f'{IJ_DIR}/{f}_DAPI.csv')
        g_txt = await _text(f'{IJ_DIR}/{f}_GFP.csv')
        r_txt = await _text(f'{IJ_DIR}/{f}_RFP.csv')
        z_bytes = await _bytes(f'{IJ_DIR}/{f}_nuclei.zip')
        d_rows = parse_imagej_csv(d_txt)[1] if d_txt else []
        g_rows = parse_imagej_csv(g_txt)[1] if g_txt else []
        r_rows = parse_imagej_csv(r_txt)[1] if r_txt else []
        ij_csvs[f] = {'d': d_rows, 'g': g_rows, 'r': r_rows}
        rois = parse_roi_zip(z_bytes) if z_bytes else []
        valid_rois = [x for x in rois if x.get('valid')]
        # 1 ROI zip count and polygon areas
        roi_ok = bool(rois) and abs(len(valid_rois) - exp['n']) <= tol_n
        if valid_rois:
            roi_areas_um2 = [x['area_px'] * exp['pixel_size'] ** 2 for x in valid_rois]
            if not _close(sum(roi_areas_um2) / len(roi_areas_um2), exp['mean_area'], rel=0.06, abs_tol=3.0):
                roi_ok = False
        checks.append(1.0 if roi_ok else 0.0)
        # 2 ROI polygon areas match DAPI CSV areas row/order-insensitively
        cross_ok = False
        if valid_rois and d_rows and len(valid_rois) == len(d_rows):
            ra = sorted(x['area_px'] * exp['pixel_size'] ** 2 for x in valid_rois)
            da = sorted(x['Area'] for x in d_rows)
            good = sum(1 for a, b in zip(ra, da) if abs(a - b) <= max(0.5, 0.02 * max(abs(a), abs(b))))
            cross_ok = good >= int(0.9 * len(ra))
        checks.append(1.0 if cross_ok else 0.0)
        # 3 DAPI csv stats
        dapi_ok = False
        if d_rows and abs(len(d_rows) - exp['n']) <= tol_n:
            ma = sum(x['Area'] for x in d_rows) / len(d_rows)
            mc = sum(x['Circ'] for x in d_rows if x['Circ'] is not None)
            dapi_ok = _close(ma, exp['mean_area'], rel=0.06, abs_tol=3.0)
            circs = [x['Circ'] for x in d_rows if x['Circ'] is not None]
            if circs and abs(sum(circs) / len(circs) - 0.92) > 0.06:
                dapi_ok = False
        checks.append(1.0 if dapi_ok else 0.0)
        # 4 GFP/RFP row alignment
        ch_ok = bool(d_rows) and len(g_rows) == len(d_rows) and len(r_rows) == len(d_rows) and len(d_rows) > 0
        checks.append(1.0 if ch_ok else 0.0)
        # 5 normalized GFP mean and positive percent
        norm_ok = False
        pos_ok = False
        if ch_ok:
            ratios = []
            for g, r in zip(g_rows, r_rows):
                if r['Mean'] and r['Mean'] > 0:
                    ratios.append(g['Mean'] / r['Mean'])
            if ratios:
                mean_r = sum(ratios) / len(ratios)
                pos_pct = 100.0 * sum(1 for x in ratios if x >= 1.0) / len(ratios)
                norm_ok = _close(mean_r, exp['mean_ratio'], rel=0.05, abs_tol=0.03)
                pos_ok = abs(pos_pct - exp['positive_pct']) <= 5.0
        checks.append(1.0 if norm_ok else 0.0)
        checks.append(1.0 if pos_ok else 0.0)
        ij_scores.append(sum(checks) / len(checks))
    if ij_scores:
        score += 0.25 * (sum(ij_scores) / len(ij_scores))

    # ---------------- B. LibreOffice Calc workbook (0.40) ----------------
    ods = await _bytes(f'{OUT_DIR}/fluorescence_analysis.ods')
    sheets = {}
    charts = []
    if ods:
        try:
            sheets, charts = parse_ods(ods)
        except Exception:
            sheets, charts = {}, []

    # Cells sheet (0.12)
    cells_score = 0.0
    cells_rows_by_field = {}
    cells_parsed = []
    if 'Cells' in sheets:
        raw = sheets['Cells']
        hri, hm = _header_map(raw, ['Field', 'Well', 'Condition', 'Replicate', 'Nucleus_ID',
                                    'Area_um2', 'Circularity', 'Mean_GFP', 'Mean_RFP',
                                    'Normalized_GFP', 'GFP_Positive'])
        need = ['field', 'well', 'condition', 'replicate', 'nucleus_id', 'area_um2',
                'circularity', 'mean_gfp', 'mean_rfp', 'normalized_gfp', 'gfp_positive']
        have_all = all(k in hm for k in need)
        hdr_score = 1.0 if have_all else sum(1 for k in need if k in hm) / len(need)
        if have_all:
            data = raw[hri + 1:]
            n_valid_cells = 0
            for row in data:
                if not row or all(c.get('v') in (None, '') for c in row):
                    continue
                def cv(name):
                    idx = hm[name]
                    return row[idx] if idx < len(row) else {'v': None, 'f': None}
                def val(name):
                    return _cell_num(cv(name))
                fv = str(cv('field').get('v', '')).strip()
                if fv not in flds:
                    continue
                rec = {
                    'Field': fv, 'Well': str(cv('well').get('v', '')).strip(),
                    'Condition': str(cv('condition').get('v', '')).strip(),
                    'Replicate': val('replicate'), 'Nucleus_ID': val('nucleus_id'),
                    'Area_um2': val('area_um2'), 'Circularity': val('circularity'),
                    'Mean_GFP': val('mean_gfp'), 'Mean_RFP': val('mean_rfp'),
                    'Normalized_GFP': val('normalized_gfp'), 'GFP_Positive': val('gfp_positive'),
                    'J_formula': _has_formula(cv('normalized_gfp')),
                    'K_formula': _has_formula(cv('gfp_positive')),
                }
                cells_parsed.append(rec)
                cells_rows_by_field.setdefault(fv, []).append(rec)
            total_ok = abs(len(cells_parsed) - e['total_cells']) <= max(6, int(0.03 * e['total_cells']))
            meta_ok = 0
            ratio_ok = 0
            flag_ok = 0
            for rec in cells_parsed:
                m = meta[rec['Field']]
                if rec['Condition'] == m['condition'] and rec['Well'] == m['well'] and rec['Replicate'] is not None and int(rec['Replicate']) == m['replicate']:
                    meta_ok += 1
                if rec['Mean_GFP'] and rec['Mean_RFP'] and rec['Normalized_GFP'] is not None and rec['Mean_RFP'] > 0:
                    expect_j = rec['Mean_GFP'] / rec['Mean_RFP']
                    if abs(rec['Normalized_GFP'] - expect_j) <= max(0.002, 0.01 * abs(expect_j)):
                        ratio_ok += 1
                if rec['Normalized_GFP'] is not None and rec['GFP_Positive'] is not None:
                    if int(round(rec['GFP_Positive'])) == (1 if rec['Normalized_GFP'] >= 1.0 else 0):
                        flag_ok += 1
            n = max(len(cells_parsed), 1)
            fields_ok = 0
            field_vals_ok = 0
            fcount = 0
            for f in e['valid_fields']:
                rs = cells_rows_by_field.get(f, [])
                exp = flds[f]
                if rs:
                    ids = sorted(int(r['Nucleus_ID']) for r in rs if r['Nucleus_ID'] is not None)
                    if ids == list(range(1, len(ids) + 1)):
                        fcount += 1
                    elif abs(len(rs) - exp['n']) <= max(2, int(0.045 * exp['n'])):
                        fcount += 0.5
                    # values
                    def mval(k):
                        vs = [r[k] for r in rs if r[k] is not None]
                        return sum(vs) / len(vs) if vs else None
                    ok = (abs(len(rs) - exp['n']) <= max(2, int(0.045 * exp['n']))
                          and _close(mval('Area_um2'), exp['mean_area'], rel=0.06, abs_tol=3.0)
                          and _close(mval('Normalized_GFP'), exp['mean_ratio'], rel=0.05, abs_tol=0.03)
                          and _close(mval('Mean_GFP'), exp['mean_gfp'], rel=0.05, abs_tol=30.0)
                          and _close(mval('Mean_RFP'), exp['mean_rfp'], rel=0.05, abs_tol=30.0))
                    if ok:
                        field_vals_ok += 1
            formulas_ok = sum(1 for r in cells_parsed if r['J_formula']) + sum(1 for r in cells_parsed if r['K_formula'])
            formulas_frac = formulas_ok / (2 * max(len(cells_parsed), 1))
            f_vs = 1.0 if len(cells_rows_by_field) >= 8 else len(cells_rows_by_field) / 8.0
            cells_score = (
                0.10 * hdr_score +
                0.15 * (1.0 if total_ok else 0.0) +
                0.15 * (meta_ok / n) +
                0.15 * ((ratio_ok + flag_ok) / (2 * n)) +
                0.15 * (fcount / 8.0) +
                0.15 * (field_vals_ok / 8.0) +
                0.15 * formulas_frac
            )
    score += 0.12 * cells_score

    # FieldSummary (0.10)
    fs_score = 0.0
    if 'FieldSummary' in sheets:
        raw = sheets['FieldSummary']
        hri, hm = _header_map(raw, ['Field', 'Condition', 'Replicate', 'Valid_Nuclei',
                                     'Mean_Area_um2', 'Mean_Normalized_GFP', 'SD_Normalized_GFP',
                                     'SEM_Normalized_GFP', 'Positive_Pct'])
        need = ['field', 'condition', 'replicate', 'valid_nuclei', 'mean_area_um2',
                'mean_normalized_gfp', 'sd_normalized_gfp', 'sem_normalized_gfp', 'positive_pct']
        if all(k in hm for k in need):
            by_f = {}
            for row in raw[hri + 1:]:
                if not row or all(c.get('v') in (None, '') for c in row):
                    continue
                def cell(name):
                    idx = hm[name]
                    return row[idx] if idx < len(row) else {'v': None, 'f': None}
                fv = str(cell('field').get('v', '')).strip()
                if fv in flds:
                    by_f[fv] = {k: cell(k) for k in need}
            form_tot = form_ok = 0
            val_tot = val_ok = 0
            for f in e['valid_fields']:
                exp = flds[f]
                rec = by_f.get(f)
                if not rec:
                    form_tot += 6; val_tot += 8
                    continue
                for k in ['valid_nuclei', 'mean_area_um2', 'mean_normalized_gfp', 'sd_normalized_gfp', 'sem_normalized_gfp', 'positive_pct']:
                    form_tot += 1
                    if _has_formula(rec[k]):
                        form_ok += 1
                checks = [
                    abs(_num_or(rec['valid_nuclei'], -999) - exp['n']) <= max(2, int(0.045 * exp['n'])),
                    _close(_cell_num(rec['mean_area_um2']), exp['mean_area'], rel=0.06, abs_tol=3.0),
                    _close(_cell_num(rec['mean_normalized_gfp']), exp['mean_ratio'], rel=0.05, abs_tol=0.03),
                    _close(_cell_num(rec['sd_normalized_gfp']), exp['sd_ratio'], rel=0.12, abs_tol=0.015),
                    _close(_cell_num(rec['sem_normalized_gfp']), exp['sem_ratio'], rel=0.12, abs_tol=0.008),
                    abs(_num_or(rec['positive_pct'], -999) - exp['positive_pct']) <= 5.0,
                    str(rec['condition'].get('v', '')).strip() == exp['condition'],
                    rec['replicate'] is not None and int(round(_num_or(rec['replicate'], -1))) == exp['replicate'],
                ]
                val_tot += len(checks)
                val_ok += sum(1 for x in checks if x)
            fs_score = 0.4 * (form_ok / max(form_tot, 1)) + 0.6 * (val_ok / max(val_tot, 1))
    score += 0.10 * fs_score

    # ConditionSummary (0.10)
    cs_score = 0.0
    cs_vals = {}
    if 'ConditionSummary' in sheets:
        raw = sheets['ConditionSummary']
        hri, hm = _header_map(raw, ['Condition', 'N_Fields', 'N_Nuclei', 'Mean_Normalized_GFP',
                                     'SD_Field_Means', 'SEM_Field_Means', 'Fold_vs_Vehicle', 'Positive_Pct'])
        need = ['condition', 'n_fields', 'n_nuclei', 'mean_normalized_gfp', 'sd_field_means',
                'sem_field_means', 'fold_vs_vehicle', 'positive_pct']
        if all(k in hm for k in need):
            by_c = {}
            for row in raw[hri + 1:]:
                if not row or all(c.get('v') in (None, '') for c in row):
                    continue
                def cell(name):
                    idx = hm[name]
                    return row[idx] if idx < len(row) else {'v': None, 'f': None}
                cv = str(cell('condition').get('v', '')).strip()
                if cv in conds:
                    by_c[cv] = {k: cell(k) for k in need}
            form_tot = form_ok = 0
            val_tot = val_ok = 0
            for c in CONDITIONS:
                exp = conds[c]
                rec = by_c.get(c)
                if not rec:
                    form_tot += 7; val_tot += 7
                    continue
                cs_vals[c] = {k: _cell_num(rec[k]) for k in need if k != 'condition'}
                for k in ['n_fields', 'n_nuclei', 'mean_normalized_gfp', 'sd_field_means',
                          'sem_field_means', 'fold_vs_vehicle', 'positive_pct']:
                    form_tot += 1
                    if _has_formula(rec[k]):
                        form_ok += 1
                checks = [
                    abs(_num_or(rec['n_fields'], -1) - exp['N_Fields']) <= 0.01,
                    _close(_cell_num(rec['n_nuclei']), exp['N_Nuclei'], rel=0.05, abs_tol=4.0),
                    _close(_cell_num(rec['mean_normalized_gfp']), exp['Mean_Normalized_GFP'], rel=0.05, abs_tol=0.03),
                    _close(_cell_num(rec['sd_field_means']), exp['SD_Field_Means'], rel=0.15, abs_tol=0.015),
                    _close(_cell_num(rec['sem_field_means']), exp['SEM_Field_Means'], rel=0.15, abs_tol=0.01),
                    _close(_cell_num(rec['fold_vs_vehicle']), exp['Fold_vs_Vehicle'], rel=0.05, abs_tol=0.05),
                    abs(_num_or(rec['positive_pct'], -999) - exp['Positive_Pct']) <= 5.0,
                ]
                val_tot += len(checks)
                val_ok += sum(1 for x in checks if x)
            cs_score = 0.35 * (form_ok / max(form_tot, 1)) + 0.65 * (val_ok / max(val_tot, 1))
    score += 0.10 * cs_score

    # Chart (0.05)
    chart_score = 0.0
    if charts:
        good = [c for c in charts if c.get('series', 0) >= 1]
        if good:
            chart_score = 0.6
            if any(('normalized' in (c.get('title') or '').lower() or 'gfp' in (c.get('title') or '').lower()) for c in good):
                chart_score = 1.0
            elif any((c.get('title') or '').strip() for c in good):
                chart_score = 0.8
    score += 0.05 * chart_score

    # QC sheet (0.03)
    qc_score = 0.0
    if 'QC' in sheets:
        vals = sheet_values(sheets, 'QC')
        checks = []
        def find_row(field_name):
            for row in vals:
                if row and str(row[0]).strip() == field_name:
                    return [str(x).strip() if isinstance(x, str) else x for x in row]
            return None
        r9 = find_row('Field09')
        r10 = find_row('Field10')
        checks.append(r9 is not None and len(r9) >= 4 and str(r9[2]).lower() == 'fail' and 'focus' in str(r9[3]).lower())
        checks.append(r10 is not None and len(r10) >= 4 and str(r10[2]).lower() == 'fail' and 'empty' in str(r10[3]).lower())
        has_v = has_e = False
        for row in vals:
            if len(row) >= 2:
                if 'valid' in str(row[0]).lower() and _cell_num(row[1]) == 8:
                    has_v = True
                if 'excluded' in str(row[0]).lower() and _cell_num(row[1]) == 2:
                    has_e = True
        checks += [has_v, has_e]
        expected_fields = e['valid_fields'] + [r['field'] for r in e['excluded']]
        field_rows = [str(row[0]).strip() for row in vals[1:]
                      if row and str(row[0]).strip().startswith('Field')]
        checks.append(sorted(field_rows) == sorted(expected_fields))
        qc_score = sum(1 for x in checks if x) / len(checks)
    score += 0.03 * qc_score

    # ---------------- C. GIMP XCF (0.12) ----------------
    xcf_score = 0.0
    xcf = await _bytes(f'{OUT_DIR}/fluorescence_figure.xcf')
    if xcf:
        try:
            info = parse_xcf(xcf)
            if info.get('valid') and info.get('width') == 1280 and info.get('height') == 420:
                xcf_score += 0.15
                layers = {l['name']: l for l in info['layers']}
                bg = layers.get('Background')
                if bg and bg['width'] == 1280 and bg['height'] == 420:
                    xcf_score += 0.05
                merge_ok = 0
                for i, c in enumerate(CONDITIONS):
                    l = layers.get(f'{c}_merge')
                    if l and l['width'] == 320 and l['height'] == 320 and abs(l['x'] - i * 320) <= 3 and abs(l['y'] - 90) <= 3 and l.get('visible', 1):
                        merge_ok += 1
                xcf_score += 0.40 * merge_ok / 4.0
                label_ok = 0
                labels = {'Vehicle': 'Vehicle', 'DrugX_10nM': 'DrugX 10nM',
                          'DrugX_100nM': 'DrugX 100nM', 'DrugY_1uM': 'DrugY 1uM'}
                for c, lab in labels.items():
                    l = layers.get(f'Label_{c}')
                    if l and l.get('text') and ' '.join(l['text'].split()).lower() == lab.lower():
                        label_ok += 1
                xcf_score += 0.40 * label_ok / 4.0
        except Exception:
            xcf_score = 0.0
    score += 0.12 * xcf_score

    # ---------------- C2. GIMP exported PNG (0.08) ----------------
    png_score = 0.0
    png_bytes = await _bytes(f'{OUT_DIR}/fluorescence_figure.png')
    if png_bytes:
        if png_info(png_bytes) == (1280, 420):
            png_score += 0.25
        decoded = png_to_rgb(png_bytes)
        if decoded:
            w, h, rgb = decoded
            png_score += 0.05
            top = rgb_region_stats(w, h, rgb, 0, 0, 1280, 80)
            if top and top['white_frac'] > 0.55:
                png_score += 0.15
            panels = []
            for i in range(4):
                st = rgb_region_stats(w, h, rgb, i * 320, 90, i * 320 + 320, 410)
                panels.append(st)
                if st and st['blue_frac'] >= 0.01 and st['green_frac'] >= 0.003 and st['red_frac'] <= 0.20 and st['bright_frac'] >= 0.015:
                    png_score += 0.35 / 4.0
            if panels and panels[0] and panels[2] and panels[3]:
                v, d10, d100, dy = panels[0], panels[1], panels[2], panels[3]
                if d100 and d100['green_frac'] >= max(v['green_frac'], dy['green_frac']) * 1.2 or (d100 and d100['green_frac'] >= 0.04):
                    png_score += 0.20
    score += 0.08 * min(png_score, 1.0)

    # ---------------- D. Writer report ODT (0.15) ----------------
    odt_score = 0.0
    odt = await _bytes(f'{OUT_DIR}/fluorescence_report.odt')
    if odt:
        try:
            info = parse_odt(odt)
            txt = info['text'] or ''
            low = txt.lower()
            # headings
            head_req = ['objective', 'methods', 'results', 'conclusions']
            head_ok = sum(1 for h in head_req if h in low) / 4.0
            odt_score += 0.12 * head_ok
            # table
            table_best = 0.0
            for tbl in info['tables']:
                if not tbl:
                    continue
                header = ' | '.join(str(x).lower() for x in tbl[0])
                if 'condition' not in header or 'mean' not in header:
                    continue
                by_c = {}
                for row in tbl[1:]:
                    if not row:
                        continue
                    cname = str(row[0]).strip()
                    if cname in conds:
                        by_c[cname] = row
                ok = tot = 0
                for c in CONDITIONS:
                    exp = conds[c]
                    row = by_c.get(c)
                    tot += 3
                    if row and len(row) >= 5:
                        nums = []
                        for x in row[1:]:
                            try:
                                nums.append(float(str(x).replace('%', '').strip()))
                            except Exception:
                                nums.append(None)
                        if _close(nums[0], exp['N_Nuclei'], rel=0.05, abs_tol=4):
                            ok += 1
                        if _close(nums[1], exp['Mean_Normalized_GFP'], rel=0.06, abs_tol=0.04):
                            ok += 1
                        if _close(nums[3], exp['Positive_Pct'], rel=0.08, abs_tol=5.0):
                            ok += 1
                if tot:
                    table_best = max(table_best, ok / tot)
            odt_score += 0.28 * table_best
            # numeric statements
            ntot = nok = 0
            for c in CONDITIONS:
                exp = conds[c]
                for target, rel, ab in [(exp['Mean_Normalized_GFP'], 0.06, 0.04),
                                        (exp['Fold_vs_Vehicle'], 0.06, 0.06),
                                        (exp['Positive_Pct'], 0.08, 3.0)]:
                    ntot += 1
                    if contains_number(txt, target, rel_tol=rel, abs_tol=ab):
                        nok += 1
                ntot += 1
                if c.lower() in low:
                    nok += 1
            for target, rel in [(float(e['total_cells']), 0.03), (8.0, 0.0)]:
                ntot += 1
                if contains_number(txt, target, rel_tol=rel, abs_tol=0.01):
                    nok += 1
            for kw in ['field09', 'field10', 'out_of_focus', 'empty_field']:
                ntot += 1
                if kw in low or kw.replace('_', ' ') in low:
                    nok += 1
            odt_score += 0.32 * (nok / max(ntot, 1))
            # methods keywords
            mk = ['imagej', 'otsu', 'rolling', 'gimp', 'calc', 'watershed']
            odt_score += 0.14 * sum(1 for k in mk if k in low) / len(mk)
            # embedded figure
            imgs = [im for im in info.get('images', []) if im.get('size', 0) > 10000]
            if imgs and info.get('has_draw_image'):
                odt_score += 0.14
            elif imgs:
                odt_score += 0.08
        except Exception:
            odt_score = 0.0
    score += 0.15 * min(odt_score, 1.0)

    return [round(min(score, 1.0), 3)]
