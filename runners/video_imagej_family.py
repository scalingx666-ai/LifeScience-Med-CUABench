"""Video-derived ImageJ task family: config-driven GUI/native checker + oracle."""
from __future__ import annotations
import json, sys
import math
from pathlib import Path
try:
    import cua_bench as cb
except Exception:  # allow container-side oracle/expected builders
    class _DummyCB:
        pass
    cb = _DummyCB()  # type: ignore

BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.gui_native_lib import parse_ods, sheet_values, parse_odt, parse_imagej_csv, parse_roi_zip, png_info, png_to_rgb, rgb_region_stats  # noqa: E402
from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402
from runners.video_common import close  # noqa: E402
from runners.native_checks import imagej_match, paired_channels

IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'
IJ_DIR = OUT_DIR + '/imagej'
ROI_DIR = OUT_DIR + '/imagej'

SPECS = {
    'count': {'cols': ['Field', 'N_Objects', 'Mean_Area', 'Mean_Circ'], 'num': ['N_Objects', 'Mean_Area', 'Mean_Circ'], 'roi': True},
    'batch': {'cols': ['Field', 'N_Objects', 'Mean_Area', 'Mean_Circ'], 'num': ['N_Objects', 'Mean_Area', 'Mean_Circ'], 'roi': True},
    'confluence': {'cols': ['Field', 'Area_Fraction', 'N_Objects'], 'num': ['Area_Fraction', 'N_Objects'], 'roi': True},
    'scale': {'cols': ['Field', 'N_Objects', 'Mean_Area_um2', 'Density_per_mm2'], 'num': ['N_Objects', 'Mean_Area_um2', 'Density_per_mm2'], 'roi': True},
    'intensity': {'cols': ['Field', 'Area_Fraction', 'Mean_Intensity'], 'num': ['Area_Fraction', 'Mean_Intensity'], 'roi': False},
    'roi_intensity': {'cols': ['ROI_ID', 'Field', 'Mean_Intensity', 'Area_um2'], 'num': ['Mean_Intensity', 'Area_um2'], 'roi': True},
    'ratio': {'cols': ['Field', 'N_Cells', 'Mean_Ratio', 'SD_Ratio'], 'num': ['N_Cells', 'Mean_Ratio', 'SD_Ratio'], 'roi': True},
}

def load_task(here: Path, cfg: dict):
    return [cb.Task(
        task_id=cfg['task_id'], description=cfg['description'] + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': cfg.get('software', 'ImageJ/Fiji + LibreOffice Calc/Writer'),
                  'workflow': 'video-derived', 'domain': 'video-bio',
                  'source_video': cfg.get('source', {}).get('bvid', '')},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1280, 'height': 900, 'image': desktop_image()}},
    )]

async def setup_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}/imagej {OUT_DIR}/rois /tmp/voracle', check=False)
    await session.write_bytes('/tmp/inputs.tar.gz', (here / 'assets' / 'inputs.tar.gz').read_bytes())
    await session.run_command(f'tar -xzf /tmp/inputs.tar.gz -C {IN_DIR}', check=False)

    await enforce_gui_only(session)
