"""Paired, offline component probes for the published desktop task verifiers.

Run from a clean checkout. No Oracle, desktop, API or model is launched.
"""
import argparse
import asyncio
import contextlib
import csv
import importlib.util
import io
import json
import math
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Exports:
    """Read-only equivalent of the output part of a DesktopSession."""
    def __init__(self, files):
        self.files = {f'/home/cua/out/{k}': v for k, v in files.items()}

    async def file_exists(self, path):
        return path in self.files

    async def read_bytes(self, path):
        return self.files[path]

    async def read_file(self, path):
        return self.files[path].decode('utf-8')


def table(rows):
    buf = io.StringIO()
    csv.writer(buf, lineterminator='\n').writerows(rows)
    return buf.getvalue().encode()


@dataclass
class Probe:
    # Minimum is a rubric-derived component score, not an end-to-end pass mark.
    component: str
    valid: dict
    minimum: float
    invalid: dict


def single(path, data, minimum, edits):
    bad = {'missing': {}, 'corrupt': {path: b'broken export'}}
    bad.update({name: {path: value} for name, value in edits.items()})
    return Probe(path, {path: data}, minimum, bad)


def sessions(task, e):
    def xml(a, b):
        return (f'<Session genome="chr22.mini.fa" locus="22:{a}-{b}">'
                '<Resources><Resource path="genotypes.vcf"/></Resources></Session>').encode()

    if task == 'video-igv-region-summary':
        r = e['regions'][0]
        a, b = r['start'], r['end']
        for path in ('region_session.xml', 'igv_session.xml'):
            yield single(path, xml(a, b), .117, {
                'start_only': xml(a, a + 10), 'wrong_locus': xml(a - 500, a - 10),
                'missing_last_base': xml(a, b - 2)})
        header = ['Region', 'Start', 'End', 'N_Variants', 'N_SNP', 'N_INDEL', 'Mean_AF']
        rows = [[r['name'], r['start'], r['end'], r['N_Variants'], r['N_SNP'],
                 r['N_INDEL'], r['Mean_AF']] for r in e['regions']]
        yield single('region_summary.csv', table([header] + rows), .372, {
            'duplicate': table([header] + rows + [rows[0]]),
            'truncated': table([header, ['Region1', 'NA']] + rows[1:]),
            'wrong_counts': table([header, rows[0][:3] + [999] + rows[0][4:]] + rows[1:])})
    elif task == 'video-igv-multi-locus-panel':
        for tag, minimum in [('lead', .119), ('min', .095)]:
            p = e[tag + '_pos']
            yield single(f'locus_{tag}_session.xml', xml(p-1000, p+1000), minimum,
                         {'wrong_locus': xml(p+50, p+150)})
    else:
        p = e.get('summary', e)['lead_pos']
        lead = task == 'video-igv-lead-locus'
        yield single('igv_session.xml', xml(p-1000, p+1000), .133 if lead else .25,
                     {'wrong_locus': xml(p+50, p+150)})
        if lead:
            header = ['rsid', 'chrom', 'pos', 'ref', 'alt', 'info_af', 'info_dp']
            row = [e['lead_rsid'], e['chrom'], p, e['lead_ref'], e['lead_alt'],
                   e['lead_info_af'], e['lead_info_dp']]
            yield single('lead_variant.csv', table([header, row]), .278, {
                'duplicate': table([header, row, row]),
                'invalid_position': table([header, row[:2] + ['NA'] + row[3:]]),
                'wrong_allele': table([header, row[:3] + [row[4], row[3]] + row[5:]])})


