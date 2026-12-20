"""Video-derived IGV task family (lead locus / region summary / two-locus panel)."""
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
from runners.gui_native_lib import parse_ods, sheet_values, parse_odt, parse_xcf, png_info, png_to_rgb, rgb_region_stats  # noqa: E402
from runners.desktop_image import desktop_image  # noqa: E402
from runners.native_checks import worksheet_fraction
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402
from runners.video_common import close, build_ods, build_odt  # noqa: E402

IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'
SHARED = Path(__file__).resolve().parents[1] / 'tasks' / 'video-bio' / '_assets' / 'igv'

def load_task(here: Path, cfg: dict):
    return [cb.Task(task_id=cfg['task_id'], description=cfg['description'] + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': cfg.get('software', 'IGV + LibreOffice Calc/Writer'), 'workflow': 'video-derived',
                  'domain': 'video-bio', 'source_video': cfg.get('source', {}).get('bvid', '')},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1400, 'height': 950, 'image': desktop_image()}})]

async def setup_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}', check=False)
    await session.write_bytes(f'{IN_DIR}/genotypes.vcf', (SHARED / 'genotypes.vcf').read_bytes())
    await session.write_bytes(f'{IN_DIR}/chr22.mini.fa.gz', (SHARED / 'chr22.mini.fa.gz').read_bytes())
    await session.write_file(f'{IN_DIR}/chr22.mini.fa.fai', (SHARED / 'chr22.mini.fa.fai').read_text())
    await session.run_command(f'gzip -df {IN_DIR}/chr22.mini.fa.gz', check=False)
    for fn in ('variant_table.csv', 'loci_targets.csv', 'sample_stats.csv', 'lead_locus_guide.txt'):
        src = SHARED / fn
        if src.exists():
            await session.write_file(f'{IN_DIR}/{fn}', src.read_text())

    await enforce_gui_only(session)
