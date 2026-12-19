"""GUI-only IGV chr22 review task (video-derived; Calc + IGV + Writer)."""
from __future__ import annotations
import json, re, sys
import xml.etree.ElementTree as ET
from pathlib import Path
import cua_bench as cb

BENCH_ROOT = Path(__file__).resolve().parents[3]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.gui_viz_lib import png_info, build_ods, ods_has_chart, zip_text  # noqa: E402
from runners.gui_native_lib import parse_odt  # noqa: E402
from runners.video_common import build_odt  # noqa: E402
from runners.desktop_image import desktop_image  # noqa: E402
from runners.gui_only import GUI_ONLY_NOTE, enforce_gui_only, gui_only_violated  # noqa: E402

HERE = Path(__file__).resolve().parent
ASSETS, REF = HERE / 'assets', HERE / 'reference'
SHARED = HERE.parent / '_assets' / 'igv'
IN_DIR, OUT_DIR = '/home/cua/data', '/home/cua/out'

DESCRIPTION = (
    "本任务取材自 Bilibili 教程「基因组可视化软件IGV的使用方法」(BV1RF411E7KM, https://www.bilibili.com/video/BV1RF411E7KM/)。\n"
    "你是一名统计遗传学研究员，使用 **IGV 图形界面、LibreOffice Calc 与 Writer** 完成 chr22 位点复核。\n"
    "输入（/home/cua/data/）：genotypes.vcf（chr22 真实 1000 Genomes 变异，743 个变异、11 个样本）、chr22.mini.fa 与 chr22.mini.fa.fai、"
    "sample_stats.csv（已由 VCF 整理的 11 个样本统计：sample,n_alt_alleles,n_het,n_hom_alt,n_hom_ref,alt_fraction）、lead_locus_guide.txt（lead 位点与复核区间）。\n\n"
    "任务步骤：\n"
    "1. 在 Calc 中打开 /home/cua/data/sample_stats.csv，创建 /home/cua/out/variant_review.ods：工作表 SampleStats 至少包含 sample,alt_fraction,n_alt_alleles 三列和全部 11 个样本；插入柱状图显示 alt_fraction（或 n_alt_alleles）。\n"
    "2. 在 IGV 中加载本地基因组 /home/cua/data/chr22.mini.fa 与 /home/cua/data/genotypes.vcf，按 lead_locus_guide.txt 的 review_locus（围绕 lead 变异 ±1500 bp）导航，保存快照 /home/cua/out/igv_review.png（至少 1000x600）和会话 /home/cua/out/igv_session.xml（记录 genome、覆盖 lead 位点的 locus 与 genotypes.vcf 资源）。\n"
    "3. 在 Writer 中创建 /home/cua/out/report.odt（英文），含 Objective、Methods、Results、Conclusions 四节、样本统计表格与关键数值，并嵌入 igv_review.png 作为 Figure 1。\n"
    "不要使用终端、shell 或脚本；请通过桌面应用的可见界面完成。所有交付物写到 /home/cua/out/。"
)

def _exp():
    return json.loads((REF / 'expected.json').read_text(encoding='utf-8'))

@cb.tasks_config
def load():
    return [cb.Task(task_id='video-igv-chr22-review', description=DESCRIPTION + '\n\n' + GUI_ONLY_NOTE,
                    metadata={'software': 'IGV + LibreOffice Calc/Writer', 'workflow': 'video-derived',
                              'domain': 'video-bio', 'source_video': 'BV1RF411E7KM'},
                    computer={'provider': 'native', 'setup_config': {'os_type': 'linux', 'width': 1280, 'height': 900, 'image': desktop_image()}})]

@cb.setup_task(split='train')
async def setup(task_cfg: cb.Task, session: cb.DesktopSession):
    await session.run_command(f'mkdir -p {IN_DIR} {OUT_DIR}', check=False)
    await session.write_bytes(f'{IN_DIR}/genotypes.vcf', (ASSETS / 'genotypes.vcf').read_bytes())
    await session.write_bytes(f'{IN_DIR}/chr22.mini.fa.gz', (ASSETS / 'chr22.mini.fa.gz').read_bytes())
    await session.write_file(f'{IN_DIR}/chr22.mini.fa.fai', (ASSETS / 'chr22.mini.fa.fai').read_text())
    await session.run_command(f'gzip -df {IN_DIR}/chr22.mini.fa.gz', check=False)
    for fn in ('sample_stats.csv', 'lead_locus_guide.txt', 'loci_targets.csv'):
        src = SHARED / fn
        if src.exists():
            await session.write_file(f'{IN_DIR}/{fn}', src.read_text())
    await enforce_gui_only(session)

