"""Video-derived PyMOL task family: protein cleaning and binding-pocket analysis."""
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
from runners.gui_native_lib import parse_ods, sheet_values, parse_odt, png_info, png_to_rgb, rgb_region_stats  # noqa: E402
from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402
from runners.video_common import close, build_ods, build_odt  # noqa: E402
IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'
SHARED = Path(__file__).resolve().parents[1] / 'tasks' / 'video-bio' / '_assets' / 'pymol'

def load_task(here: Path, cfg: dict):
    return [cb.Task(task_id=cfg['task_id'], description=cfg['description'] + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': 'PyMOL + LibreOffice Calc/Writer', 'workflow': 'video-derived', 'domain': 'video-bio',
                  'source_video': cfg.get('source', {}).get('bvid', '')},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1280, 'height': 900, 'image': desktop_image()}})]

async def setup_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}', check=False)
    pdb = cfg['pdb']
    await session.write_bytes(f'{IN_DIR}/{pdb}', (SHARED / pdb).read_bytes())
    if cfg['variant'] == 'clean':
        ref = SHARED / 'structure_stats_1eve.csv'
        if ref.exists():
            await session.write_file(f'{IN_DIR}/structure_stats_1eve.csv', ref.read_text())
    else:
        refname = 'pocket_residues_1eve.csv' if Path(pdb).stem == '1eve' else 'pocket_residues_1p5e.csv'
        ref = SHARED / refname
        if ref.exists():
            await session.write_file(f'{IN_DIR}/{refname}', ref.read_text())

    await enforce_gui_only(session)
def _pml(cfg):
    pdb = cfg['pdb']; stem = Path(pdb).stem
    if cfg['variant'] == 'clean':
        return f'''load /home/cua/data/{pdb}, complex
remove not polymer.protein
remove not chain A
save /home/cua/out/{stem}_clean.pdb, complex
bg_color white
show cartoon, complex
color slate, complex
zoom complex
png /home/cua/out/{stem}_clean.png, width=900, height=650, dpi=100
save /home/cua/out/{stem}_clean.pse
quit
'''
    lig = cfg['ligand_resn']; cutoff = cfg.get('cutoff', 5.0)
    return f'''load /home/cua/data/{pdb}, complex
select ligand, resn {lig} and chain A
select pocket, byres (polymer.protein and chain A within {cutoff} of ligand)
bg_color white
show cartoon, complex
hide cartoon, ligand
show sticks, ligand
show lines, pocket
color yellow, ligand
color cyan, pocket
zoom ligand, 8
png /home/cua/out/pocket.png, width=1000, height=750, dpi=100
save /home/cua/out/pocket.pse
quit
'''

