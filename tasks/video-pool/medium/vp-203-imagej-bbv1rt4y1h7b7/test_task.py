import asyncio, importlib.util
from pathlib import Path
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('task_mod', HERE / 'main.py')
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
class MockSession:
    def __init__(self, files=None): self.files = dict(files or {})
    async def run_command(self, cmd, check=False):
        class R: stdout=''; stderr=''; return_code=0
        return R()
    async def write_file(self, path, content): self.files[path] = content.encode()
    async def write_bytes(self, path, data): self.files[path] = bytes(data)
    async def read_file(self, path): return self.files[path].decode()
    async def read_bytes(self, path): return self.files[path]
    async def file_exists(self, path): return path in self.files
def test_config():
    t = mod.load(); assert len(t) == 1 and t[0].task_id == HERE.name
def test_empty_zero():
    assert asyncio.run(mod.evaluate(mod.load()[0], MockSession())) == [0.0]
def test_corrupt_low():
    exp = mod._expected(HERE)
    files = {o['path'].replace('/home/cua/out/', '/home/cua/out/'): b'garbage' for o in exp['outputs']}
    assert asyncio.run(mod.evaluate(mod.load()[0], MockSession(files)))[0] < 0.25