def _macro_maker_source(cfg):
    return r'''
import csv, json
from pathlib import Path
CFG = __CFG__
DATA = Path('/home/cua/data'); OUT = Path('/home/cua/out/imagej')
OUT.mkdir(parents=True, exist_ok=True)
fields = list(csv.DictReader(open(DATA/'fields.csv', newline='')))
valid = [f for f in fields if (f.get('QC_Status') or 'pass').strip().lower() != 'fail']
rois = []
if (DATA/'rois.csv').exists():
    rois = list(csv.DictReader(open(DATA/'rois.csv', newline='')))
variant = CFG['variant']
lines = ['base = "/home/cua/data/";', 'out = "/home/cua/out/imagej/";', 'File.makeDirectory(out);']
def scale_line(f):
    s = f.get('PixelSize_um') or '0.5'
    return f'run("Set Scale...", "distance=1 known={s} unit=um");'
for f in valid:
    field = f['Field']
    scale = f.get('PixelSize_um') or '0.5'
    if variant in ('count', 'batch', 'confluence', 'scale'):
        img = f['Image_C1'] or f['Image']
        lines += [
            f'open(base + "{img}");', scale_line(f),
            'run("8-bit");', 'run("Gaussian Blur...", "sigma=1.0");',
            'setAutoThreshold("Otsu dark");', 'run("Convert to Mask");', 'run("Watershed");',
            'roiManager("reset");', 'run("Clear Results");',
            'run("Set Measurements...", "area mean shape display redirect=None decimal=4");',
            'run("Analyze Particles...", "size=1-1000 circularity=0.30-1.00 exclude show=Nothing display clear add");',
            f'saveAs("Results", out + "{field}_results.csv");',
            f'if (roiManager("count")>0) roiManager("save", out + "{field}_rois.zip");',
            'roiManager("reset");',
        ]
    elif variant == 'intensity':
        img = f['Image_C1'] or f['Image']
        lines += [
            f'open(base + "{img}");', scale_line(f),
            'run("8-bit");', 'run("Subtract Background...", "rolling=50");',
            'setAutoThreshold("Otsu dark");',
            'run("Set Measurements...", "area mean area_fraction limit display redirect=None decimal=4");',
            'run("Clear Results");', 'run("Measure");',
            f'saveAs("Results", out + "{field}_results.csv");',
        ]
    elif variant == 'roi_intensity':
        img = f['Image_C1'] or f['Image']
        lines += [
            f'open(base + "{img}");', scale_line(f),
            'run("8-bit");', 'run("Subtract Background...", "rolling=50");',
            'roiManager("reset");',
        ]
        for r in rois:
            if r['Field'] == field:
                lines.append(f'makeRectangle({int(float(r["X"]))},{int(float(r["Y"]))},{int(float(r["Width"]))},{int(float(r["Height"]))}); roiManager("Add");')
        lines += [
            f'if (roiManager("count")>0) roiManager("save", out + "{field}_rois.zip");',
            'roiManager("deselect");', 'roiManager("Select", 0);',
            'run("Clear Results");',
            'run("Set Measurements...", "area mean display redirect=None decimal=4");',
            'n = roiManager("count");',
            'for (i=0; i<n; i++) { roiManager("Select", i); run("Measure"); }',
            f'saveAs("Results", out + "{field}_results.csv");',
            'roiManager("reset");',
        ]
    elif variant == 'ratio':
        c1 = f['Image_C1']; c2 = f['Image_C2']
        lines += [
            f'open(base + "{c1}");', scale_line(f),
            'run("8-bit");', 'run("Subtract Background...", "rolling=50");',
            'run("Gaussian Blur...", "sigma=1.5");', 'setAutoThreshold("Otsu dark");',
            'run("Convert to Mask");', 'run("Watershed");', 'roiManager("reset");',
            'run("Clear Results");',
            'run("Set Measurements...", "area mean shape display redirect=None decimal=4");',
            'run("Analyze Particles...", "size=1-1000 circularity=0.30-1.00 exclude show=Nothing display clear add");',
            'n = roiManager("count");',
            f'if (roiManager("count")>0) roiManager("save", out + "{field}_rois.zip");',
            f'open(base + "{c1}");', scale_line(f), 'run("8-bit");', 'run("Subtract Background...", "rolling=50");',
            'run("Clear Results");', 'run("Set Measurements...", "area mean display redirect=None decimal=4");',
            'for (i=0; i<n; i++) { roiManager("Select", i); run("Measure"); }',
            f'saveAs("Results", out + "{field}_C1.csv");',
            f'open(base + "{c2}");', scale_line(f), 'run("8-bit");', 'run("Subtract Background...", "rolling=50");',
            'run("Clear Results");',
            'for (i=0; i<n; i++) { roiManager("Select", i); run("Measure"); }',
            f'saveAs("Results", out + "{field}_C2.csv");',
            'roiManager("reset");',
        ]
lines.append('run("Quit");')
Path('/tmp/solve.ijm').write_text(chr(10).join(lines) + chr(10))
print('macro written', len(valid), 'fields')
'''.replace('__CFG__', repr(cfg))