def _analysis_py(cfg):
    return r'''
import csv, json, statistics as st, sys
from pathlib import Path
sys.path.insert(0, '/tmp')
from video_common import build_ods, build_odt
CFG = __CFG__
DATA = Path('/home/cua/data'); OUT = Path('/home/cua/out')
lines = [l.rstrip() for l in open(DATA/'genotypes.vcf') if l.strip()]
hdr = [l for l in lines if l.startswith('#CHROM')][0].split('\t')
samples = hdr[9:]
recs = [l.split('\t') for l in lines if not l.startswith('#')]
def info_get(r, key):
    for kv in r[7].split(';'):
        if kv.startswith(key + '='):
            return kv.split('=', 1)[1]
    return None
def af_of(r):
    try: return float(info_get(r, 'AF'))
    except Exception: return -1.0
variant = CFG['variant']
if variant == 'lead':
    best = None
    for r in recs:
        af = af_of(r); pos = int(r[1]); dp = int(info_get(r, 'DP') or 0)
        if best is None or af > best[0] or (af == best[0] and pos < best[1]):
            best = (af, pos, r, dp)
    af, pos, r, dp = best
    row = [r[2], r[0], pos, r[3], r[4], af, dp]
    (OUT/'lead_variant.csv').write_text('rsid,chrom,pos,ref,alt,info_af,info_dp\n' + ','.join(str(x) for x in row) + '\n')
    sheets = {'Lead': [['rsid','chrom','pos','ref','alt','info_af','info_dp'],
                       [row[0], row[1], row[2], row[3], row[4], {'v': row[5], 'f': '=MAX(0;[Source.A2])'}, row[6]]],
              'Source': [['INFO_AF'], [af]]}
    (OUT/'summary.ods').write_bytes(build_ods(sheets))
    png = (OUT/'igv_review.png').read_bytes() if (OUT/'igv_review.png').exists() else None
    table = [['rsid','chrom','pos','ref','alt','info_af','info_dp'], [str(x) for x in row]]
    sections = [
      ('Objective', [CFG.get('objective', 'Identify the lead chr22 variant and review it in IGV.')]),
      ('Methods', ['Parsed genotypes.vcf, selected the variant with maximum INFO/AF (tie: smallest POS), navigated IGV to +/-1000 bp around it, saved a snapshot and session XML, and reported values in Calc/Writer.']),
      ('Results', [f'Lead variant: {row[0]} at 22:{pos} {row[3]}>{row[4]}, INFO/AF={af}, INFO/DP={dp}.']),
      ('Conclusions', ['The lead variant and IGV review snapshot were generated from the video-derived IGV workflow.'])]
    (OUT/'report.odt').write_bytes(build_odt(CFG['task_id'] + ' Report', sections, table=table, image_png=png, figure_caption='Figure 1. IGV review snapshot.'))
elif variant == 'region':
    regions = CFG['regions']
    rows = []
    for reg in regions:
        a, b = reg['start'], reg['end']
        rs = [r for r in recs if a <= int(r[1]) < b]
        snp = sum(1 for r in rs if len(r[3]) == 1 and all(len(x) == 1 for x in r[4].split(',')))
        afs = [max(0.0, af_of(r)) for r in rs]
        rows.append({'Region': reg['name'], 'Start': a, 'End': b, 'N_Variants': len(rs), 'N_SNP': snp,
                     'N_INDEL': len(rs) - snp, 'Mean_AF': round(st.mean(afs), 4) if afs else 0.0})
    cols = ['Region','Start','End','N_Variants','N_SNP','N_INDEL','Mean_AF']
    lines_out = [','.join(cols)] + [','.join(str(r[c]) for c in cols) for r in rows]
    (OUT/'region_summary.csv').write_text('\n'.join(lines_out) + '\n')
    ods_rows = [cols]
    for i, r in enumerate(rows):
        ods_rows.append([r['Region'], r['Start'], r['End'], r['N_Variants'], r['N_SNP'],
                         {'v': r['N_INDEL'], 'f': f'=[.D{i+2}]-[.E{i+2}]'}, r['Mean_AF']])
    (OUT/'region_stats.ods').write_bytes(build_ods({'Regions': ods_rows}, chart_sheet='Regions', chart_title='Variants per region'))
    png = (OUT/'region_review.png').read_bytes() if (OUT/'region_review.png').exists() else None
    sections = [
      ('Objective', [CFG.get('objective', 'Count variants and SNPs in three chr22 regions and review the first region in IGV.')]),
      ('Methods', ['Parsed genotypes.vcf, split the variant span into three regions (start inclusive, end exclusive), counted variants/SNPs/indels and mean INFO/AF, and reviewed the first region in IGV with a snapshot/session.']),
      ('Results', ['; '.join(f"{r['Region']}: {r['N_Variants']} variants, {r['N_SNP']} SNPs, {r['N_INDEL']} indels, mean AF {r['Mean_AF']}" for r in rows)]),
      ('Conclusions', ['Region counts and the IGV snapshot are reported in region_summary.csv, region_stats.ods and this report.'])]
    table = [cols] + [[str(r[c]) for c in cols] for r in rows]
    (OUT/'report.odt').write_bytes(build_odt(CFG['task_id'] + ' Report', sections, table=table, image_png=png, figure_caption='Figure 1. IGV review of first region.'))
print('igv analysis done', variant)
'''.replace('__CFG__', repr(cfg))

