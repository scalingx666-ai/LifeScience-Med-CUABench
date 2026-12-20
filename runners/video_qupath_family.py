"""Video-derived QuPath task family: single-case / two-case / QC-exclusion workflows."""
from __future__ import annotations
import json, sys
from pathlib import Path
try:
    import cua_bench as cb
except Exception:
    class _DummyCB: pass
    cb = _DummyCB()
BENCH_ROOT = Path(__file__).resolve().parents[1]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.gui_native_lib import parse_ods, sheet_values, parse_odt, png_info  # noqa: E402
from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402
from runners.video_common import close, build_ods, build_odt  # noqa: E402

IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'
SHARED = Path(__file__).resolve().parents[1] / 'tasks' / 'video-bio' / '_assets' / 'qupath'

CREATE_GROOVY = r'''import qupath.lib.projects.Projects
import qupath.lib.images.servers.ImageServers
import java.awt.image.BufferedImage
def dataDir = new File('/home/cua/data')
def outDir = new File('/home/cua/out/qp_project')
if (outDir.exists()) outDir.deleteDir()
outDir.mkdirs()
def project = Projects.createProject(outDir, BufferedImage.class)
def lines = new File(dataDir, 'cases.csv').readLines().findAll { it.trim() }
def header = lines[0].split(',') as List
int idxImage = header.indexOf('Image'), idxCase = header.indexOf('CaseID'), idxTissue = header.indexOf('Tissue'), idxMarker = header.indexOf('Marker'), idxQc = header.indexOf('qc_status'), idxReason = header.indexOf('qc_reason')
for (int i = 1; i < lines.size(); i++) {
    def cols = lines[i].split(',') as List
    def rel = cols[idxImage].trim()
    def name = new File(rel).name.replace('.tif', '')
    def f = new File(dataDir, rel)
    def server = ImageServers.buildServer(f.toURI())
    def entry = project.addImage(server.getBuilder())
    entry.setImageName(name)
    entry.getMetadata().put('CaseID', cols[idxCase].trim())
    entry.getMetadata().put('Tissue', cols[idxTissue].trim())
    entry.getMetadata().put('Marker', cols[idxMarker].trim())
    entry.getMetadata().put('QC_Status', cols[idxQc].trim())
    entry.getMetadata().put('QC_Reason', cols[idxReason].trim())
    server.close()
}
project.syncChanges()
println('PROJECT_IMAGES=' + project.getImageList().size())
'''

ANALYZE_GROOVY = r'''import qupath.lib.scripting.QP
import qupath.lib.objects.classes.PathClassFactory
import qupath.lib.color.ColorDeconvolutionStains
import qupath.lib.images.ImageData
import qupath.lib.io.PathIO
import static qupath.lib.scripting.QP.*
def entry = getProjectEntry()
def name = entry.getImageName()
if ((entry.getMetadata().get('QC_Status') ?: 'pass') == 'fail') { println('SKIP_QC_FAIL ' + name); return }
setImageType(ImageData.ImageType.BRIGHTFIELD_H_DAB)
getCurrentImageData().setColorDeconvolutionStains(ColorDeconvolutionStains.makeDefaultColorDeconvolutionStains(ColorDeconvolutionStains.DefaultColorDeconvolutionStains.H_DAB))
runPlugin('qupath.imagej.detect.tissue.SimpleTissueDetection2',
    threshold: 235, requestedPixelSizeMicrons: 4.0, minAreaMicrons: 2000.0,
    maxHoleAreaMicrons: 300.0, darkBackground: false, smoothImage: true,
    medianCleanup: true, dilateBoundaries: false, smoothCoordinates: true,
    excludeOnBoundary: false, singleAnnotation: true)
def tissueClass = PathClassFactory.getPathClass('Tissue')
def anns = getAnnotationObjects()
anns.each { it.setPathClass(tissueClass) }
selectAnnotations(); resolveHierarchy()
runPlugin('qupath.imagej.detect.cells.WatershedCellDetection',
    detectionImageBrightfield: 'Optical density sum', requestedPixelSizeMicrons: 0.5,
    backgroundRadiusMicrons: 8.0, medianRadiusMicrons: 0.0, sigmaMicrons: 1.5,
    minAreaMicrons: 10.0, maxAreaMicrons: 400.0, threshold: 0.1, maxBackground: 2.0,
    excludeDAB: false, cellExpansionMicrons: 5.0, includeNuclei: true,
    smoothBoundaries: true, makeMeasurements: true)
def posClass = PathClassFactory.getPathClass('Positive')
def negClass = PathClassFactory.getPathClass('Negative')
def cells = getCellObjects(); int npos = 0
cells.each { c -> double dab = c.getMeasurementList().get('Nucleus: DAB OD mean'); if (dab >= 0.30) { c.setPathClass(posClass); npos++ } else { c.setPathClass(negClass) } }
resolveHierarchy()
def geoDir = new File('/home/cua/out/exports/geojson'); geoDir.mkdirs()
PathIO.exportObjectsAsGeoJSON(new File(geoDir, name + '.geojson'), getAnnotationObjects() + getCellObjects(), PathIO.GeoJsonExportOptions.FEATURE_COLLECTION)
println('RESULT ' + name + ' cells=' + cells.size() + ' pos=' + npos)
'''