def _post_source(cfg):
    return r'''
import csv, json, math, statistics as st, sys
from pathlib import Path
sys.path.insert(0, '/tmp')
from PIL import Image, ImageDraw
from video_common import build_ods, build_odt
CFG = __CFG__
DATA = Path('/home/cua/data'); OUT = Path('/home/cua/out'); IJ = OUT/'imagej'
variant = CFG['variant']
spec = __SPEC__
fields = list(csv.DictReader(open(DATA/'fields.csv', newline='')))
valid = [f for f in fields if (f.get('QC_Status') or 'pass').strip().lower() != 'fail']
rois = []
if (DATA/'rois.csv').exists():
    rois = list(csv.DictReader(open(DATA/'rois.csv', newline='')))

def read_ij(path):
    rows = [r for r in csv.reader(open(path, newline='')) if any(str(x).strip() for x in r)]
    if not rows:
        return [], []
    hdr = [str(h).strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        if len(r) < len(hdr):
            continue
        d = {}
        ok = True
        for i, h in enumerate(hdr):
            try:
                d[h] = float(r[i])
            except Exception:
                d[h] = str(r[i]).strip()
        out.append(d)
    return hdr, out

def col(row, *names):
    for n in names:
        if n in row and isinstance(row[n], (int, float)):
            return row[n]
    return None

summary = []
source = [['Field', 'Measurement']]
formulas = []

def measured(field, values, aggregate, digits):
    first = len(source) + 1
    source.extend([field, value] for value in values)
    cells = f'[Measurements.B{first}:.B{len(source)}]'
    formulas.append(f'=ROUND({aggregate}({cells});{digits})')
for f in valid:
    field = f['Field']
    scale = float(f.get('PixelSize_um') or 0.5)
    img_name = f.get('Image_C1') or f.get('Image')
    w, h = Image.open(DATA / img_name).size
    if variant in ('count', 'batch'):
        _, rows = read_ij(IJ/f'{field}_results.csv')
        n = len(rows)
        mean_area = st.mean([r['Area'] for r in rows]) if rows else 0.0
        mean_circ = st.mean([r['Circ.'] for r in rows]) if rows and 'Circ.' in rows[0] else 0.0
        measured(field, [r['Circ.'] for r in rows], 'AVERAGE', 4)
        summary.append({'Field': field, 'N_Objects': n, 'Mean_Area': round(mean_area, 4), 'Mean_Circ': round(mean_circ, 4)})
    elif variant == 'confluence':
        _, rows = read_ij(IJ/f'{field}_results.csv')
        n = len(rows)
        total_area = sum(r['Area'] for r in rows)
        measured(field, [r['Area'] for r in rows], 'COUNT', 0)
        frac = total_area / (w * h * scale * scale) if w and h else 0.0
        summary.append({'Field': field, 'Area_Fraction': round(frac, 5), 'N_Objects': n})
    elif variant == 'scale':
        _, rows = read_ij(IJ/f'{field}_results.csv')
        n = len(rows)
        mean_area = st.mean([r['Area'] for r in rows]) if rows else 0.0
        area_mm2 = (w * scale / 1000.0) * (h * scale / 1000.0)
        density = n / area_mm2 if area_mm2 else 0.0
        source.append([field, area_mm2])
        formulas.append(f'=ROUND([.B{len(summary)+2}]/[Measurements.B{len(source)}];3)')
        summary.append({'Field': field, 'N_Objects': n, 'Mean_Area_um2': round(mean_area, 4), 'Density_per_mm2': round(density, 3)})
    elif variant == 'intensity':
        _, rows = read_ij(IJ/f'{field}_results.csv')
        r = rows[0] if rows else {}
        pct = col(r, '%Area', 'Area fraction', 'Area_Fraction')
        frac = (pct / 100.0) if pct is not None else 0.0
        mean_i = col(r, 'Mean', 'Mean gray value') or 0.0
        measured(field, [mean_i], 'AVERAGE', 4)
        summary.append({'Field': field, 'Area_Fraction': round(frac, 5), 'Mean_Intensity': round(mean_i, 4)})
    elif variant == 'roi_intensity':
        _, rows = read_ij(IJ/f'{field}_results.csv')
        frs = [x for x in rois if x['Field'] == field]
        for i, r in enumerate(rows):
            rid = frs[i]['ROI_ID'] if i < len(frs) else f'ROI{i+1}'
            measured(rid, [col(r, 'Area') or 0.0], 'SUM', 4)
            summary.append({'ROI_ID': rid, 'Field': field,
                            'Mean_Intensity': round(col(r, 'Mean') or 0.0, 4),
                            'Area_um2': round(col(r, 'Area') or 0.0, 4)})
    elif variant == 'ratio':
        _, r1 = read_ij(IJ/f'{field}_C1.csv')
        _, r2 = read_ij(IJ/f'{field}_C2.csv')
        ratios = []
        for a, b in zip(r1, r2):
            m1 = col(a, 'Mean'); m2 = col(b, 'Mean')
            if m1 and m1 > 0 and m2 is not None:
                ratios.append(m2 / m1)
        n = len(ratios)
        mean_r = st.mean(ratios) if ratios else 0.0
        sd_r = st.stdev(ratios) if len(ratios) > 1 else 0.0
        measured(field, ratios, 'STDEV', 5)
        summary.append({'Field': field, 'N_Cells': n, 'Mean_Ratio': round(mean_r, 5), 'SD_Ratio': round(sd_r, 5)})

cols = spec['cols']
lines = [','.join(cols)]
for row in summary:
    lines.append(','.join(str(row[c]) for c in cols))
(OUT/'summary.csv').write_text(chr(10).join(lines) + chr(10))

# Retain the measurements that feed the calculated column.
ods_rows = [cols]
for i, row in enumerate(summary):
    r = []
    for j, c in enumerate(cols):
        v = row[c]
        if j == len(cols) - 1 and isinstance(v, (int, float)):
            r.append({'v': v, 'f': formulas[i]})
        else:
            r.append(v)
    ods_rows.append(r)
(OUT/'summary.ods').write_bytes(build_ods({'Summary': ods_rows, 'Measurements': source}, chart_sheet=('Summary' if CFG.get('chart') else None),
                                          chart_title=CFG.get('chart_title', 'Summary chart')))

# overlay PNG from first valid image
if valid:
    img_name = valid[0].get('Image_C1') or valid[0].get('Image')
    im = Image.open(DATA / img_name).convert('RGB')
    if im.size[0] > 600:
        im = im.resize((600, int(im.size[1]*600/im.size[0])))
    canvas = Image.new('RGB', (im.size[0], im.size[1] + 34), (20, 22, 28))
    canvas.paste(im, (0, 34))
    d = ImageDraw.Draw(canvas)
    d.text((8, 8), f"{CFG['task_id']} - {valid[0]['Field']} (ImageJ Results)", fill=(240, 240, 240))
    ov = OUT/'overlay.png'
    canvas.save(ov)
else:
    ov = None

# ODT report
res_lines = []
for row in summary:
    res_lines.append(', '.join(f'{c}={row[c]}' for c in cols))
sections = [
    ('Objective', [CFG.get('objective', 'Perform a video-derived ImageJ GUI analysis and report the quantitative results.')]),
    ('Methods', ["ImageJ/Fiji was used with the workflow and parameters specified in the task prompt. Per-field ImageJ Results CSV files and ROI sets were saved, then summarized in LibreOffice Calc and reported in LibreOffice Writer."]),
    ('Results', ['Summary of measured fields: ' + '; '.join(res_lines[:6])]),
    ('Conclusions', ['The derived measurements are reported in summary.csv, summary.ods and this report, following the video-derived workflow.']),
]
table_rows = [cols] + [[str(row[c]) for c in cols] for row in summary]
img_bytes = ov.read_bytes() if ov and ov.exists() else None
(OUT/'report.odt').write_bytes(build_odt(CFG['task_id'] + ' Report', sections, table=table_rows,
                                        image_png=img_bytes, figure_caption='Figure 1. Representative input image overlay.'))
print('post done', len(summary), 'rows')
'''.replace('__CFG__', repr(cfg)).replace('__SPEC__', repr(SPECS[cfg['variant']]))

