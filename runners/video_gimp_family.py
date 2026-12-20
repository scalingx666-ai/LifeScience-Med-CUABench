"""Video-derived GIMP fluorescence panel task."""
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
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402
from runners.video_common import close, build_ods, build_odt  # noqa: E402
IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'

def load_task(here: Path, cfg: dict):
    return [cb.Task(task_id=cfg['task_id'], description=cfg['description'] + '\n\n' + GUI_ONLY_NOTE,
        metadata={'software': 'GIMP + LibreOffice Calc/Writer', 'workflow': 'video-derived', 'domain': 'video-bio',
                  'source_video': cfg.get('source', {}).get('bvid', '')},
        computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1280, 'height': 900, 'image': desktop_image()}})]

async def setup_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}', check=False)
    await session.write_bytes('/tmp/panel_inputs.tar.gz', (here/'assets'/'inputs.tar.gz').read_bytes())
    await session.run_command(f'tar -xzf /tmp/panel_inputs.tar.gz -C {IN_DIR}', check=False)

    await enforce_gui_only(session)
async def solve_task(task_cfg, session, here: Path, cfg: dict):
    await session.run_command(f'mkdir -p {OUT_DIR}', check=False)
    await session.write_file('/tmp/video_common.py', (BENCH_ROOT/'runners'/'video_common.py').read_text())
    # GIMP Script-Fu
    scm = [
      '(let* ((img (car (gimp-image-new 800 260 RGB)))',
      '       (bg (car (gimp-layer-new img 800 260 RGBA-IMAGE "Background" 100 NORMAL-MODE))))',
      '  (gimp-image-insert-layer img bg 0 -1)',
      '  (gimp-context-set-background (list 255 255 255))',
      '  (gimp-drawable-fill bg BACKGROUND-FILL)',
    ]
    conds = ['Control', 'DrugA', 'DrugB', 'DrugC']
    xs = [10, 205, 400, 595]
    for c, x in zip(conds, xs):
        scm += [
          f'  (let* ((ly (car (gimp-file-load-layer RUN-NONINTERACTIVE img "/home/cua/data/images/{c}.png"))))',
          '    (gimp-image-insert-layer img ly 0 -1)',
          f'    (gimp-item-set-name ly "{c}_panel")',
          '    (gimp-layer-scale ly 180 180 TRUE)',
          f'    (gimp-layer-set-offsets ly {x} 55))',
          f'  (let* ((tl (car (gimp-text-fontname img -1 {x+10} 15 "{c}" 0 TRUE 20 PIXELS "Sans Bold"))))',
          f'    (gimp-item-set-name tl "Label_{c}"))',
        ]
    scm += [
      '  (gimp-xcf-save RUN-NONINTERACTIVE img (car (gimp-image-get-active-layer img)) "/home/cua/out/fluorescence_panel.xcf" "/home/cua/out/fluorescence_panel.xcf")',
      '  (let* ((flat (car (gimp-image-flatten img))))',
      '    (file-png-save-defaults RUN-NONINTERACTIVE img flat "/home/cua/out/fluorescence_panel.png" "/home/cua/out/fluorescence_panel.png"))',
      '  (gimp-image-delete img))']
    await session.write_file('/tmp/panel.scm', '\n'.join(scm) + '\n')
    await session.run_command('timeout 150 gimp -i -b \'(load "/tmp/panel.scm")\' -b \'(gimp-quit 0)\' > /tmp/gimp_panel.log 2>&1', check=False)
    post = r'''
import csv, sys
from pathlib import Path
sys.path.insert(0, '/tmp')
from video_common import build_ods, build_odt
DATA=Path('/home/cua/data'); OUT=Path('/home/cua/out')
rows=list(csv.DictReader(open(DATA/'conditions.csv', newline='')))
ctrl=next(float(r['Mean_Signal']) for r in rows if r['Condition']=='Control')
out_rows=[]
for r in rows:
    mean=float(r['Mean_Signal']); pos=float(r['Positivity'])
    out_rows.append({'Condition':r['Condition'],'Mean_Signal':mean,'Positivity':pos,'Signal_Norm':round(mean/ctrl,4)})
cols=['Condition','Mean_Signal','Positivity','Signal_Norm']
lines=[','.join(cols)]+[','.join(str(r[c]) for c in cols) for r in out_rows]
(OUT/'summary.csv').write_text('\n'.join(lines)+'\n')
ods_rows=[cols]+[[r['Condition'],r['Mean_Signal'],r['Positivity'],{'v':r['Signal_Norm'],'f':f'=ROUND([.B{i+2}]/[.$B$2];4)'}] for i,r in enumerate(out_rows)]
(OUT/'summary.ods').write_bytes(build_ods({'Summary':ods_rows}, chart_sheet='Summary', chart_title='Mean Signal by Condition'))
png=(OUT/'fluorescence_panel.png').read_bytes() if (OUT/'fluorescence_panel.png').exists() else None
sections=[('Objective',['Assemble a labeled four-condition fluorescence panel in GIMP and summarize signal changes in LibreOffice.']),
          ('Methods',['GIMP created an 800x260 white canvas with four 180x180 layers (Control, DrugA, DrugB, DrugC) placed at x=10,205,400,595 and y=55, added text labels, saved a layered XCF and exported PNG; Calc normalized each Mean_Signal to Control and Writer reported the results.']),
          ('Results',['; '.join(f"{r['Condition']}: Mean_Signal={r['Mean_Signal']}, Positivity={r['Positivity']}, Signal_Norm={r['Signal_Norm']}" for r in out_rows)]),
          ('Conclusions',['The GIMP multi-panel figure, Calc workbook and Writer report follow the video-derived fluorescence workflow.'])]
table=[cols]+[[str(r[c]) for c in cols] for r in out_rows]
(OUT/'report.odt').write_bytes(build_odt('Fluorescence Panel Report', sections, table=table, image_png=png, figure_caption='Figure 1. GIMP four-condition fluorescence panel.'))
print('gimp post done')
'''
    await session.write_file('/tmp/gimp_post.py', post)
    await session.run_command('python3 /tmp/gimp_post.py > /tmp/gimp_post.log 2>&1', check=False)

