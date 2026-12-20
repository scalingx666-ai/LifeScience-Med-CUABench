"""Compare two JSON exports from audit_exports.py. Never edit published scores."""
import argparse
import csv
import json
import statistics
from pathlib import Path

if __package__:
    from .audit_exports import summary
else:
    from audit_exports import summary


def paired(before, after):
    def index(rows):
        result = {(r['task'], r['component'], r['case']): r for r in rows}
        if len(result) != len(rows):
            raise ValueError('Duplicate probe keys')
        return result

    a, b = index(before), index(after)
    if a.keys() != b.keys() or any(a[k]['minimum'] != b[k]['minimum'] for k in a):
        raise ValueError('Different probe sets or control minima')
    return [(a[k], b[k]) for k in sorted(a)]


def rate(n, d):
    return f'{n}/{d} ({100*n/d:.1f}%)' if d else 'n/a'


def revision(report):
    parents = report.get('parents', [])
    if len(parents) > 1 and 'modified' not in report['commit']:
        return 'merge of ' + ' and '.join(parents)
    return report['commit']


def audit_table(before, after, pairs=None):
    """Per-task table. The missed-invalid column uses the matched subset when pairs are given."""
    comparable = {'missed', 'detected'}
    lines = ['| Task | Missed invalid (matched) | Rejected controls | Errors | Unscorable |',
             '|---|---|---|---|---|']
    for name in sorted(before['tasks']) + ['All']:
        def metrics(report):
            s = report['overall'] if name == 'All' else report['tasks'][name]
            return (rate(s['invalid_missed'], s['invalid_scored']),
                    rate(s['controls_rejected'], s['controls_scored']),
                    rate(s['errors'], s['total']), str(s['unscorable']))

        cells = [a if a == b else f'{a} → {b}' for a, b in zip(metrics(before), metrics(after))]
        if pairs is not None:
            def missed(index):
                rows = [p for p in pairs
                        if (name == 'All' or p[0]['task'] == name)
                        and p[0]['outcome'] in comparable and p[1]['outcome'] in comparable]
                return rate(sum(p[index]['outcome'] == 'missed' for p in rows), len(rows))
            old, new = missed(0), missed(1)
            cells[0] = old if old == new else f'{old} → {new}'
        lines.append('| ' + ' | '.join([name] + cells) + ' |')
    return lines


def timing(rows):
    """Descriptive throughput only. The published data have no interim scores."""
    if not rows or len({r['task'] for r in rows}) != len(rows):
        raise ValueError('Expected one final result per task')
    steps = [r['steps'] for r in rows]
    seconds = [r['seconds'] for r in rows]
    rates = [60 * r['steps'] / r['seconds'] for r in rows]
    spread = f'{max(rates)/min(rates):.1f}x spread' if min(rates) else 'includes zero steps'
    timed_out = sum(r['failure_mode'] == 'TIME_LIMIT_EXCEEDED' for r in rows)
    lines = [
        '## Published run diagnostics',
        '',
        f'{timed_out}/{len(rows)} runs ended at the time limit. '
        f'Per-task budgets (seconds): {sorted({r["budget_s"] for r in rows})}. '
        f'Elapsed time: {min(seconds):.1f} to {max(seconds):.1f} seconds. '
        f'Steps: {min(steps)} to {max(steps)}, median {statistics.median(steps):.1f}. '
        f'Observed steps/min: {min(rates):.2f} to {max(rates):.2f} '
        f'({spread}).',
        '',
        '| Task | Seconds | Steps | Steps/min | Original reward |',
        '|---|---:|---:|---:|---:|',
    ]
    for r in sorted(rows, key=lambda r: r['steps']):
        lines.append(f"| {r['task']} | {r['seconds']:.1f} | {r['steps']} | "
                     f"{60*r['steps']/r['seconds']:.2f} | {r['reward']:.3f} |")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--runs', type=Path, default=Path(__file__).parent / 'results/video_bio_benchmark.json')
    args = parser.parse_args()
    before, after = (json.loads(f.read_text(encoding='utf-8')) for f in (args.before, args.after))
    pairs = paired(before['records'], after['records'])
    runs = json.loads(args.runs.read_text(encoding='utf-8'))['results']
    if {r['task'] for r in runs} != set(before['tasks']):
        raise ValueError('Audit and benchmark task sets differ')
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / 'export_pairs.csv').open('w', encoding='utf-8', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['task', 'component', 'case', 'minimum', 'old_score', 'new_score',
                         'old_outcome', 'new_outcome', 'old_exception', 'new_exception'])
        for a, b in pairs:
            writer.writerow([a['task'], a['component'], a['case'], a['minimum'], a['score'], b['score'],
                             a['outcome'], b['outcome'], a['error'], b['error']])

    comparable = {'missed', 'detected'}
    common = [(a, b) for a, b in pairs if a['outcome'] in comparable and b['outcome'] in comparable]
    old, new = (summary([p[i] for p in common]) for i in range(2))
    controls = [b['score'] - a['score'] for a, b in pairs
                if a['case'] == 'control' and not a['error'] and not b['error']]
    references = {(r['task'], r['component']): r['score'] for r in after['records']
                  if r['case'] == 'control'}
    drops = [references[r['task'], r['component']] - r['score']
             for r in after['records'] if r['outcome'] == 'detected']
    lines = [
        '# Paired export audit',
        '',
        f"Before: {revision(before)}. After: {revision(after)}.",
        '',
        'These are synthetic component checks, not full task pass rates. A miss means that an invalid '
        'export scored at least as high as its matched control. Any reduction counts as detection; '
        'it does not guarantee adequate penalties. A control is rejected below its rubric minimum. '
        'Exceptions are reported separately. Mutations of rejected or failed controls are unscorable. '
        'Unchanged counts are printed once. See export_pairs.csv for individual outcomes. '
        'The Missed invalid column uses the matched, scorable subset for both versions.',
        '',
        f"On the matched, scorable subset, misses changed from {rate(old['invalid_missed'], len(common))} "
        f"to {rate(new['invalid_missed'], len(common))}. The suite includes known regression cases "
        'and is not a random sample of agent submissions.',
        '',
        f"Of {len(controls)} controls scored by both versions, {sum(d < 0 for d in controls)} "
        f"lost credit and {sum(d > 0 for d in controls)} gained credit. "
        + (f"Among detected mutations after the change, the minimum score reduction was {min(drops):.3f} "
           f"and the median was {statistics.median(drops):.3f}." if drops else ''),
        '',
        *audit_table(before, after, pairs),
        '',
        *timing(runs),
        '',
        'Elapsed time includes overhead. A step is not a unit of model compute. All runs used the '
        'same budget and only final scores are available. Differences in task, software, latency and '
        'concurrency prevent attributing scores to the budget or estimating a shorter-budget score. '
        'For a prospective comparison, preserve the original three-hour cap and capture read-only '
        'artifact snapshots at 30, 60, 120 and 180 minutes. Score each snapshot separately and log '
        'the number of actions, model wait and GUI wait. Record missing snapshots separately from '
        'zero rewards. Compare paired changes within task over repeated runs at fixed concurrency.',
    ]
    (args.out / 'export_audit.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