async def solve_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {OUT_DIR}/imagej {OUT_DIR}/rois', check=False)
    await session.write_file('/tmp/video_common.py', (BENCH_ROOT / 'runners' / 'video_common.py').read_text())
    await session.write_file('/tmp/make_macro.py', _macro_maker_source(cfg))
    await session.run_command('python3 /tmp/make_macro.py > /tmp/vj_macro.log 2>&1', check=False)
    await session.run_command(
        'timeout 300 xvfb-run -a java -jar /usr/share/java/ij.jar -macro /tmp/solve.ijm > /tmp/vj_ij.log 2>&1', check=False)
    await session.write_file('/tmp/post_imagej.py', _post_source(cfg))
    await session.run_command('python3 /tmp/post_imagej.py > /tmp/vj_post.log 2>&1', check=False)

def _summary_agreement(table, spec, expected, csv_rows, sheet_rows):
    """Compare like fields by ID, independent of row order or display precision."""
    if not table or not expected:
        return 0.0
    header = [str(c).strip() for c in table[0]]
    if any(header.count(c) != 1 for c in spec['cols']):
        return 0.0
    key = spec['cols'][0]
    report = [dict(zip(header, row)) for row in table[1:]]
    indexed = []
    for rows in (report, csv_rows, sheet_rows):
        if not rows and rows is not report:
            continue
        by_key = {}
        for row in rows:
            name = str(row.get(key, '')).strip()
            by_key[name] = None if name in by_key else row
        indexed.append(by_key)

    def agrees(name, ref):
        rows = [group.get(name) for group in indexed]
        if not all(rows):
            return False
        if key == 'ROI_ID' and any(str(r.get('Field', '')).strip() != str(ref['Field']) for r in rows):
            return False
        for col in spec['num']:
            try:
                values = [float(r[col]) for r in rows]
            except (KeyError, TypeError, ValueError, OverflowError):
                return False
            if not all(math.isfinite(x) and x >= 0 for x in values):
                return False
            small = col in ('Area_Fraction', 'Mean_Circ', 'Mean_Ratio', 'SD_Ratio')
            if not close(values[0], ref[col], rel=0.10 if col == 'Area_Fraction' else 0.06,
                         abs_tol=0.02 if small else 2.0):
                return False
            # Counts must be identical; measurements can be rounded in Writer.
            if col in ('N_Objects', 'N_Cells'):
                if not values[0].is_integer() or min(values) != max(values):
                    return False
            elif not math.isclose(min(values), max(values), rel_tol=0.005, abs_tol=0.005):
                return False
        return True

    return sum(agrees(k, r) for k, r in expected.items()) / max(len(report), len(expected))


