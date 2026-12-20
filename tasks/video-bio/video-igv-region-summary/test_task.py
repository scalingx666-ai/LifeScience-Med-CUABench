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


def region(**files):
    session = MockSession({'/home/cua/out/' + k: v.encode() for k, v in files.items()})
    return asyncio.run(mod.evaluate(mod.load()[0], session))[0]


def session(end):
    return (f'<Session genome="chr22.mini.fa" locus="22:36647140-{end}">'
            '<Resources><Resource path="genotypes.vcf"/></Resources></Session>')


def test_region_session_contract():
    valid = session(36653271)
    short = session(36647150)
    assert region(**{'region_session.xml': valid}) == 0.117
    assert region(**{'igv_session.xml': valid}) == 0.117
    assert region(**{'region_session.xml': session(36653272)}) == 0.117
    assert region(**{'region_session.xml': short, 'igv_session.xml': valid}) == 0.064
    assert region(**{'region_session.xml': '', 'igv_session.xml': valid}) == 0
    assert region(**{'region_session.xml': session(36653270)}) == 0.064


def test_region_bad_numeric_row_keeps_session_credit():
    header = 'Region,Start,End,N_Variants,N_SNP,N_INDEL,Mean_AF\n'
    assert region(**{'region_session.xml': session(36653272),
                     'region_summary.csv': header + 'Region1,NA\n'}) == 0.202