def _post(cfg):
    return r'''
import csv, json, sys
from pathlib import Path
sys.path.insert(0, '/tmp')
from video_common import build_ods, build_odt
CFG = __CFG__
DATA = Path('/home/cua/data'); OUT = Path('/home/cua/out')
pdb = CFG['pdb']; stem = Path(pdb).stem
variant = CFG['variant']
def parse_pdb(path):
    atoms=[]; het=[]; residues=set(); waters=0
    for line in open(path):
        if line.startswith('ATOM'):
            ch=line[21].strip(); resn=line[17:20].strip(); resi=line[22:27].strip()
            x,y,z=float(line[30:38]),float(line[38:46]),float(line[46:54])
            atoms.append((ch,resn,resi,x,y,z)); residues.add((ch,resi,resn))
        elif line.startswith('HETATM'):
            ch=line[21].strip(); resn=line[17:20].strip(); resi=line[22:27].strip()
            x,y,z=float(line[30:38]),float(line[38:46]),float(line[46:54])
            het.append((ch,resn,resi,x,y,z))
            if resn=='HOH': waters+=1
    return atoms,het,residues,waters
atoms,het,residues,waters = parse_pdb(DATA/pdb)
if variant == 'clean':
    n_atoms=sum(1 for a in atoms if a[0]=='A'); n_res=len([r for r in residues if r[0]=='A'])
    rows=[['Metric','Value'],['Atoms',n_atoms],['Residues',n_res],['Chains','A'],['Removed_Waters',waters]]
    cols=['Metric','Value']
    (OUT/'summary.csv').write_text('Metric,Value\nAtoms,%d\nResidues,%d\nChains,A\nRemoved_Waters,%d\n' % (n_atoms,n_res,waters))
    ods_rows=[cols,['Atoms',{'v':n_atoms,'f':'=SUM([Chains.B2:.B2])'}],['Residues',n_res],['Chains','A'],['Removed_Waters',waters]]
    (OUT/'summary.ods').write_bytes(build_ods({'Summary':ods_rows, 'Chains':[['Chain','Atoms'],['A',n_atoms]]}))
    png=(OUT/f'{stem}_clean.png').read_bytes() if (OUT/f'{stem}_clean.png').exists() else None
    sections=[('Objective',[CFG.get('objective','Clean the protein structure in PyMOL and report structure counts.')]),
              ('Methods',['Loaded the PDB in PyMOL, removed waters/non-protein/other chains, saved a cleaned PDB, PNG render and PSE session, and summarized counts in LibreOffice Calc and Writer.']),
              ('Results',[f'Clean chain A: {n_atoms} protein atoms, {n_res} residues, removed {waters} water atoms; original ligand/heteroatoms were removed.']),
              ('Conclusions',['The cleaned structure and counts follow the video-derived PyMOL preparation workflow.'])]
    table=[['Metric','Value'],['Atoms',str(n_atoms)],['Residues',str(n_res)],['Chains','A'],['Removed_Waters',str(waters)]]
    (OUT/'report.odt').write_bytes(build_odt(CFG['task_id']+' Report', sections, table=table, image_png=png, figure_caption='Figure 1. Cleaned protein in PyMOL.'))
else:
    lig = CFG['ligand_resn']; cutoff=float(CFG.get('cutoff',5.0))
    lig_atoms=[h for h in het if h[0]=='A' and h[1]==lig]
    best={}
    for a in atoms:
        if a[0] != 'A': continue
        md=1e9
        for l in lig_atoms:
            d=((a[3]-l[3])**2+(a[4]-l[4])**2+(a[5]-l[5])**2)**0.5
            if d<md: md=d
        key=(a[0],a[1],a[2])
        if md<=cutoff and (key not in best or md<best[key]): best[key]=md
    rows=[]
    for (ch,rn,ri),md in sorted(best.items(), key=lambda kv: int(kv[0][2])):
        rows.append({'Chain':ch,'ResName':rn,'ResNum':ri,'MinDistance_A':round(md,3)})
    cols=['Chain','ResName','ResNum','MinDistance_A']
    lines=[','.join(cols)]+[','.join(str(r[c]) for c in cols) for r in rows]
    (OUT/'pocket_residues.csv').write_text('\n'.join(lines)+'\n')
    source = [['MinDistance_A']] + [[best[r['Chain'], r['ResName'], r['ResNum']]] for r in rows]
    ods_rows=[cols]+[[r['Chain'],r['ResName'],r['ResNum'],{'v':r['MinDistance_A'],'f':f'=ROUND([Source.A{i+2}];3)'}] for i,r in enumerate(rows)]
    (OUT/'summary.ods').write_bytes(build_ods({'Pocket':ods_rows, 'Source':source}))
    png=(OUT/'pocket.png').read_bytes() if (OUT/'pocket.png').exists() else None
    sections=[('Objective',[CFG.get('objective','Identify ligand-pocket residues in PyMOL and report them.')]),
              ('Methods',[f'Loaded {pdb} in PyMOL, selected {lig} chain A and protein residues within {cutoff} A, rendered a pocket PNG and PSE, and reported residue contacts in Calc/Writer.']),
              ('Results',[f'{len(rows)} protein residues within {cutoff} A of {lig}; closest contacts: ' + ', '.join(f"{r['ResName']}{r['ResNum']}({r['MinDistance_A']})" for r in rows[:5])]),
              ('Conclusions',['Pocket contact residues and PyMOL render follow the video-derived binding-site visualization workflow.'])]
    table=[cols]+[[str(r[c]) for c in cols] for r in rows]
    (OUT/'report.odt').write_bytes(build_odt(CFG['task_id']+' Report', sections, table=table, image_png=png, figure_caption='Figure 1. Ligand binding pocket in PyMOL.'))
print('pymol post done', variant)
'''.replace('__CFG__', repr(cfg))

async def solve_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {OUT_DIR}', check=False)
    await session.write_file('/tmp/video_common.py', (BENCH_ROOT / 'runners' / 'video_common.py').read_text())
    await session.write_file('/tmp/pymol_script.pml', _pml(cfg))
    await session.run_command('timeout 150 xvfb-run -a pymol -cq /tmp/pymol_script.pml > /tmp/pymol.log 2>&1', check=False)
    await session.write_file('/tmp/pymol_post.py', _post(cfg))
    await session.run_command('python3 /tmp/pymol_post.py > /tmp/pymol_post.log 2>&1', check=False)