async def evaluate_task(task_cfg, session, here: Path, cfg: dict):
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e=json.loads((here/'reference'/'expected.json').read_text())
    score=0.0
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
    # XCF 0.35
    xb=await _bytes(f'{OUT_DIR}/fluorescence_panel.xcf')
    if xb:
        xi=parse_xcf(xb)
        if xi.get('valid') and xi.get('width')==800 and xi.get('height')==260:
            score+=0.08
            layers={l['name']:l for l in xi['layers']}
            if 'Background' in layers: score+=0.04
            for i,c in enumerate(['Control','DrugA','DrugB','DrugC']):
                l=layers.get(f'{c}_panel')
                if l and l['width']==180 and l['height']==180 and abs(l['x']-[10,205,400,595][i])<=3 and abs(l['y']-55)<=3:
                    score+=0.03
                ll=layers.get(f'Label_{c}')
                if ll and ll.get('text') and c.lower() in ll['text'].lower(): score+=0.0225
    # PNG 0.15
    pb=await _bytes(f'{OUT_DIR}/fluorescence_panel.png')
    if pb:
        if png_info(pb)==(800,260): score+=0.06
        dec=png_to_rgb(pb)
        if dec:
            st=rgb_region_stats(dec[0],dec[1],dec[2],0,0,dec[0],dec[1])
            if st and (1.0-st['white_frac'])>=0.05: score+=0.05
        if len(pb)>=3000: score+=0.04
    # ODS 0.25
    ob=await _bytes(f'{OUT_DIR}/summary.ods')
    if ob:
        try:
            sheets,charts=parse_ods(ob)
            if 'Summary' in sheets:
                vals=sheet_values(sheets,'Summary')
                hdr=[str(x) for x in (vals[0] if vals else [])]
                if hdr[:4]==['Condition','Mean_Signal','Positivity','Signal_Norm']: score+=0.04
                got={str(r[0]):r for r in vals[1:] if r}
                ok=0
                for er in e['rows']:
                    g=got.get(er['Condition'])
                    if g and len(g)>=4:
                        try:
                            if close(float(g[1]),er['Mean_Signal'],rel=0.02,abs_tol=0.5) and close(float(g[2]),er['Positivity'],rel=0.02,abs_tol=0.2) and close(float(g[3]),er['Signal_Norm'],rel=0.03,abs_tol=0.02):
                                ok+=1
                        except Exception: pass
                score+=0.13*ok/len(e['rows'])
                if any(c.get('f') for r in sheets['Summary'][1:] for c in r): score+=0.04
            if charts and any(c.get('series',0)>=1 for c in charts): score+=0.04
        except Exception: pass
    # ODT 0.25
    odt=await _bytes(f'{OUT_DIR}/report.odt')
    if odt:
        try:
            info=parse_odt(odt, expected_png=pb)
            txt=info.get('text') or ''; low=txt.lower()
            score+=0.06*sum(1 for h in ('objective','methods','results','conclusions') if h in low)/4.0
            if info.get('tables'):
                score+=0.05
                joined=' '.join(str(c) for row in info['tables'][0] for c in row)
                if all(c in joined for c in ['Control','DrugA','DrugB','DrugC']): score+=0.04
            import re
            found=0
            for er in e['rows']:
                if any(abs(float(m.group(0))-er['Signal_Norm'])<=max(0.03*abs(er['Signal_Norm']),0.02) for m in re.finditer(r'[-+]?\d+(?:\.\d+)?',txt)):
                    found+=1
            score+=0.05*found/len(e['rows'])
            if any(im.get('size',0)>1000 for im in info.get('images',[])) and info.get('has_draw_image'): score+=0.05
        except Exception: pass
    return [round(min(score/0.98,1.0),3)]