def qupath(task, e):
    flagship = 'valid_cases' in e
    path = 'exports/ihc_measurements.csv' if flagship else 'exports/measurements.csv'
    header = ['Image', 'Classification', 'Nucleus: Area', 'Nucleus: DAB OD mean',
              'Nucleus: Hematoxylin OD mean']
    rows = [header]
    for case in e['cases'].values():
        if case.get('qc_status') == 'fail':
            continue
        for label in ('positive', 'negative'):
            # Synthetic per-cell values matching the published class means and counts.
            rows += [[case['image'], label.title(), case['mean_nucleus_area'],
                      case['mean_dab_' + label], case['mean_hematoxylin']]] * case[label]
    minimum = {'video-qupath-single-case': .192, 'video-qupath-two-case': .202,
               'video-qupath-qc-exclusion': .179, 'qupath-ihc-full-workflow': .15}[task]
    yield single(path, table(rows), minimum, {
        'excluded_case': table(rows + [['Case05.tif', 'Positive', 51, .43, .31]] * 100),
        'duplicated_cells': table(rows + rows[1:]),
        'wrong_class': table([header] + [[r[0], 'Negative', *r[2:]] for r in rows[1:]]),
        'nonfinite': table([header] + [r[:3] + ['NaN', r[4]] for r in rows[1:]])})


def pymol(e):
    if 'atoms' in e:
        rows = [['Metric', 'Value'], ['Atoms', e['atoms']], ['Residues', e['residues']],
                ['Chains', 'A'], ['Removed_Waters', e['waters']]]
        yield single('summary.csv', table(rows), .118, {
            'wrong_count': table([rows[0], ['Atoms', 0]] + rows[2:]),
            'conflicting_duplicate': table([rows[0], ['Atoms', 0]] + rows[1:]),
            'conflicting_last': table(rows + [['Atoms', 0]])})
        return
    header = ['Chain', 'ResName', 'ResNum', 'MinDistance_A']
    rows = [[r['Chain'], r['ResName'], r['ResNum'], f"{r['MinDistance_A']:.3f}"]
            for r in sorted(e['residues'], key=lambda r: int(r['ResNum']))]
    valid = table([header] + rows)
    edits = {'extra': valid + table([['A', 'GLY', '999', '4.123']]),
             'duplicate_first': table([header, rows[0][:3] + ['0.000']] + rows),
             'duplicate': valid + table(rows[:1]), 'missing_row': table([header] + rows[1:])}
    for label, value in [('invalid_distance', 'NA'), ('nonfinite', 'inf'), ('wrong_distance', '0.0')]:
        edits[label] = table([header, rows[0][:3] + [value]] + rows[1:])
    yield single('pocket_residues.csv', valid, .426, edits)


def imagej(e):
    from runners.video_common import build_ods, build_odt

    if 'valid_fields' in e:
        header = ['Field', 'Condition', 'QC_Status', 'QC_Reason']
        passed = [[n, e['metadata'][n]['condition'], 'pass', '-'] for n in e['valid_fields']]
        failed = [[r['field'], r['condition'], 'fail', r['reason']] for r in e['excluded']]

        def qc(records):
            return build_ods({'QC': [header] + records + [[], ['Valid_Field_Count', 8],
                                                        ['Excluded_Field_Count', 2]]})
        yield single('fluorescence_analysis.ods', qc(passed + failed), .03, {
            'incorrect_qc': qc(passed + [r[:2] + ['pass', '-'] for r in failed]),
            'duplicate_instead_of_valid_field': qc(passed[1:] + passed[1:2] + failed)})
        return

    header = list(e['rows'][0])
    rows = [[r[c] for c in header] for r in e['rows']]
    numeric = next(i for i, v in enumerate(rows[0]) if isinstance(v, (float, int)))
    wrong = [r[:numeric] + [99999] + r[numeric+1:] for r in rows]
    correct = table([header] + rows)
    yield single('summary.csv', correct, .15, {
        'conflicting_first': table([header, wrong[0]] + rows),
        'conflicting_last': correct + table(wrong[:1]),
        'duplicate': correct + table(rows[:1]), 'missing_row': table([header] + rows[1:]),
        'wrong_value': table([header] + wrong),
        'nonfinite': table([header, rows[0][:numeric] + ['NaN'] + rows[0][numeric+1:]] + rows[1:])})

    def report(records):
        sections = [('Objective', ['Compare fields.']), ('Methods', ['ImageJ']),
                    ('Results', ['See table.']), ('Conclusions', [
                        f'{header[numeric]} for {records[0][0]} was {records[0][numeric]}.'])]
        return {'summary.csv': correct,
                'report.odt': build_odt('Results', sections, table=[header] + records)}

    yield Probe('summary.csv + report.odt', report(rows), .232,
                {'contradictory_results': report(wrong)})