@cb.solve_task(split='train')
async def solve(task_cfg: cb.Task, session: cb.DesktopSession):
    e = _exp(); s = e['summary']
    await session.run_command(f'mkdir -p {OUT_DIR}', check=False)
    rows = [[r['sample'], r['alt_fraction'], r['n_alt_alleles']] for r in e['sample_stats']]
    sheet = [['sample', 'alt_fraction', 'n_alt_alleles']] + rows
    await session.write_bytes(f'{OUT_DIR}/variant_review.ods', build_ods({'SampleStats': sheet}, chart=True))
    lead = s['lead_pos']
    batch = ['genome %s/chr22.mini.fa' % IN_DIR, 'load %s/genotypes.vcf' % IN_DIR,
             'goto 22:%d-%d' % (max(1, lead - 1500), lead + 1500), 'snapshotDirectory %s' % OUT_DIR,
             'snapshot igv_review.png', 'saveSession %s/igv_session.xml' % OUT_DIR, 'exit']
    await session.write_file('/tmp/igv_batch.txt', '\n'.join(batch) + '\n')
    await session.run_command('timeout 150 xvfb-run -a -s "-screen 0 1400x1000x24" igv -b /tmp/igv_batch.txt > /tmp/igv_solve.log 2>&1', check=False)
    png = None
    try:
        if await session.file_exists(f'{OUT_DIR}/igv_review.png'):
            png = await session.read_bytes(f'{OUT_DIR}/igv_review.png')
    except Exception:
        png = None
    samples = '; '.join(f"{r['sample']} {r['alt_fraction']:.4f} ({r['n_alt_alleles']} alt alleles)" for r in e['sample_stats'][:5])
    sections = [
        ('Objective', ['Review chr22 1000 Genomes variant data in IGV and summarize sample allele statistics in Calc/Writer.']),
        ('Methods', ['Loaded chr22.mini.fa and genotypes.vcf in the IGV GUI, navigated around lead variant rs136152 at 22:36655261, saved a snapshot and session, and built a sample statistics chart in LibreOffice Calc.']),
        ('Results', [f"Lead variant: rs136152 at chr22:{lead} C>T (INFO/AF {s['lead_info_af']}, DP {s['lead_info_dp']}). Sample alt fractions include {samples}."]),
        ('Conclusions', ['The IGV snapshot/session and Calc chart/sample table follow the video-derived IGV variant review workflow.']),
    ]
    table = [['sample', 'alt_fraction', 'n_alt_alleles']] + [[str(x) for x in r] for r in rows]
    await session.write_bytes(f'{OUT_DIR}/report.odt', build_odt('IGV chr22 Review Report', sections, table=table, image_png=png, figure_caption='Figure 1. IGV review snapshot.'))

@cb.evaluate_task(split='train')
async def evaluate(task_cfg: cb.Task, session: cb.DesktopSession) -> list[float]:
    if await gui_only_violated(session):
        print('GUI-ONLY VIOLATION detected; score=0')
        return [0.0]
    e = _exp(); exp_s = e['summary']; score = 0.0
    async def _read(n):
        try:
            if await session.file_exists(f'{OUT_DIR}/{n}'):
                return await session.read_file(f'{OUT_DIR}/{n}')
        except Exception:
            pass
        return None
    async def _bytes(n):
        try:
            if await session.file_exists(f'{OUT_DIR}/{n}'):
                return await session.read_bytes(f'{OUT_DIR}/{n}')
        except Exception:
            pass
        return None
    try:
        data = await _bytes('variant_review.ods')
        if data and ods_has_chart(data):
            score += 0.15
            body = zip_text(data) or ''
            if 'HG00096' in body and 'alt_fraction' in body:
                score += 0.20
    except Exception:
        pass
    review_png = await _bytes('igv_review.png')
    try:
        if review_png:
            info = png_info(review_png)
            if info and info[0] >= 1000 and info[1] >= 600:
                score += 0.15
            if len(review_png) >= 8000:
                score += 0.10
    except Exception:
        pass
    x = await _read('igv_session.xml')
    if x:
        try:
            root = ET.fromstring(x)
            if root.tag == 'Session':
                score += 0.05
                if 'chr22.mini.fa' in root.attrib.get('genome', ''):
                    score += 0.07
                m = re.match(r'22:(\d+)-(\d+)$', root.attrib.get('locus', '').strip())
                if m:
                    s0, s1 = int(m.group(1)), int(m.group(2))
                    if s0 <= exp_s['lead_pos'] <= s1 and (s1 - s0) <= 20000:
                        score += 0.08
                paths = [r.attrib.get('path', '') for r in root.findall('.//Resource')]
                if any(p.endswith('genotypes.vcf') for p in paths):
                    score += 0.05
        except Exception:
            pass
    ob = await _bytes('report.odt')
    if ob:
        try:
            info = parse_odt(ob, expected_png=review_png)
            low = (info.get('text') or '').lower()
            score += 0.05 * sum(1 for h in ('objective', 'methods', 'results', 'conclusions') if h in low) / 4.0
            if info.get('tables'):
                score += 0.05
            if any(im.get('size', 0) > 1000 for im in info.get('images', [])) and info.get('has_draw_image'):
                score += 0.05
        except Exception:
            pass
    return [round(min(score, 1.0), 3)]
