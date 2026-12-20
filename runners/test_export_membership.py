"""Offline checks on individual exports. Scores are not whole-task passes."""
import asyncio
import json
from pathlib import Path

import pytest

from runners import video_imagej_family as imagej
from runners import video_pymol_family as pymol
from runners import video_qupath_family as qupath
from runners.video_common import build_ods

ROOT = Path(__file__).resolve().parents[1] / 'tasks' / 'video-bio'


class Files:
    def __init__(self, files):
        self.files = {'/home/cua/out/' + k: v for k, v in files.items()}

    async def file_exists(self, path):
        return path in self.files

    async def read_file(self, path):
        return self.files[path]

    async def read_bytes(self, path):
        return self.files[path]


@pytest.mark.parametrize('pdb', ['1eve', '1p5e'])
def test_pocket_unique_coverage(pdb):
    here = ROOT / ('video-pymol-pocket-' + pdb)
    expected = json.loads((here / 'reference/expected.json').read_text())['residues']
    rows = [[r['Chain'], r['ResName'], r['ResNum'], str(r['MinDistance_A'])] for r in expected]
    full = pymol._pocket_credit(rows, expected)
    assert full == pytest.approx(0.34)
    for extra in (rows[0], ['A', 'GLY', '999', '1.000'], ['short']):
        assert pymol._pocket_credit(rows + [extra], expected) < full
    for bad in ('NA', 'nan', 'inf', ''):
        edited = [rows[0][:3] + [bad]] + rows[1:]
        assert 0 < pymol._pocket_credit(edited, expected) < full
    assert pymol._pocket_credit(rows[:1], expected) == pytest.approx(full / len(rows))


def qc(files):
    cfg = {'images': ['Case01', 'Case05']}
    return asyncio.run(qupath.evaluate_task(None, Files(files), ROOT / 'video-qupath-qc-exclusion', cfg))[0]


def test_excluded_measurements_lose_only_export_credit():
    text = ('Image,Classification,Nucleus: DAB OD mean\n' +
            'Case01.tif,Positive,0.43911\n' * 107 + 'Case01,Negative,0.0451\n' * 84)
    assert qc({'exports/measurements.csv': text}) == 0.179
    assert qc({'exports/measurements.csv': text + 'Case05.tif,Positive,0.42\n'}) == 0.134


def test_malformed_measurement_cell_does_not_zero_other_credit():
    text = ('Image,Classification,Nucleus: DAB OD mean\n' +
            'Case01.tif,Positive,0.43911\n' * 107 + 'Case01,Negative,0.0451\n' * 84)
    good = qc({'exports/measurements.csv': text})
    bad = qc({'exports/measurements.csv': text.replace('0.43911', 'NA', 1)})
    assert bad > 0.15
    assert bad <= good


def test_qc_sheet_is_separate_from_cases():
    header = ('CaseID Image Tissue Total_Cells Positive_Cells Negative_Cells Positive_Pct '
              'Mean_DAB_All Mean_DAB_Positive Mean_DAB_Negative').split()
    case = ['P01', 'Case01', 'Tumor', 191, 107, 84, 56.02, 0.266, 0.439, 0.045]
    qc_header = ['CaseID', 'Image', 'QC_Status', 'QC_Reason']
    failed = ['P05', 'Case05', 'fail', 'empty_field']

    def score(cases, records):
        data = build_ods({'Cases': [header] + cases, 'QC': [qc_header] + records})
        return qc({'summary.ods': data})

    correct = score([case], [failed])
    assert correct > score([case], [failed, failed])
    assert correct > score([case], [failed[:3] + ['wrong']])
    assert correct > score([case, ['P05', 'Case05']], [failed])


def test_duplicate_field_loses_credit_regardless_of_order():
    here = ROOT / 'video-imagej-cell-count'
    rows = json.loads((here / 'reference/expected.json').read_text())['rows']
    header = 'Field,N_Objects,Mean_Area,Mean_Circ\n'
    data = ''.join('{Field},{N_Objects},{Mean_Area},{Mean_Circ}\n'.format(**r) for r in rows)

    def score(body):
        files = Files({'summary.csv': header + body})
        return asyncio.run(imagej.evaluate_task(None, files, here, {'variant': 'count'}))[0]

    duplicate = 'Field01,99,99,0.5\n'
    assert score(data) == 0.15
    assert score(duplicate + data) == score(data + duplicate) < score(data)


def test_duplicate_field_in_summary_ods_loses_credit():
    here = ROOT / 'video-imagej-cell-count'
    rows = json.loads((here / 'reference/expected.json').read_text())['rows']
    cols = ['Field', 'N_Objects', 'Mean_Area', 'Mean_Circ']
    data = [cols] + [[r[c] for c in cols] for r in rows]

    def score(table):
        files = Files({'summary.ods': build_ods({'Summary': table})})
        return asyncio.run(imagej.evaluate_task(None, files, here, {'variant': 'count'}))[0]

    full = score(data)
    assert full > 0
    assert score([cols, data[1]] + data[1:]) == score(data + [data[1]]) < full


def test_conflicting_atom_counts():
    here = ROOT / 'video-pymol-clean-1eve'
    cfg = {'variant': 'clean', 'pdb': '1eve.pdb'}

    def score(body):
        files = Files({'summary.csv': 'Metric,Value\n' + body})
        return asyncio.run(pymol.evaluate_task(None, files, here, cfg))[0]

    data = 'Atoms,4254\nResidues,534\n'
    assert score(data) == 0.118
    assert score('Atoms,0\n' + data) == score(data + 'Atoms,0\n') < score(data)