EXPORT_GROOVY = r'''import qupath.lib.projects.ProjectIO
import qupath.lib.gui.tools.MeasurementExporter
import qupath.lib.objects.PathCellObject
import java.awt.image.BufferedImage
def project = ProjectIO.loadProject(new File('/home/cua/out/qp_project/project.qpproj'), BufferedImage.class)
def entries = project.getImageList().findAll { (it.getMetadata().get('QC_Status') ?: 'pass') != 'fail' }
new File('/home/cua/out/exports').mkdirs()
new MeasurementExporter().imageList(entries).exportType(PathCellObject.class).exportMeasurements(new File('/home/cua/out/exports/measurements.csv'))
println('EXPORTED entries=' + entries.size())
'''

def load_task(here: Path, cfg: dict):
    return [cb.Task(task_id=cfg['task_id'], description=cfg['description'] + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': 'QuPath 0.6.0 + LibreOffice Calc/Writer', 'workflow': 'video-derived',
                  'domain': 'video-bio', 'source_video': cfg.get('source', {}).get('bvid', '')},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1440, 'height': 960, 'image': desktop_image()}})]

async def setup_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {IN_DIR}/images {OUT_DIR}/exports/geojson /tmp/qp_scripts', check=False)
    all_cases = {r.split(',')[0].strip(): r for r in (SHARED/'cases.csv').read_text().splitlines()[1:] if r.strip()}
    # cases.csv rows Image is images/Case01.tif
    chosen = cfg['images']
    lines = [l for l in (SHARED/'cases.csv').read_text().splitlines() if l.strip()]
    rows = [lines[0]]
    for line in lines[1:]:
        name = Path(line.split(',')[0].strip()).stem
        if name in chosen:
            rows.append(line)
    await session.write_file(f'{IN_DIR}/cases.csv', '\n'.join(rows) + '\n')
    for name in chosen:
        await session.write_bytes(f'{IN_DIR}/images/{name}.tif', (SHARED / f'{name}.tif').read_bytes())

    await enforce_gui_only(session)
