import asyncio, importlib.util
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('task_mod', HERE / 'main.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
class MockSession:
    def __init__(self, files=None): self.files=dict(files or {})
    async def run_command(self, cmd, check=False):
        class R: stdout=''; stderr=''; return_code=0
        return R()
    async def write_file(self, path, content): self.files[path]=content.encode()
    async def write_bytes(self, path, data): self.files[path]=bytes(data)
    async def read_file(self, path): return self.files[path].decode()
    async def read_bytes(self, path): return self.files[path]
    async def file_exists(self, path): return path in self.files
def test_config():
    t=mod.load(); assert len(t)==1 and t[0].task_id==HERE.name
def test_empty_zero():
    assert asyncio.run(mod.evaluate(mod.load()[0], MockSession()))==[0.0]
def test_corrupt_low():
    files={f'/home/cua/out/{n}': b'garbage' for n in ['lead_variant.csv','region_summary.csv','summary.ods','region_stats.ods','igv_session.xml','region_session.xml','locus_lead_session.xml','report.odt','igv_panel.xcf','igv_panel.png']}
    sc=asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0]
    assert sc < 0.25


def test_malformed_or_duplicate_lead_cannot_receive_csv_credit():
    header = b'rsid,chrom,pos,ref,alt,info_af,info_dp\n'
    row = b'rs136152,22,36655261,C,T,0.9998,18321\n'

    def score(body):
        files = {'/home/cua/out/lead_variant.csv': header + body}
        return asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0]

    assert score(row) == 0.278
    assert score(row + row) == 0
    assert score(row.replace(b'36655261', b'NA')) == 0
    assert score(row.replace(b'36655261', b'36655261.5')) == 0
    assert score(b'rs136152,22\n') == 0