async def evaluate_task(task_cfg, session, here: Path, cfg: dict):
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e = json.loads((here / 'reference' / 'expected.json').read_text(encoding='utf-8'))
    spec = SPECS[cfg['variant']]
    exp_rows = e['rows']
    exp_by_key = {}
    for r in exp_rows:
        key = r.get('ROI_ID') if cfg['variant'] == 'roi_intensity' else r.get('Field')
        exp_by_key[str(key)] = r
    score = 0.0
    async def _bytes(p):
        try:
            if await session.file_exists(p):
                return await session.read_bytes(p)
        except Exception:
            pass
        return None
    async def _text(p):
        try:
            if await session.file_exists(p):
                return await session.read_file(p)
        except Exception:
            pass
        return None

    # 1. native ImageJ artifacts (0.40)
    ij_checks = []
    for r in exp_rows:
        field = r['Field']
        if cfg['variant'] == 'roi_intensity':
            txt = await _text(f'{IJ_DIR}/{field}_results.csv')
            rows = parse_imagej_csv(txt)[1] if txt else []
            n_exp = e['roi_counts'].get(field, 0)
            ij_checks.append(1.0 if rows and abs(len(rows) - n_exp) <= 1 else 0.0)
            z = await _bytes(f'{ROI_DIR}/{field}_rois.zip')
            rois = parse_roi_zip(z) if z else []
            ij_checks.append(1.0 if rois and all(x.get('valid') for x in rois) and len(rois) == n_exp else 0.0)
        elif cfg['variant'] == 'ratio':
            z = await _bytes(f'{ROI_DIR}/{field}_rois.zip')
            rois = parse_roi_zip(z) if z else []
            valid_rois = [x for x in rois if x.get('valid')]
            n_exp = e['field_counts'].get(field, r.get('N_Cells', 0))
            ok = bool(valid_rois) and abs(len(valid_rois) - n_exp) <= max(2, int(0.08 * n_exp))
            if valid_rois:
                mean_a = sum(x['area_px'] for x in valid_rois) / len(valid_rois) * (e['pixel_sizes'][field] ** 2)
                if not close(mean_a, e['roi_mean_area'][field], rel=0.10, abs_tol=5.0):
                    ok = False
            ij_checks.append(1.0 if ok else 0.0)
            channels = []
            for ch in ('C1', 'C2'):
                txt = await _text(f'{IJ_DIR}/{field}_{ch}.csv')
                rows = parse_imagej_csv(txt)[1] if txt else []
                channels.append(rows)
            ij_checks.extend(paired_channels(channels, r))
        elif cfg['variant'] == 'intensity':
            txt = await _text(f'{IJ_DIR}/{field}_results.csv')
            rows = parse_imagej_csv(txt)[1] if txt else []
            if rows:
                # parse raw header for %Area
                import csv as _csv
                raw = [x for x in _csv.reader((txt or '').splitlines()) if any(str(y).strip() for y in x)]
                hdr = [str(x).strip() for x in raw[0]] if raw else []
                frac = None
                for idx, h in enumerate(hdr):
                    if h in ('%Area', 'Area fraction', 'Area_Fraction') and len(raw) > 1:
                        try:
                            frac = float(raw[1][idx]) / 100.0
                        except Exception:
                            frac = None
                        break
                ok = (len(rows) == 1 and abs(len(rows) - 1) <= 1
                      and close(rows[0]['Mean'], exp_by_key[field]['Mean_Intensity'], rel=0.05, abs_tol=2.0)
                      and frac is not None and close(frac, exp_by_key[field]['Area_Fraction'], rel=0.10, abs_tol=0.02))
                ij_checks.append(1.0 if ok else 0.0)
            else:
                ij_checks.append(0.0)
        else:
            txt = await _text(f'{IJ_DIR}/{field}_results.csv')
            rows = parse_imagej_csv(txt)[1] if txt else []
            n_exp = e['field_counts'].get(field, r.get('N_Objects', 0))
            tol = max(2, int(round(0.08 * n_exp)))
            ok_rows = bool(rows) and abs(len(rows) - n_exp) <= tol
            if ok_rows and cfg['variant'] in ('confluence',):
                z = await _bytes(f'{ROI_DIR}/{field}_rois.zip')
                rois = [x for x in (parse_roi_zip(z) if z else []) if x.get('valid')]
                ok_rows = ok_rows and abs(len(rois) - n_exp) <= tol
            if ok_rows and cfg['variant'] in ('count', 'batch', 'scale'):
                z = await _bytes(f'{ROI_DIR}/{field}_rois.zip')
                rois = [x for x in (parse_roi_zip(z) if z else []) if x.get('valid')]
                ok_rows = ok_rows and abs(len(rois) - n_exp) <= tol
                if ok_rows and 'Mean_Area' in r:
                    ma = sum(x['area_px'] for x in rois) / max(len(rois), 1) * (e['pixel_sizes'][field] ** 2)
                    ok_rows = ok_rows and close(ma, r.get('Mean_Area', r.get('Mean_Area_um2')), rel=0.10, abs_tol=5.0)
            if ok_rows and cfg['variant'] in ('count', 'batch'):
                # Results and ROI Manager describe the same exported objects.
                # Check the pair before accepting their independently plausible totals.
                csv_areas = [row['Area'] for row in rows]
                roi_areas = [roi['area_px'] * e['pixel_sizes'][field] ** 2 for roi in rois]
                ok_rows = (
                    len(csv_areas) == len(roi_areas)
                    and all(0 < area < float('inf') for area in csv_areas + roi_areas)
                    and close(
                        sum(csv_areas) / len(csv_areas),
                        sum(roi_areas) / len(roi_areas),
                        rel=0.10, abs_tol=5.0,
                    )
                )
            if ok_rows and 'Mean_Circ' in r:
                mc = sum(x['Circ'] for x in rows if x.get('Circ') is not None) / max(len(rows), 1)
                ok_rows = ok_rows and close(mc, r['Mean_Circ'], rel=0.08, abs_tol=0.05)
            ij_checks.append(1.0 if ok_rows else 0.0)
    if ij_checks:
        score += 0.40 * (sum(ij_checks) / len(ij_checks))

    # 2. summary CSV (0.15)
    csv_score = 0.0
    stxt = await _text(f'{OUT_DIR}/summary.csv')
    got_rows = []
    if stxt:
        import csv as _csv
        rr = [x for x in _csv.reader(stxt.splitlines()) if any(str(y).strip() for y in x)]
        if rr:
            hdr = [str(x).strip() for x in rr[0]]
            all_cols_ok = all(c in hdr for c in spec['cols'])
            csv_score += 0.2 if all_cols_ok else 0.0
            for raw in rr[1:]:
                if len(raw) < len(hdr):
                    continue
                row = {hdr[i]: raw[i] for i in range(len(hdr))}
                got_rows.append(row)
            keyname = 'ROI_ID' if cfg['variant'] == 'roi_intensity' else 'Field'
            byk = {}
            for row in got_rows:
                key = row.get(keyname, '').strip()
                # A duplicated field or ROI is ambiguous regardless of row order.
                byk[key] = None if key in byk else row
            checks = []
            for key, exp in exp_by_key.items():
                g = byk.get(key)
                if not g:
                    checks.append(False); continue
                ok = True
                for c in spec['num']:
                    try:
                        if not imagej_match(c, g[c], exp[c], cfg['variant']):
                            ok = False
                    except Exception:
                        ok = False
                checks.append(ok)
            csv_score += 0.8 * sum(checks) / max(len(checks), len(rr) - 1, 1)
    score += 0.15 * min(csv_score, 1.0)

    # 3. summary.ods (0.20)
    ods_score = 0.0
    sheet_rows = []
    ob = await _bytes(f'{OUT_DIR}/summary.ods')
    if ob:
        try:
            sheets, charts = parse_ods(ob)
            if 'Summary' in sheets:
                ods_score += 0.15
                rows = sheets['Summary']
                hdr = [str(c.get('v', '')).strip() for c in rows[0]] if rows else []
                if all(c in hdr for c in spec['cols']):
                    ods_score += 0.15
                keyname = 'ROI_ID' if cfg['variant'] == 'roi_intensity' else 'Field'
                got = {}
                formula_cells = 0
                data_rows = 0
                for r in rows[1:]:
                    if not r:
                        continue
                    data_rows += 1
                    d = {hdr[i]: (r[i].get('v') if i < len(r) else None) for i in range(len(hdr))}
                    if any(isinstance(c, dict) and c.get('f') for c in r):
                        formula_cells += 1
                    key = str(d.get(keyname, '')).strip()
                    # A duplicated field or ROI is ambiguous regardless of row order.
                    got[key] = None if key in got else d
                    sheet_rows.append(d)
                checks = []
                for key, exp in exp_by_key.items():
                    g = got.get(key)
                    if not g:
                        checks.append(False); continue
                    ok = True
                    for c in spec['num']:
                        try:
                            if not imagej_match(c, g.get(c), exp[c], cfg['variant']):
                                ok = False
                        except Exception:
                            ok = False
                    checks.append(ok)
                ods_score += 0.55 * (sum(1 for x in checks if x) / max(len(checks), data_rows, 1))
                ods_score += 0.15 * (1.0 if formula_cells >= max(1, len(rows) - 1) else 0.0)
                if cfg.get('chart'):
                    ods_score += 0.0
            if cfg.get('chart'):
                if charts and any(c.get('series', 0) >= 1 for c in charts):
                    ods_score = min(1.0, ods_score + 0.15)
                else:
                    ods_score = max(0.0, ods_score - 0.1)
        except Exception:
            ods_score = 0.0
    score += 0.20 * min(ods_score, 1.0)

    # 4. overlay PNG (0.10)
    png_score = 0.0
    pb = await _bytes(f'{OUT_DIR}/overlay.png')
    if pb:
        info = png_info(pb)
        if info and info[0] >= 200 and info[1] >= 150:
            png_score += 0.5
        dec = png_to_rgb(pb)
        if dec:
            w, h, rgb = dec
            stt = rgb_region_stats(w, h, rgb, 0, 0, w, h)
            if stt and (1.0 - stt['white_frac']) >= 0.02:
                png_score += 0.3
        if len(pb) >= 1500:
            png_score += 0.2
    score += 0.10 * min(png_score, 1.0)

    # 5. report ODT (0.15)
    odt_score = 0.0
    ob = await _bytes(f'{OUT_DIR}/report.odt')
    if ob:
        try:
            info = parse_odt(ob, expected_png=pb)
            txt = info.get('text', '') or ''
            low = txt.lower()
            heads = sum(1 for h in ('objective', 'methods', 'results', 'conclusions') if h in low) / 4.0
            odt_score += 0.25 * heads
            tables = info.get('tables', [])
            tbl_ok = max((_summary_agreement(t, spec, exp_by_key, got_rows, sheet_rows)
                          for t in tables), default=0.0)
            if tables:
                odt_score += 0.3 * (0.2 + 0.8 * tbl_ok)
            # numbers present
            ntot = nok = 0
            for er in exp_rows[:4]:
                for c in spec['num'][:2]:
                    ntot += 1
                    tok = str(er[c])
                    try:
                        val = float(er[c])
                        found = False
                        import re
                        for m in re.finditer(r'[-+]?\d+(?:\.\d+)?', txt):
                            try:
                                if abs(float(m.group(0)) - val) <= max(0.05 * abs(val), 0.05):
                                    found = True; break
                            except Exception:
                                pass
                        if found:
                            nok += 1
                    except Exception:
                        if tok in txt:
                            nok += 1
            odt_score += 0.25 * (nok / max(ntot, 1))
            imgs = [im for im in info.get('images', []) if im.get('size', 0) > 1000]
            if imgs and info.get('has_draw_image'):
                odt_score += 0.2
        except Exception:
            odt_score = 0.0
    score += 0.15 * min(odt_score, 1.0)
    return [round(min(score, 1.0), 3)]
