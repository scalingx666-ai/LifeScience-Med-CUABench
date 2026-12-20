"""Scientific content checks using repository references and in-memory exports."""
import asyncio
import json
from pathlib import Path

import pytest

from runners import video_igv_family as igv
from runners import video_pymol_family as pymol
from runners.native_checks import clean_structure_credit, imagej_match, paired_channels
from runners.video_common import build_ods

ROOT = Path(__file__).resolve().parents[1] / 'tasks/video-bio'


@pytest.mark.parametrize('metric,expected', [('Mean_Ratio', .997), ('SD_Ratio', .25), ('Mean_Circ', .97)])
def test_small_metrics(metric, expected):
    assert imagej_match(metric, expected + .001, expected, 'ratio')
    for value in [0, -1, float('inf'), float('nan')]:
        assert not imagej_match(metric, value, expected, 'ratio')


def test_channels_use_paired_measurements():
    a = [{'Area': 20, 'Mean': 100}, {'Area': 10, 'Mean': 50}]
    b = [{'Area': 20, 'Mean': 80}, {'Area': 10, 'Mean': 60}]
    ref = {'N_Cells': 2, 'Mean_Ratio': 1, 'SD_Ratio': .28284}
    assert paired_channels([a, b], ref) == [True, True]
    assert paired_channels([a, b[::-1]], ref) == [True, False]
    assert paired_channels([a, a], ref) == [True, False]
    one_dark = [dict(b[0], Mean=0), b[1]]
    dark_ref = dict(ref, Mean_Ratio=.6, SD_Ratio=.84853)
    assert paired_channels([a, one_dark], dark_ref) == [True, True]
    for value in [0, float('nan'), 500]:
        bad = [dict(r, Mean=value) for r in a]
        assert paired_channels([bad, bad], ref) == [False, False]


def test_protein_geometry():
    original = (pymol.SHARED / '1eve.pdb').read_text()
    lines = [r for r in original.splitlines() if r.startswith('ATOM  ') and r[21] == 'A']
    assert len(lines) == 4254

    def transform(fn):
        for r in reversed(lines):
            x, y, z = (float(r[i:i+8]) for i in (30, 38, 46))
            yield r[:30] + ''.join(f'{v:8.3f}' for v in fn(x, y, z)) + r[54:]

    moved = '\n'.join(transform(lambda x, y, z: (-y+1, x, z)))
    collapsed = '\n'.join(transform(lambda x, y, z: (0, 0, 0)))
    assert clean_structure_credit(moved, original) == pytest.approx(.40)
    for bad in (collapsed, 'END', 'ATOM  ', lines[0] + '\n' + moved):
        assert clean_structure_credit(bad, original) == 0


class Workbook:
    def __init__(self, name, content):
        self.path = '/home/cua/out/' + name
        self.content = content

    async def file_exists(self, path):
        return path == self.path

    async def read_bytes(self, path):
        return self.content


def test_regions_need_real_values():
    here = ROOT / 'video-igv-region-summary'
    regions = json.loads((here / 'reference/expected.json').read_text())['regions']
    rows = [['Region', 'Start', 'End', 'N_Variants', 'N_SNP', 'N_INDEL', 'Mean_AF']]
    for i, r in enumerate(regions, 2):
        rows.append([r['name'], r['start'], r['end'], r['N_Variants'], r['N_SNP'],
                     {'v': r['N_INDEL'], 'f': f'=[.D{i}]-[.E{i}]'}, r['Mean_AF']])

    def score():
        ods = build_ods({'Regions': rows}, chart_sheet='Regions')
        session = Workbook('region_stats.ods', ods)
        return asyncio.run(igv.evaluate_task(None, session, here, {'variant': 'region'}))[0]

    assert score() == .191
    rows[1][3] += 100
    assert 0 < score() < .191
    rows[0][0] = 'Wrong'
    assert score() == 0


@pytest.mark.parametrize('pdb', ['1eve', '1p5e'])
def test_pocket_distances_and_ids(pdb):
    here = ROOT / ('video-pymol-pocket-' + pdb)
    residues = json.loads((here / 'reference/expected.json').read_text())['residues']
    cfg = {'variant': 'pocket', 'pdb': pdb + '.pdb'}
    header = ['Chain', 'ResName', 'ResNum', 'MinDistance_A']
    rows = [[r[k] for k in header] for r in residues]

    def score():
        session = Workbook('summary.ods', build_ods({'Pocket': [header] + rows}))
        return asyncio.run(pymol.evaluate_task(None, session, here, cfg))[0]

    assert score() == .064
    rows[0][-1] = 0
    assert 0 < score() < .064
    for row in rows:
        row[2] = '999'
    assert score() == 0