async def solve_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {OUT_DIR}/exports/geojson /tmp/qp_scripts', check=False)
    await session.write_file('/tmp/qp_scripts/create_project.groovy', CREATE_GROOVY)
    await session.write_file('/tmp/qp_scripts/analyze.groovy', ANALYZE_GROOVY)
    await session.write_file('/tmp/qp_scripts/export_measurements.groovy', EXPORT_GROOVY)
    qp = '/opt/qupath/bin/QuPath'
    await session.run_command(f'timeout 180 xvfb-run -a {qp} script /tmp/qp_scripts/create_project.groovy > /tmp/qp_create.log 2>&1', check=False)
    await session.run_command(f'timeout 420 xvfb-run -a {qp} script -p {OUT_DIR}/qp_project/project.qpproj -s /tmp/qp_scripts/analyze.groovy > /tmp/qp_analyze.log 2>&1', check=False)
    await session.run_command(f'timeout 240 xvfb-run -a {qp} script /tmp/qp_scripts/export_measurements.groovy > /tmp/qp_export.log 2>&1', check=False)
    await session.write_file('/tmp/video_common.py', (BENCH_ROOT / 'runners' / 'video_common.py').read_text())
    post = r'''
import csv, json, statistics as st, sys
from pathlib import Path
sys.path.insert(0, '/tmp')
from video_common import build_ods, build_odt
CFG = __CFG__
DATA = Path('/home/cua/data'); OUT = Path('/home/cua/out')
cases = {}
for line in (DATA/'cases.csv').read_text().splitlines():
    if not line.strip(): continue
    parts = line.split(',')
# parse with header
hdr = (DATA/'cases.csv').read_text().splitlines()[0].split(',')
for row in csv.DictReader(open(DATA/'cases.csv', newline='')):
    cases[Path(row['Image']).stem] = row
valid = [n for n in CFG['images'] if cases[n]['qc_status'].strip() != 'fail']
rows = list(csv.DictReader(open(OUT/'exports'/'measurements.csv', newline='')))
cells = []
for r in rows:
    img = Path(r.get('Image', '')).stem
    cls = (r.get('Classification') or r.get('Class') or '').strip()
    if img in valid and cls in ('Positive','Negative'):
        cells.append({'Image': img, 'Classification': cls, 'DAB': float(r['Nucleus: DAB OD mean']), 'Area': float(r['Nucleus: Area'])})
case_rows = []
for name in valid:
    cr = [c for c in cells if c['Image'] == name]
    pos = [c['DAB'] for c in cr if c['Classification'] == 'Positive']
    neg = [c['DAB'] for c in cr if c['Classification'] == 'Negative']
    allv = [c['DAB'] for c in cr]
    case_rows.append({'CaseID': cases[name]['CaseID'], 'Image': name, 'Tissue': cases[name]['Tissue'],
                      'Total_Cells': len(cr), 'Positive_Cells': len(pos), 'Negative_Cells': len(neg),
                      'Positive_Pct': round(100.0*len(pos)/len(cr), 4) if cr else 0.0,
                      'Mean_DAB_All': round(st.mean(allv), 5) if allv else 0.0,
                      'Mean_DAB_Positive': round(st.mean(pos), 5) if pos else 0.0,
                      'Mean_DAB_Negative': round(st.mean(neg), 5) if neg else 0.0})
cols = ['CaseID','Image','Tissue','Total_Cells','Positive_Cells','Negative_Cells','Positive_Pct','Mean_DAB_All','Mean_DAB_Positive','Mean_DAB_Negative']
lines = [','.join(cols)] + [','.join(str(r[c]) for c in cols) for r in case_rows]
(OUT/'summary.csv').write_text('\n'.join(lines) + '\n')
ods_rows = [cols]
for i, r in enumerate(case_rows):
    ods_rows.append([r['CaseID'], r['Image'], r['Tissue'], {'v': r['Total_Cells'], 'f': f'=[.E{i+2}]+[.F{i+2}]'},
                     r['Positive_Cells'], r['Negative_Cells'], {'v': r['Positive_Pct'], 'f': f'=ROUND(100*[.E{i+2}]/[.D{i+2}];4)'},
                     r['Mean_DAB_All'], r['Mean_DAB_Positive'], r['Mean_DAB_Negative']])
# QC sheet
qc_rows = [['CaseID','Image','QC_Status','QC_Reason']]
for name in CFG['images']:
    c = cases[name]
    qc_rows.append([c['CaseID'], name, c['qc_status'].strip(), c.get('qc_reason','-').strip() or '-'])
sheets = {'Cases': ods_rows, 'QC': qc_rows}
(OUT/'summary.ods').write_bytes(build_ods(sheets, chart_sheet=('Cases' if CFG.get('chart') else None), chart_title='Positive percentage by case'))
sections = [('Objective', [CFG.get('objective','Run a QuPath H-DAB IHC analysis and summarize the cohort.')]),
            ('Methods', ['Images were analyzed in QuPath 0.6.0 with Brightfield (H-DAB) default stains, tissue detection (threshold 235, 4 um, min area 2000 um2, max fill 300 um2), cell detection (Optical density sum, 0.5 um, background 8 um, sigma 1.5 um, min 10 um2, max 400 um2, expansion 5 um) and Positive classification when Nucleus: DAB OD mean >= 0.30. QC-fail images were excluded.']),
            ('Results', ['; '.join(f"{r['CaseID']} {r['Image']}: {r['Total_Cells']} cells, {r['Positive_Pct']:.2f}% positive, mean DAB {r['Mean_DAB_All']:.4f}" for r in case_rows)]),
            ('Conclusions', ['QuPath project summaries, measurements CSV, GeoJSON and this LibreOffice report follow the video-derived IHC workflow.'])]
table = [cols] + [[str(r[c]) for c in cols] for r in case_rows]
(OUT/'report.odt').write_bytes(build_odt(CFG['task_id'] + ' Report', sections, table=table))
print('qp post done', len(case_rows))
'''.replace('__CFG__', repr(cfg))
    await session.write_file('/tmp/qp_post.py', post)
    await session.run_command('python3 /tmp/qp_post.py > /tmp/qp_post.log 2>&1', check=False)

