"""Video-pool task: vp-482-structural-bbv1zc4y1v7yr (hand-authored from bilibili video bili_BV1ZC4y1V7yr)."""
from __future__ import annotations
import sys
from pathlib import Path
import cua_bench as cb
BENCH_ROOT = Path(__file__).resolve().parents[4]
if str(BENCH_ROOT) not in sys.path:
    sys.path.insert(0, str(BENCH_ROOT))
from runners.video_pool_family import load_task, setup_task, solve_task, evaluate_task, _expected  # noqa: E402
HERE = Path(__file__).resolve().parent

@cb.tasks_config
def load():
    return load_task(HERE)

@cb.setup_task(split='train')
async def setup(task_cfg: cb.Task, session: cb.DesktopSession):
    await setup_task(task_cfg, session, HERE)

@cb.solve_task(split='train')
async def solve(task_cfg: cb.Task, session: cb.DesktopSession):
    await solve_task(task_cfg, session, HERE)

@cb.evaluate_task(split='train')
async def evaluate(task_cfg: cb.Task, session: cb.DesktopSession) -> list[float]:
    return await evaluate_task(task_cfg, session, HERE)