def probes(task, e):
    if 'igv' in task:
        yield from sessions(task, e)
    elif 'pymol' in task:
        yield from pymol(e)
    elif 'qupath' in task:
        yield from qupath(task, e)
    elif 'gimp' in task:
        from runners.video_common import build_ods

        def sheet(multiplier):
            rows = [['Condition', 'Mean_Signal', 'Positivity', 'Signal_Norm']]
            for i, r in enumerate(e['rows'], 2):
                rows.append([r['Condition'], r['Mean_Signal'], r['Positivity'],
                             {'v': r['Signal_Norm'] * multiplier,
                              'f': f'=ROUND([.B{i}]/[.$B$2];4)*{multiplier}'}])
            return build_ods({'Summary': rows}, chart_sheet='Summary')

        yield single('summary.ods', sheet(1), .255, {'wrong_normalization': sheet(10)})
    elif 'imagej' in task or 'fiji' in task:
        yield from imagej(e)
    else:
        raise ValueError(f'No probes for {task}')


async def score(mod, task, files):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            result, = await mod.evaluate(task, Exports(files))
        if not math.isfinite(result) or not 0 <= result <= 1:
            raise ValueError(f'Invalid score: {result}')
        return result, None
    except Exception as exc:
        return None, f'{type(exc).__name__}: {exc}'


async def audit(root):
    # Import the actual task entry points, including both standalone flagship tasks.
    sys.path.insert(0, str(root))
    records = []
    for path in sorted((root / 'tasks').glob('*/*/reference/expected.json')):
        here = path.parents[1]
        spec = importlib.util.spec_from_file_location(here.name, here / 'main.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        task, = mod.load()
        expected = json.loads(path.read_text(encoding='utf-8'))
        for probe in probes(here.name, expected):
            valid, error = await score(mod, task, probe.valid)
            ok = error is None and valid >= probe.minimum
            for label, files in [('control', probe.valid), *probe.invalid.items()]:
                if label == 'control':
                    value, exc = valid, error
                    outcome = 'accepted' if ok else 'rejected'
                else:
                    value, exc = await score(mod, task, files)
                    outcome = 'unscorable'
                    if ok and not exc:
                        outcome = 'detected' if value < valid else 'missed'
                records.append(dict(task=here.name, component=probe.component, case=label,
                                    minimum=probe.minimum, score=value, error=exc,
                                    outcome='error' if exc else outcome))
    if not records:
        raise ValueError('No reference fixtures found')
    return records


def summary(records):
    from collections import Counter
    counts = Counter(row['outcome'] for row in records)
    return {'invalid_missed': counts['missed'], 'invalid_scored': counts['missed'] + counts['detected'],
            'controls_rejected': counts['rejected'], 'controls_scored': counts['accepted'] + counts['rejected'],
            'errors': counts['error'], 'unscorable': counts['unscorable'], 'total': len(records)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT, help='Trusted checkout to evaluate')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    records = asyncio.run(audit(root))
    commit = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip()
    if subprocess.check_output(['git', 'status', '--porcelain', '--', 'runners', 'tasks'], cwd=root):
        commit += ' (modified task or runner files)'
    parents = subprocess.check_output(['git', 'show', '-s', '--format=%P', 'HEAD'],
                                      cwd=root, text=True).split()
    report = dict(commit=commit, parents=parents, overall=summary(records), tasks={
        name: summary([r for r in records if r['task'] == name])
        for name in sorted({r['task'] for r in records})}, records=records)
    args.out.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    print(report['overall'])


if __name__ == '__main__':
    main()
