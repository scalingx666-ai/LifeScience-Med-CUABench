import asyncio
import importlib.util
import io
import json
from pathlib import Path
import zipfile

import pytest
from PIL import Image

from runners.gui_native_lib import parse_odt
from runners.video_common import build_odt
from runners.video_imagej_family import _summary_agreement, SPECS

ROOT = Path(__file__).resolve().parents[1]


def flagship(name):
    path = ROOT / 'tasks' / 'gui-flagship' / name / 'test_task.py'
    spec = importlib.util.spec_from_file_location('fixture', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def score(task, files):
    return asyncio.run(task.mod.evaluate(task.mod.load()[0], task.MockSession(files)))[0]


def rewrite(data, change):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, 'w') as dest:
        for entry in src.infolist():
            dest.writestr(entry, change(entry.filename, src.read(entry)))
    return out.getvalue()


IMAGEJ = 'imagej-fluor-batch-report'
QUPATH = 'qupath-ihc-full-workflow'


@pytest.mark.parametrize('name,other,png', [
    (IMAGEJ, QUPATH, 'qupath_overlay.png'),
    (QUPATH, IMAGEJ, 'fluorescence_figure.png'),
])
def test_swapped_report_figure_loses_only_figure_points(name, other, png):
    task = flagship(name)
    files = task._golden_files()
    assert score(task, files) == 1.0
    wrong = next(v for k, v in flagship(other)._golden_files().items() if k.endswith('/' + png))
    report = '/home/cua/out/' + ('fluorescence_report.odt' if name == IMAGEJ else 'ihc_report.odt')
    files[report] = rewrite(files[report], lambda n, b: wrong if n.startswith('Pictures/') else b)
    assert score(task, files) == 0.979


def png(alpha=255, level=6):
    buf = io.BytesIO()
    Image.new('RGBA', (23, 32), (20, 30, 40, alpha)).save(buf, 'PNG', compress_level=level)
    return buf.getvalue()


def test_recompressed_and_transparent_figures():
    doc = build_odt('Title', [], image_png=png())
    assert parse_odt(doc, expected_png=png(level=0))['images']
    assert not parse_odt(doc, expected_png=png(alpha=0))['images']
    assert not parse_odt(doc, expected_png=None)['images']


@pytest.mark.parametrize('link', [b'Pictures/missing.png', b'https://example.org/figure.png',
                                  b'Pictures/../Pictures/figure.png', b'Pictures/other.png'])
def test_orphan_does_not_supply_figure_credit(link):
    raw = build_odt('Title', [('Methods', ['Preserve this text'])], image_png=png())
    doc = rewrite(raw, lambda n, b: b.replace(b'Pictures/figure.png', link) if n == 'content.xml' else b)
    out = io.BytesIO(doc)
    with zipfile.ZipFile(out, 'a') as zf:
        zf.writestr('Pictures/other.png', png(alpha=1))
    parsed = parse_odt(out.getvalue(), expected_png=png())
    assert 'Preserve this text' in parsed['text']
    assert not parsed['images']


@pytest.mark.parametrize('slug,variant', [
    ('video-imagej-cell-count', 'count'),
    ('video-imagej-intensity-area', 'intensity'),
    ('video-imagej-roi-intensity', 'roi_intensity'),
    ('video-fiji-batch-threshold', 'batch'),
    ('video-imagej-scale-density', 'scale'),
    ('video-imagej-channel-ratio', 'ratio'),
    ('video-imagej-colony-confluence', 'confluence'),
])
def test_imagej_reference_tables(slug, variant):
    spec = SPECS[variant]
    path = ROOT / 'tasks' / 'video-bio' / slug / 'reference' / 'expected.json'
    rows = json.loads(path.read_text(encoding='utf-8'))['rows']
    cols = spec['cols']
    ref = {str(r[cols[0]]): r for r in rows}
    table = [cols] + [[str(row[c]) for c in cols] for row in reversed(rows)]
    doc = build_odt('Report', [], table=table)
    parsed = parse_odt(doc)['tables'][0]
    assert _summary_agreement(parsed, spec, ref, rows, rows) == 1.0


def test_imagej_table_reconciles_values_by_field():
    spec = SPECS['count']
    table = [spec['cols'], ['A', '10', '44.5', '0.51'], ['B', '11', '45', '0.54']]
    rows = [dict(zip(table[0], values)) for values in table[1:]]
    ref = {r['Field']: {k: float(r[k]) for k in spec['num']} for r in rows}
    sheet = [dict(rows[1], Mean_Circ=.541), rows[0]]
    assert _summary_agreement(table, spec, ref, rows, sheet) == 1
    assert _summary_agreement(table, spec, ref, [], []) == 1
    assert _summary_agreement([table[0], table[1], table[1]], spec, ref, rows, sheet) == 0
    assert _summary_agreement([['Field'], ['A'], ['B']], spec, ref, rows, sheet) == 0
    assert _summary_agreement(table, spec, ref, rows, [dict(sheet[0], N_Objects=10), sheet[1]]) == .5
    table[1][1], table[2][1] = table[2][1], table[1][1]
    assert _summary_agreement(table, spec, ref, rows, sheet) == 0
