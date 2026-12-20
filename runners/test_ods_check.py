import asyncio
import importlib.util
import io
import re
from pathlib import Path
import zipfile

import pytest

from runners.gui_native_lib import parse_ods
from runners.video_common import build_ods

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


@pytest.mark.parametrize('name,filename,count', [
    ('qupath-ihc-full-workflow', 'ihc_summary.ods', 45),
    ('imagej-fluor-batch-report', 'fluorescence_analysis.ods', 1226),
])
def test_whole_workbook_recalculation(name, filename, count):
    task = flagship(name)
    files = task._golden_files()
    path = '/home/cua/out/' + filename
    assert score(task, files) == 1
    sheets, _ = parse_ods(files[path])
    checks = [c['cache_check'] for rows in sheets.values() for r in rows for c in r if 'cache_check' in c]
    assert checks == ['matched'] * count

    def constants(part, data):
        if part == 'content.xml':
            return re.sub(rb'table:formula="[^"]+"', b'table:formula="of:=0"', data)
        return data

    files[path] = rewrite(files[path], constants)
    assert 0 < score(task, files) < 1


@pytest.mark.parametrize('expr,value,status', [
    ('=[.A1]+[.B1]', 5, 'matched'),
    ('=[.A1]+[.B1]', 8, 'invalid'),
    ('=ROUND([.C1];3)', 2, 'invalid'),
    ('=0', 0, 'invalid'),
    ('=[.A1]/0', 2, 'invalid'),
    ('=ROUND([.A1]/[.B1];3)', 0.667, 'matched'),
    ('=MEDIAN([.A1:.B1])', 2.5, 'unsupported'),
])
def test_cache_status(expr, value, status):
    data = build_ods({'A': [[2, 3, {'v': value, 'f': expr}]]})
    cell = parse_ods(data)[0]['A'][0][2]
    assert cell['cache_check'] == status
    if status == 'invalid':
        assert cell['v'] is None and cell['f'] is None


@pytest.mark.parametrize('expr', ['=MIN([.A1:.A2])', '=MAX([.A1:.A2])'])
def test_empty_range_aggregate_matches_zero_cache(expr):
    data = build_ods({'A': [[None, None, {'v': 0, 'f': expr}]]})
    cell = parse_ods(data)[0]['A'][0][2]
    assert cell['cache_check'] == 'matched'
    assert cell['v'] == 0


def test_empty_range_average_stays_unsupported():
    data = build_ods({'A': [[None, None, {'v': 0, 'f': '=AVERAGE([.A1:.A2])'}]]})
    cell = parse_ods(data)[0]['A'][0][2]
    assert cell['cache_check'] == 'unsupported'
    assert cell['v'] == 0 and cell['f']