async def evaluate_task(task_cfg, session, here: Path, cfg: dict):
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e = json.loads((here / 'reference' / 'expected.json').read_text())
    cases_exp = e['cases']
    valid = [n for n in cfg['images'] if cases_exp.get(n, {}).get('qc_status', 'pass') != 'fail']
    score = 0.0
    async def _bytes(p):
        try:
            if await session.file_exists(p): return await session.read_bytes(p)
        except Exception: pass
        return None
    async def _text(p):
        try:
            if await session.file_exists(p): return await session.read_file(p)
        except Exception: pass
        return None
    # project 0.25
    pb = await _bytes(f'{OUT_DIR}/qp_project/project.qpproj')
    if pb:
        try:
            proj = json.loads(pb.decode('utf-8', errors='ignore'))
            imgs = proj.get('images') or []
            names = []
            entries = {}
            for im in imgs:
                nm = str(im.get('imageName') or Path(str((im.get('serverBuilder') or {}).get('uri') or '')).stem)
                names.append(nm); entries[nm] = im
            score += 0.05 * min(1.0, sum(1 for n in cfg['images'] if any(n in x for x in names)) / len(cfg['images']))
            for name in valid:
                ent = entries.get(name) or next((v for k, v in entries.items() if name in k), None)
                if not ent: continue
                eid = ent.get('entryID') or ent.get('id')
                sb = await _bytes(f'{OUT_DIR}/qp_project/data/{eid}/summary.json')
                qb = await _bytes(f'{OUT_DIR}/qp_project/data/{eid}/data.qpdata')
                if qb and len(qb) > 1000: score += 0.008
                if sb:
                    try:
                        sm = json.loads(sb.decode('utf-8', errors='ignore'))
                        exp = cases_exp[name]
                        if str(sm.get('imageType','')).upper() == 'BRIGHTFIELD_H_DAB': score += 0.01
                        ann = (sm.get('hierarchy') or {}).get('annotationClassificationCounts') or {}
                        det = (sm.get('hierarchy') or {}).get('detectionClassificationCounts') or {}
                        if int(ann.get('Tissue', 0) or 0) >= 1: score += 0.012
                        pos = int(det.get('Positive', 0) or 0); neg = int(det.get('Negative', 0) or 0)
                        if abs((pos+neg)-exp['cells']) <= max(5, int(0.06*exp['cells'])): score += 0.02
                        print('QP_DBG project', name, 'imgType', sm.get('imageType'), 'ann', ann, 'det', det, 'exp', exp['cells'], exp['positive'], exp['negative'])
                        if abs(pos-exp['positive']) <= max(4, int(0.07*exp['positive'])): score += 0.015
                        if abs(neg-exp['negative']) <= max(4, int(0.07*exp['negative'])): score += 0.015
                    except Exception: pass
            # QC-fail not analyzed (summary detection counts zero or absent)
            for name in cfg['images']:
                if name in valid: continue
                ent = entries.get(name) or next((v for k, v in entries.items() if name in k), None)
                if ent:
                    eid = ent.get('entryID')
                    sb = await _bytes(f'{OUT_DIR}/qp_project/data/{eid}/summary.json')
                    if sb:
                        try:
                            sm = json.loads(sb.decode('utf-8', errors='ignore'))
                            det = (sm.get('hierarchy') or {}).get('detectionClassificationCounts') or {}
                            if int(det.get('Positive',0) or 0) == 0 and int(det.get('Negative',0) or 0) == 0:
                                score += 0.02
                        except Exception: pass
        except Exception: pass
    # measurements CSV 0.20
    mtxt = await _text(f'{OUT_DIR}/exports/measurements.csv')
    if mtxt:
        try:
            import csv as _csv, statistics as _st
            lines = [l for l in mtxt.replace('\ufeff','').splitlines() if l.strip()]
            raw = list(_csv.DictReader(lines))
            if raw:
                keys = {k.strip().lower(): k for k in raw[0].keys() if k}
                ci = keys.get('image'); cc = keys.get('classification') or keys.get('class'); cd = keys.get('nucleus: dab od mean')
                if ci and cc and cd:
                    got = {}
                    in_scope = True
                    for r in raw:
                        img = Path(str(r.get(ci,'')).strip()).stem
                        cls = str(r.get(cc,'')).strip()
                        if img not in valid:
                            in_scope = False
                        elif cls in ('Positive','Negative'):
                            try:
                                dab = float(str(r.get(cd,'')).replace(',',''))
                            except (TypeError, ValueError):
                                # One malformed value drops its row, not every
                                # other export component in the submission.
                                continue
                            got.setdefault(img, []).append((cls, dab))
                    # A failed case belongs in the project and QC sheet only.
                    # Keep partial credit for correct measurements of valid cases.
                    if in_scope:
                        score += 0.02
                    for name in valid:
                        exp = cases_exp[name]; g = got.get(name, [])
                        if not g: continue
                        pos = [v for c,v in g if c=='Positive']; neg = [v for c,v in g if c=='Negative']; allv = [v for c,v in g]
                        print('QP_DBG meas', name, 'n', len(g), 'pct', round(100*len(pos)/len(g),2), 'mean_all', round(_st.mean(allv),4), 'mean_pos', round(_st.mean(pos),4) if pos else None, 'mean_neg', round(_st.mean(neg),4) if neg else None, 'exp', exp['cells'], exp['positive_pct'], exp['mean_dab_all'], exp['mean_dab_positive'], exp['mean_dab_negative'])
                        if abs(len(g)-exp['cells']) <= max(5, int(0.06*exp['cells'])): score += 0.02
                        if abs(100*len(pos)/len(g)-exp['positive_pct']) <= 5.0: score += 0.015
                        if close(_st.mean(allv), exp['mean_dab_all'], rel=0.08, abs_tol=0.015): score += 0.012
                        if pos and close(_st.mean(pos), exp['mean_dab_positive'], rel=0.08, abs_tol=0.02): score += 0.008
                        if neg and close(_st.mean(neg), exp['mean_dab_negative'], rel=0.15, abs_tol=0.012): score += 0.005
        except Exception: pass
    # GeoJSON 0.20
    def poly_area(geom):
        if not isinstance(geom, dict): return None
        def ring_area(ring):
            if not isinstance(ring, list) or len(ring)<4: return 0.0
            s=0.0
            for i in range(len(ring)-1):
                try:
                    x1,y1=float(ring[i][0]),float(ring[i][1]); x2,y2=float(ring[i+1][0]),float(ring[i+1][1])
                except Exception: return 0.0
                s += x1*y2-x2*y1
            return s/2.0
        try:
            if geom.get('type')=='Polygon': return abs(sum(ring_area(r) for r in geom.get('coordinates',[])))*0.25
            if geom.get('type')=='MultiPolygon': return abs(sum(ring_area(r) for poly in geom.get('coordinates',[]) for r in poly))*0.25
        except Exception: pass
        return None
    for name in valid:
        exp = cases_exp[name]
        gb = await _bytes(f'{OUT_DIR}/exports/geojson/{name}.geojson')
        if not gb: continue
        try:
            gj = json.loads(gb.decode('utf-8', errors='ignore'))
            feats = gj.get('features') if isinstance(gj, dict) else (gj if isinstance(gj, list) else [])
            anns=[]; cells=[]
            for f in feats:
                props=f.get('properties') or {}
                cr=props.get('classification'); cls=(cr.get('name') if isinstance(cr,dict) else cr) or ''
                otype=str(props.get('objectType') or '').lower(); meas=props.get('measurements') or {}
                if str(cls)=='Tissue': anns.append(f)
                elif otype in ('cell','detection') or 'Nucleus: DAB OD mean' in meas: cells.append((str(cls), meas))
            if anns:
                areas=[poly_area(f.get('geometry')) for f in anns]
                areas=[a for a in areas if a]
                if areas and close(sum(areas), exp['tissue_area_um2'], rel=0.08, abs_tol=800): score += 0.025
            n=len(cells); pos=[m.get('Nucleus: DAB OD mean') for cls,m in cells if cls=='Positive']
            allv=[m.get('Nucleus: DAB OD mean') for _,m in cells if isinstance(m.get('Nucleus: DAB OD mean'),(int,float))]
            if abs(n-exp['cells']) <= max(5, int(0.06*exp['cells'])): score += 0.015
            if n and abs(100*len(pos)/n-exp['positive_pct']) <= 5.0: score += 0.015
            if allv and close(sum(allv)/len(allv), exp['mean_dab_all'], rel=0.08, abs_tol=0.015): score += 0.02
            cls_ok=sum(1 for cls,m in cells if cls in ('Positive','Negative'))
            print('QP_DBG geojson', name, 'anns', len(anns), 'areasum', round(sum(areas),1) if anns else None, 'exp_tissue', exp.get('tissue_area_um2'), 'n', n, 'pct', round(100*len(pos)/n,2) if n else None, 'mean', round(sum(allv)/len(allv),4) if allv else None, 'cls_ok', cls_ok, 'exp_cells', exp['cells'], exp['positive_pct'], exp['mean_dab_all'])
            if n and cls_ok==n: score += 0.01
        except Exception: pass
    # ODS 0.20
    ob = await _bytes(f'{OUT_DIR}/summary.ods')
    if ob:
        try:
            sheets, charts = parse_ods(ob)
            if 'Cases' in sheets:
                vals = sheet_values(sheets, 'Cases')
                hdr = [str(x) for x in (vals[0] if vals else [])]
                req = ['CaseID','Image','Tissue','Total_Cells','Positive_Cells','Negative_Cells','Positive_Pct','Mean_DAB_All','Mean_DAB_Positive','Mean_DAB_Negative']
                by = {}
                expected_ids = {cases_exp[n]['case_id']: n for n in valid}
                in_scope = True
                for r in sheets['Cases'][1:]:
                    if not any(c.get('v') not in (None, '') for c in r): continue
                    d = {hdr[i]: (r[i].get('v') if i<len(r) else None) for i in range(len(hdr))}
                    case_id = str(d.get('CaseID'))
                    if case_id in by or Path(str(d.get('Image'))).stem != expected_ids.get(case_id):
                        in_scope = False
                    by[case_id] = d
                if in_scope and by.keys() == expected_ids.keys() and all(c in hdr for c in req):
                    score += 0.015
                for name in valid:
                    exp=cases_exp[name]; g=by.get(exp['case_id'])
                    if not g: continue
                    try:
                        if abs(float(g['Total_Cells'])-exp['cells']) <= max(5,int(0.06*exp['cells'])): score += 0.008
                        if abs(float(g['Positive_Pct'])-exp['positive_pct']) <= 5.0: score += 0.008
                        if close(float(g['Mean_DAB_All']), exp['mean_dab_all'], rel=0.08, abs_tol=0.015): score += 0.006
                    except Exception: pass
                print('QP_DBG ods', by, 'formula', any(c.get('f') for r in sheets['Cases'][1:] for c in r), 'qc', sheet_values(sheets, 'QC') if 'QC' in sheets else None)
                if any(c.get('f') for r in sheets['Cases'][1:] for c in r): score += 0.01
            if 'QC' in sheets and len(valid) < len(cfg['images']):
                qv = sheet_values(sheets, 'QC')
                if qv and qv[0][:4] == ['CaseID', 'Image', 'QC_Status', 'QC_Reason']:
                    for name in cfg['images']:
                        if name in valid:
                            continue
                        exp = cases_exp[name]
                        records = [row for row in qv[1:] if row and row[0] == exp['case_id']]
                        if len(records) == 1 and records[0][1:4] == [name, 'fail', exp['qc_reason']]:
                            score += 0.01
            if cfg.get('chart') and charts and any(c.get('series',0)>=1 for c in charts): score += 0.015
        except Exception: pass
    # ODT 0.15
    odt = await _bytes(f'{OUT_DIR}/report.odt')
    if odt:
        try:
            info = parse_odt(odt)
            txt = info.get('text') or ''; low = txt.lower()
            score += 0.03 * sum(1 for h in ('objective','methods','results','conclusions') if h in low) / 4.0
            if info.get('tables'): score += 0.03
            for name in valid:
                exp=cases_exp[name]
                if exp['case_id'].lower() in low: score += 0.01
                if close(exp['positive_pct'], exp['positive_pct']): pass
            import re
            print('QP_DBG odt heads', sum(1 for h in ('objective','methods','results','conclusions') if h in low), 'tables', len(info.get('tables') or []), 'textlen', len(txt))
            for name in valid:
                exp=cases_exp[name]
                found=False
                for m in re.finditer(r'[-+]?\d+(?:\.\d+)?', txt):
                    try:
                        if abs(float(m.group(0))-exp['positive_pct']) <= 3.0: found=True; break
                    except Exception: pass
                if found: score += 0.005
        except Exception: pass
    nv = len(valid)
    nfail = max(0, len(cfg['images']) - nv)
    max_score = (0.05 + 0.02 + 0.015 + 0.01 + 0.06 + nv * 0.262 + nfail * 0.03
                 + (0.015 if cfg.get('chart') else 0.0))
    return [round(min(score / max_score, 1.0), 3)] if max_score > 0 else [0.0]