async def solve_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {OUT_DIR}', check=False)
    await session.write_file('/tmp/video_common.py', (BENCH_ROOT / 'runners' / 'video_common.py').read_text())
    # Determine lead/min positions from a tiny host-free python call? just compute from shared VCF on host
    exp = json.loads((here / 'reference' / 'expected.json').read_text())
    variant = cfg['variant']
    batch = []
    if variant == 'lead':
        lead = exp['lead_pos']
        batch = [f'genome {IN_DIR}/chr22.mini.fa', f'load {IN_DIR}/genotypes.vcf',
                 f'goto 22:{lead-1000}-{lead+1000}', f'snapshotDirectory {OUT_DIR}',
                 'snapshot igv_review.png', f'saveSession {OUT_DIR}/igv_session.xml', 'exit']
    elif variant == 'region':
        lead = exp['regions'][0]['start']
        end = exp['regions'][0]['end']
        batch = [f'genome {IN_DIR}/chr22.mini.fa', f'load {IN_DIR}/genotypes.vcf',
                 f'goto 22:{lead}-{end}', f'snapshotDirectory {OUT_DIR}',
                 'snapshot region_review.png', f'saveSession {OUT_DIR}/region_session.xml', 'exit']
    elif variant == 'panel':
        lead = exp['lead_pos']; minp = exp['min_pos']
        batch = [f'genome {IN_DIR}/chr22.mini.fa', f'load {IN_DIR}/genotypes.vcf',
                 f'goto 22:{lead-1000}-{lead+1000}', f'snapshotDirectory {OUT_DIR}',
                 'snapshot locus_lead.png', f'saveSession {OUT_DIR}/locus_lead_session.xml',
                 f'goto 22:{minp}-{minp+2000}', 'snapshot locus_min.png',
                 f'saveSession {OUT_DIR}/locus_min_session.xml', 'exit']
    await session.write_file('/tmp/igv_batch.txt', '\n'.join(batch) + '\n')
    await session.run_command(
        'timeout 150 xvfb-run -a -s "-screen 0 1400x1000x24" igv -b /tmp/igv_batch.txt > /tmp/igv.log 2>&1', check=False)
    if variant == 'panel':
        scm = [
            '(let* ((img (car (gimp-image-new 1280 420 RGB)))',
            '       (bg (car (gimp-layer-new img 1280 420 RGBA-IMAGE "Background" 100 NORMAL-MODE))))',
            '  (gimp-image-insert-layer img bg 0 -1)',
            '  (gimp-context-set-background (list 255 255 255))',
            '  (gimp-drawable-fill bg BACKGROUND-FILL)',
            '  (let* ((ly (car (gimp-file-load-layer RUN-NONINTERACTIVE img "/home/cua/out/locus_lead.png"))))',
            '    (gimp-image-insert-layer img ly 0 -1)',
            '    (gimp-item-set-name ly "Locus_Lead")',
            '    (gimp-layer-scale ly 610 350 TRUE)',
            '    (gimp-layer-set-offsets ly 15 45))',
            '  (let* ((ly (car (gimp-file-load-layer RUN-NONINTERACTIVE img "/home/cua/out/locus_min.png"))))',
            '    (gimp-image-insert-layer img ly 0 -1)',
            '    (gimp-item-set-name ly "Locus_Min")',
            '    (gimp-layer-scale ly 610 350 TRUE)',
            '    (gimp-layer-set-offsets ly 655 45))',
            '  (let* ((tl (car (gimp-text-fontname img -1 30 8 "Lead variant locus" 0 TRUE 22 PIXELS "Sans Bold"))))',
            '    (gimp-item-set-name tl "Label_Lead"))',
            '  (let* ((tl (car (gimp-text-fontname img -1 670 8 "First variant locus" 0 TRUE 22 PIXELS "Sans Bold"))))',
            '    (gimp-item-set-name tl "Label_Min"))',
            '  (gimp-xcf-save RUN-NONINTERACTIVE img (car (gimp-image-get-active-layer img)) "/home/cua/out/igv_panel.xcf" "/home/cua/out/igv_panel.xcf")',
            '  (let* ((flat (car (gimp-image-flatten img))))',
            '    (file-png-save-defaults RUN-NONINTERACTIVE img flat "/home/cua/out/igv_panel.png" "/home/cua/out/igv_panel.png"))',
            '  (gimp-image-delete img))']
        await session.write_file('/tmp/igv_panel.scm', '\n'.join(scm) + '\n')
        await session.run_command(
            'timeout 150 gimp -i -b \'(load "/tmp/igv_panel.scm")\' -b \'(gimp-quit 0)\' > /tmp/igv_gimp.log 2>&1', check=False)
        # build ODS/ODT for panel using a small script
        panel_py = f"""
import json, sys
sys.path.insert(0, '/tmp')
from video_common import build_ods, build_odt
from pathlib import Path
OUT=Path('/home/cua/out')
exp=__EXP__
rows=[['Metric','Value'],['Lead_Pos',exp['lead_pos']],['Lead_Region','22:%d-%d'%(exp['lead_pos']-1000,exp['lead_pos']+1000)],['Min_Pos',dict(v=exp['min_pos'],f='=[.B2]-%d'%(exp['lead_pos']-exp['min_pos']))],['Min_Region','22:%d-%d'%(exp['min_pos'],exp['min_pos']+2000)]]
(OUT/'summary.ods').write_bytes(build_ods({{'Summary':rows}}, chart_sheet='Summary', chart_title='IGV loci summary'))
png=(OUT/'igv_panel.png').read_bytes() if (OUT/'igv_panel.png').exists() else None
sections=[('Objective',['Create a two-locus IGV review panel for the lead and first chr22 variants.']),('Methods',['IGV batch navigated to two loci and saved snapshots/sessions; GIMP assembled a labeled two-panel XCF and PNG; LibreOffice summarized the loci.']),('Results',[f"Lead locus 22:{exp['lead_pos']-1000}-{exp['lead_pos']+1000}; first variant locus 22:{exp['min_pos']}-{exp['min_pos']+2000}."]),('Conclusions',['The two-locus IGV panel and summary were generated following the video-derived IGV workflow.'])]
(OUT/'report.odt').write_bytes(build_odt('IGV Two-Locus Panel Report', sections, table=rows, image_png=png, figure_caption='Figure 1. IGV two-locus GIMP panel.'))
""".replace('__EXP__', repr({'lead_pos': exp['lead_pos'], 'min_pos': exp['min_pos']}))
        await session.write_file('/tmp/panel_post.py', panel_py)
        await session.run_command('python3 /tmp/panel_post.py > /tmp/igv_panel_post.log 2>&1', check=False)
    else:
        await session.write_file('/tmp/igv_analysis.py', _analysis_py(cfg))
        await session.run_command('python3 /tmp/igv_analysis.py > /tmp/igv_analysis.log 2>&1', check=False)

