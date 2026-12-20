import asyncio, importlib.util, tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('task_mod', HERE / 'main.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)


class MockSession:
    def __init__(self, files=None):
        self.files = dict(files or {})
    async def run_command(self, cmd, check=False):
        class R:
            stdout = ''; stderr = ''; return_code = 0
        return R()
    async def write_file(self, path, content):
        self.files[path] = content.encode()
    async def write_bytes(self, path, data):
        self.files[path] = bytes(data)
    async def read_file(self, path):
        return self.files[path].decode()
    async def read_bytes(self, path):
        return self.files[path]
    async def file_exists(self, path):
        return path in self.files


def _golden_files():
    files = {}
    with tarfile.open(HERE / 'reference' / 'golden_artifacts.tar.gz') as tf:
        for m in tf.getmembers():
            if m.isfile():
                files['/home/cua/out/' + m.name.lstrip('./')] = tf.extractfile(m).read()
    return files


def test_config():
    t = mod.load(); assert len(t) == 1 and t[0].task_id == 'qupath-ihc-full-workflow'


def test_golden_full_pass():
    s = MockSession(_golden_files())
    assert asyncio.run(mod.evaluate(mod.load()[0], s)) == [1.0]


def test_excluded_case_in_measurement_export():
    path = '/home/cua/out/exports/ihc_measurements.csv'
    export = _golden_files()[path]
    extra = b'Case05,' + export.splitlines()[1].split(b',', 1)[1]

    def score(data):
        return asyncio.run(mod.evaluate(mod.load()[0], MockSession({path: data})))[0]

    assert score(export.rstrip() + b'\n' + extra) < score(export)


def test_empty_zero():
    assert asyncio.run(mod.evaluate(mod.load()[0], MockSession())) == [0.0]


def test_missing_geojson_partial():
    files = _golden_files()
    for c in ('Case01', 'Case02', 'Case03', 'Case04'):
        files.pop(f'/home/cua/out/exports/geojson/{c}.geojson')
    sc = asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0]
    assert 0.4 <= sc < 1.0


def test_incomplete_qc_row_does_not_abort_other_checks():
    from runners.video_common import build_ods
    files = _golden_files()
    files['/home/cua/out/ihc_summary.ods'] = build_ods({'QC': [['CaseID'], ['P05']]})
    assert 0.0 < asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0] < 1.0


def test_missing_ods_partial():
    files = _golden_files()
    files.pop('/home/cua/out/ihc_summary.ods')
    sc = asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0]
    assert 0.4 <= sc < 0.9


def test_corrupt_all_files_low():
    files = {k: b'garbage' for k in _golden_files()}
    sc = asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0]
    assert sc < 0.1


def test_fabricated_project_summary_rejected():
    files = _golden_files()
    files['/home/cua/out/ihc_project/data/1/summary.json'] = b'{"imageType":"BRIGHTFIELD_H_DAB","hierarchy":{"annotationClassificationCounts":{"Tissue":1},"detectionClassificationCounts":{"Positive":0,"Negative":0}}}'
    sc = asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0]
    assert sc < 1.0
