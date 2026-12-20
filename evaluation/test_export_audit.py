"""Offline regression checks, including both flagship verifiers."""
import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation.report_export_audit import paired, timing
from evaluation.report_export_audit import audit_table
from evaluation.audit_exports import summary

HERE = Path(__file__).resolve().parent


def test_replay_published_suite(tmp_path):
    out = tmp_path / 'audit.json'
    subprocess.run([sys.executable, '-X', 'utf8', str(HERE / 'audit_exports.py'),
                    '--out', str(out)], check=True)
    report = json.loads(out.read_text(encoding='utf-8'))
    published = json.loads((HERE / 'results/video_bio_benchmark.json').read_text(encoding='utf-8'))
    assert {r['task'] for r in published['results']} == set(report['tasks'])
    assert all(s['controls_scored'] and s['invalid_scored'] for s in report['tasks'].values())
    # The audit must run independently of the fixes. Use the recorded base
    # outcomes to catch regressions without requiring a particular merge order.
    with (HERE / 'results/export_audit/export_pairs.csv').open(encoding='utf-8', newline='') as f:
        baseline = [{**r, 'minimum': float(r['minimum'])} for r in csv.DictReader(f)]
    for old, current in paired(baseline, report['records']):
        assert current['outcome'] in {old['old_outcome'], old['new_outcome']}, current
        if current['case'] == 'control' and old['old_outcome'] == 'accepted':
            assert current['score'] >= current['minimum']


def test_unmatched_records_rejected():
    row = dict(task='example', component='sample.csv', case='control', minimum=.15)
    with pytest.raises(ValueError):
        paired([row], [dict(row, minimum=.1)])
    with pytest.raises(ValueError):
        paired([row], [row, row])
    with pytest.raises(ValueError):
        paired([row], [])


def test_timing_uses_elapsed_not_budget():
    row = dict(task='example', steps=60, seconds=120, budget_s=60, reward=.123,
               failure_mode='TIME_LIMIT_EXCEEDED')
    lines = timing([row])
    assert '1/1 runs' in lines[2]
    assert '| 30.00 | 0.123 |' in lines[-1]
    with pytest.raises(ValueError):
        timing([row, row])


def test_audit_table_reports_matched_subset_denominator():
    def rec(case, outcome, score=0.0):
        return dict(task='t', component='c', case=case, minimum=.1,
                    score=score, outcome=outcome, error=None)

    def report(records):
        return dict(tasks={'t': summary(records)}, overall=summary(records), records=records)

    before = report([rec('control', 'accepted', .2), rec('x', 'missed'), rec('y', 'error')])
    after = report([rec('control', 'accepted', .2), rec('x', 'detected'), rec('y', 'detected')])
    pairs = paired(before['records'], after['records'])
    row = audit_table(before, after, pairs)[2]
    # 'y' was unscorable before, so it is excluded from both matched columns.
    assert '1/1 (100.0%) → 0/1 (0.0%)' in row