def _pocket_credit(rows, residues):
    """One independent identity and distance check per expected residue."""
    expected = {(r['Chain'], r['ResName'], r['ResNum']): r['MinDistance_A'] for r in residues}
    distances = {}
    for row in rows:
        if len(row) != 4:
            continue
        key = tuple(value.strip() for value in row[:3])
        distances.setdefault(key, []).append(row[3])
    # Count surplus rows and reject ambiguous matches instead of taking the
    # last value for a duplicated key. Missing rows earn no distance credit.
    matched = [k for k in expected if len(distances.get(k, ())) == 1]
    correct = sum(close(distances[k][0], expected[k], rel=0.05, abs_tol=0.15) for k in matched)
    return (0.24 * len(matched) + 0.10 * correct) / max(len(expected), len(rows), 1)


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
    png_name = f"{Path(cfg['pdb']).stem}_clean.png" if variant=='clean' else 'pocket.png'
    pse_name = f"{Path(cfg['pdb']).stem}_clean.pse" if variant=='clean' else 'pocket.pse'
    # native structures/CSV 0.40
    if variant == 'clean':
        pdb_txt = await _text(f'{OUT_DIR}/{Path(cfg["pdb"]).stem}_clean.pdb')
        if pdb_txt:
            atom_lines = [l for l in pdb_txt.splitlines() if l.startswith('ATOM')]
            het_lines = [l for l in pdb_txt.splitlines() if l.startswith('HETATM')]
            chains = {l[21].strip() for l in atom_lines if len(l) > 21}
            residues = {(l[21].strip(), l[22:27].strip()) for l in atom_lines if len(l) > 27}
            if not het_lines: score += 0.10
            if chains <= {'A'}: score += 0.05
            if abs(len(atom_lines) - e['atoms']) <= max(5, int(0.01*e['atoms'])): score += 0.15
            if abs(len(residues) - e['residues']) <= max(3, int(0.01*e['residues'])): score += 0.10
        txt = await _text(f'{OUT_DIR}/summary.csv')
        if txt:
            import csv as _csv
            metrics = {}
            for row in _csv.reader(txt.splitlines()):
                if len(row) >= 2:
                    metrics.setdefault(row[0].strip(), []).append(row[1].strip())
            if metrics.get('Atoms') == [str(e['atoms'])]: score += 0.08
            if metrics.get('Residues') == [str(e['residues'])]: score += 0.05
    else:
        txt = await _text(f'{OUT_DIR}/pocket_residues.csv')
        if txt:
            import csv as _csv
            rr = [r for r in _csv.reader(txt.splitlines()) if any(x.strip() for x in r)]
            if rr and [h.strip() for h in rr[0]] == ['Chain','ResName','ResNum','MinDistance_A']:
                score += 0.06
                score += _pocket_credit(rr[1:], e['residues'])
    # PNG + PSE 0.25
    pb = await _bytes(f'{OUT_DIR}/{png_name}')
    if pb:
        info = png_info(pb)
        if info and info[0] >= 600 and info[1] >= 400: score += 0.08
        dec = png_to_rgb(pb)
        if dec:
            stt = rgb_region_stats(dec[0], dec[1], dec[2], 0, 0, dec[0], dec[1])
            if stt and (1.0 - stt['white_frac']) >= 0.03: score += 0.06
        if len(pb) >= 5000: score += 0.03
    pse = await _bytes(f'{OUT_DIR}/{pse_name}')
    if pse and len(pse) > 1000: score += 0.08
    # ODS 0.15
    ob = await _bytes(f'{OUT_DIR}/summary.ods')
    if ob:
        try:
            sheets, charts = parse_ods(ob)
            if variant == 'clean' and 'Summary' in sheets:
                vals = sheet_values(sheets, 'Summary')
                d = {str(r[0]): r[1] for r in vals[1:] if r and len(r) >= 2}
                try:
                    if int(float(d.get('Atoms'))) == e['atoms']: score += 0.05
                    if int(float(d.get('Residues'))) == e['residues']: score += 0.04
                except Exception: pass
                if any(len(r) > 1 and False for r in []): pass
                if any(len(row) > 1 and isinstance(row[1], dict) and row[1].get('f') for row in sheets['Summary'][1:]): score += 0.03
            elif variant == 'pocket' and 'Pocket' in sheets:
                vals = sheet_values(sheets, 'Pocket')
                if len(vals) >= len(e['residues']) + 1: score += 0.06
                if any(len(row) > 3 and isinstance(row[3], dict) and row[3].get('f') for row in sheets['Pocket'][1:]): score += 0.03
        except Exception: pass
    # ODT 0.20
    odt = await _bytes(f'{OUT_DIR}/report.odt')
    if odt:
        try:
            info = parse_odt(odt)
            low = (info.get('text') or '').lower()
            score += 0.06 * sum(1 for h in ('objective','methods','results','conclusions') if h in low) / 4.0
            if info.get('tables'):
                score += 0.05
                if variant == 'clean':
                    joined = ' '.join(str(c) for row in info['tables'][0] for c in row)
                    if str(e['atoms']) in joined or str(e['residues']) in joined: score += 0.03
                else:
                    joined = ' '.join(str(c) for row in info['tables'][0] for c in row)
                    if any(r['ResNum'] in joined for r in e['residues'][:3]): score += 0.03
            if any(im.get('size', 0) > 1000 for im in info.get('images', [])) and info.get('has_draw_image'): score += 0.06
        except Exception: pass
    print('PYMOL_DBG final', round(score,4), variant)
    norm = 1.10 if variant == 'clean' else 0.94
    return [round(min(score / norm, 1.0), 3)]