async def evaluate_task(task_cfg, session, here: Path, cfg: dict):
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e = json.loads((here / 'reference' / 'expected.json').read_text())
    variant = cfg['variant']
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
    import csv as _csv, re
    import xml.etree.ElementTree as ET
    def check_session(txt, locus_ok):
        if not txt: return 0.0
        try:
            root = ET.fromstring(txt)
            if root.tag != 'Session': return 0.0
            sc = 0.0
            if 'chr22.mini.fa' in root.attrib.get('genome', ''): sc += 0.35
            m = re.match(r'22:(\d+)-(\d+)$', root.attrib.get('locus', '').strip())
            if m and locus_ok(int(m.group(1)), int(m.group(2))): sc += 0.45
            paths = [r.attrib.get('path', '') for r in root.findall('.//Resource')]
            if any(p.endswith('genotypes.vcf') for p in paths): sc += 0.20
            return sc
        except Exception:
            return 0.0
    if variant == 'lead':
        txt = await _text(f'{OUT_DIR}/lead_variant.csv')
        if txt:
            rr = [x for x in _csv.reader(txt.splitlines()) if any(y.strip() for y in x)]
            if rr and [h.strip() for h in rr[0]] == ['rsid','chrom','pos','ref','alt','info_af','info_dp'] and len(rr) > 1:
                g = rr[1]
                try:
                    ok = (len(rr) == 2 and len(g) == 7 and g[0].strip() == e['lead_rsid']
                          and g[1].strip() == e['chrom'] and float(g[2]) == e['lead_pos']
                          and g[3].strip() == e['lead_ref'] and g[4].strip() == e['lead_alt']
                          and close(float(g[5]), e['lead_info_af'], rel=0.02, abs_tol=0.01)
                          and float(g[6]) == e['lead_info_dp'])
                except ValueError:
                    ok = False
                score += 0.25 if ok else 0.0
        ob = await _bytes(f'{OUT_DIR}/summary.ods')
        if ob:
            try:
                sh, ch = parse_ods(ob)
                if 'Lead' in sh:
                    vals = sheet_values(sh, 'Lead')
                    header = ['rsid', 'chrom', 'pos', 'ref', 'alt', 'info_af', 'info_dp']
                    target = [e['chrom'] if k == 'chrom' else e['lead_' + k] for k in header]
                    fraction = worksheet_fraction(vals, header, [target], tolerances={'info_af': .0001})
                    score += .12 * fraction
                    if fraction and any(c.get('f') for c in sh['Lead'][1]):
                        score += .03
            except Exception:
                pass
        pb = await _bytes(f'{OUT_DIR}/igv_review.png')
        if pb:
            info = png_info(pb)
            if info and info[0] >= 900 and info[1] >= 500: score += 0.08
            if len(pb) >= 8000: score += 0.05
        score += 0.12 * check_session(await _text(f'{OUT_DIR}/igv_session.xml'), lambda a, b: a <= e['lead_pos'] <= b and (b - a) <= 3000)
        odt = await _bytes(f'{OUT_DIR}/report.odt')
        if odt:
            try:
                info = parse_odt(odt, expected_png=pb)
                low = (info['text'] or '').lower()
                score += 0.08 * sum(1 for h in ('objective','methods','results','conclusions') if h in low) / 4.0
                if info.get('tables'): score += 0.05
                if e['lead_rsid'].lower() in low: score += 0.04
                if any(im.get('size', 0) > 1000 for im in info.get('images', [])) and info.get('has_draw_image'): score += 0.08
            except Exception: pass
    elif variant == 'region':
        txt = await _text(f'{OUT_DIR}/region_summary.csv')
        if txt:
            rr = [x for x in _csv.reader(txt.splitlines()) if any(y.strip() for y in x)]
            if rr and [h.strip() for h in rr[0]] == ['Region','Start','End','N_Variants','N_SNP','N_INDEL','Mean_AF']:
                score += 0.08
                rows = rr[1:]
                ok = 0
                for exp in e['regions']:
                    matches = [r for r in rows if r[0].strip() == exp['name']]
                    if len(matches) != 1 or len(matches[0]) != 7:
                        continue
                    try:
                        *counts, af = map(float, matches[0][1:])
                    except ValueError:
                        continue
                    keys = ('start', 'end', 'N_Variants', 'N_SNP', 'N_INDEL')
                    if counts == [exp[k] for k in keys] and close(af, exp['Mean_AF'], rel=0.05, abs_tol=0.005):
                        ok += 1
                score += 0.27 * ok / max(len(rows), len(e['regions']))
        ob = await _bytes(f'{OUT_DIR}/region_stats.ods')
        if ob:
            try:
                sh, ch = parse_ods(ob)
                if 'Regions' in sh:
                    vals = sheet_values(sh, 'Regions')
                    header = ['Region','Start','End','N_Variants','N_SNP','N_INDEL','Mean_AF']
                    expected = [[r['name'], r['start'], r['end'], r['N_Variants'], r['N_SNP'],
                                 r['N_INDEL'], r['Mean_AF']] for r in e['regions']]
                    fraction = worksheet_fraction(vals, header, expected, tolerances={'Mean_AF': .0001})
                    score += .10 * fraction
                    if fraction and any(c.get('f') for row in sh['Regions'][1:] for c in row):
                        score += .04
                    if fraction and any(c.get('series', 0) >= 1 for c in ch):
                        score += .04
            except Exception: pass
        pb = await _bytes(f'{OUT_DIR}/region_review.png')
        if pb:
            info = png_info(pb)
            if info and info[0] >= 900 and info[1] >= 500: score += 0.07
            if len(pb) >= 8000: score += 0.04
        r0 = e['regions'][0]
        # Old Oracle runs saved igv_session.xml. Prefer the documented file even
        # when it is empty. The region is half-open, IGV's display is inclusive.
        path = f'{OUT_DIR}/region_session.xml'
        if not await session.file_exists(path):
            path = f'{OUT_DIR}/igv_session.xml'
        score += 0.11 * check_session(
            await _text(path),
            lambda a, b: a <= r0['start'] and b >= r0['end'] - 1 and b - a <= 12000,
        )
        odt = await _bytes(f'{OUT_DIR}/report.odt')
        if odt:
            try:
                info = parse_odt(odt, expected_png=pb)
                low = (info['text'] or '').lower()
                score += 0.07 * sum(1 for h in ('objective','methods','results','conclusions') if h in low) / 4.0
                if info.get('tables'): score += 0.04
                if any(im.get('size', 0) > 1000 for im in info.get('images', [])) and info.get('has_draw_image'): score += 0.08
            except Exception: pass
    elif variant == 'panel':
        for name in ('locus_lead.png', 'locus_min.png'):
            pb = await _bytes(f'{OUT_DIR}/{name}')
            if pb:
                info = png_info(pb)
                if info and info[0] >= 800 and info[1] >= 500: score += 0.05
                if len(pb) >= 8000: score += 0.03
        sl = check_session(await _text(f'{OUT_DIR}/locus_lead_session.xml'), lambda a, b: a <= e['lead_pos'] <= b and (b - a) <= 3000)
        sm = check_session(await _text(f'{OUT_DIR}/locus_min_session.xml'), lambda a, b: a <= e['min_pos'] <= b and (b - a) <= 3000)
        print('IGV_DBG sessions', round(sl,3), round(sm,3), 'pos', e['lead_pos'], e['min_pos'], 'score_before', round(score,3))
        score += 0.10 * sl
        score += 0.08 * sm
        xb = await _bytes(f'{OUT_DIR}/igv_panel.xcf')
        if xb:
            xi = parse_xcf(xb)
            print('IGV_DBG xcf', {k: xi.get(k) for k in ('valid','width','height')}, [(l.get('name'), (l.get('text') or '')[:30]) for l in xi.get('layers',[])])
            if xi.get('valid') and xi.get('width') == 1280 and xi.get('height') == 420:
                score += 0.07
                layers = {l['name']: l for l in xi['layers']}
                for nm in ('Background', 'Locus_Lead', 'Locus_Min'):
                    if nm in layers: score += 0.02
                for nm, txtv in (('Label_Lead', 'Lead variant locus'), ('Label_Min', 'First variant locus')):
                    l = layers.get(nm)
                    if l and l.get('text') and txtv.lower() in l['text'].lower(): score += 0.02
        pb = await _bytes(f'{OUT_DIR}/igv_panel.png')
        if pb:
            info = png_info(pb)
            print('IGV_DBG panelpng', info, len(pb), 'score_pre_png', round(score,3))
            if info == (1280, 420): score += 0.05
            dec = png_to_rgb(pb)
            if dec:
                stt = rgb_region_stats(dec[0], dec[1], dec[2], 0, 0, dec[0], dec[1])
                if stt and (1.0 - stt['white_frac']) > 0.005: score += 0.05
        ob = await _bytes(f'{OUT_DIR}/summary.ods')
        if ob:
            try:
                sh, ch = parse_ods(ob)
                if 'Summary' in sh:
                    vals = sheet_values(sh, 'Summary')
                    print('IGV_DBG ods panel', vals, 'raw1', sh['Summary'][1] if len(sh['Summary'])>1 else None)
                    lead, first = e['lead_pos'], e['min_pos']
                    expected = [['Lead_Pos', lead], ['Lead_Region', f'22:{lead-1000}-{lead+1000}'],
                                ['Min_Pos', first], ['Min_Region', f'22:{first}-{first+2000}']]
                    fraction = worksheet_fraction(vals, ['Metric', 'Value'], expected, allow_extra=True)
                    score += .06 * fraction
                    if fraction and any(c.get('f') for row in sh['Summary'][1:] for c in row):
                        score += .02
                else:
                    print('IGV_DBG ods sheets', list(sh.keys()))
            except Exception: pass
        odt = await _bytes(f'{OUT_DIR}/report.odt')
        if odt:
            try:
                info = parse_odt(odt, expected_png=pb)
                low = (info['text'] or '').lower()
                print('IGV_DBG odt panel heads', [h for h in ('objective','methods','results','conclusions') if h in low], 'tables', len(info.get('tables') or []), 'imgs', info.get('images'), 'drawimg', info.get('has_draw_image'), 'txt', (info.get('text') or '')[:120])
                score += 0.05 * sum(1 for h in ('objective','methods','results','conclusions') if h in low) / 4.0
                if info.get('tables'): score += 0.04
                if any(im.get('size', 0) > 1000 for im in info.get('images', [])) and info.get('has_draw_image'): score += 0.06
            except Exception: pass
    print('IGV_DBG final score', round(score,4), 'variant', variant)
    norm = {'lead': 0.90, 'region': 0.94, 'panel': 0.84}.get(variant, 1.0)
    return [round(min(score / norm, 1.0), 3)]
