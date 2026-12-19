"""Checks on scientific exports independent of file presence and display formatting."""
import math
import statistics

from runners.video_common import close


def imagej_match(key, value, expected, variant):
    try:
        x = float(value)
    except (ValueError, TypeError, OverflowError):
        return False
    if not math.isfinite(x) or x < 0:
        return False
    if key in ('Mean_Circ', 'Area_Fraction') and x > 1:
        return False
    if key in ('Mean_Circ', 'Area_Fraction', 'Mean_Ratio', 'SD_Ratio'):
        rel = 0.10 if variant == 'intensity' and key == 'Area_Fraction' else 0.06
        return close(x, expected, rel=rel, abs_tol=0.02)
    return close(x, expected, rel=0.06, abs_tol=2.0)


def paired_channels(channels, expected):
    """Validate each channel and, when both are present, their ordered ratios."""
    n = expected['N_Cells']
    valid = []
    for index, rows in enumerate(channels):
        ok = bool(rows) and abs(len(rows) - n) <= max(2, int(.08 * n))
        # Individual C2 values may be zero, but an entirely dark channel
        # cannot yield the positive reference mean of this field.
        if index == 1 and expected['Mean_Ratio'] > 0:
            ok = ok and any(r['Mean'] > 0 for r in rows)
        valid.append(ok and all(math.isfinite(r['Area']) and r['Area'] > 0
                                and 0 <= r['Mean'] <= 255 and (index or r['Mean'] > 0)
                                for r in rows))
    if all(valid):
        first, second = channels
        pairs = list(zip(first, second))
        same = len(first) == len(second) and all(
            close(a['Area'], b['Area'], rel=0.001, abs_tol=.001) for a, b in pairs)
        ratios = [b['Mean'] / a['Mean'] for a, b in pairs]
        # Keep the first measurement credit, but require a consistent pair for the second.
        valid[1] = (same and len(ratios) > 1 and all(map(math.isfinite, ratios))
                    and imagej_match('Mean_Ratio', statistics.mean(ratios), expected['Mean_Ratio'], 'ratio')
                    and imagej_match('SD_Ratio', statistics.stdev(ratios), expected['SD_Ratio'], 'ratio'))
    return valid


def _atoms(lines):
    points = {}
    for line in lines:
        if not line.startswith('ATOM  '):
            continue
        # Ignore serial numbers and export order. Preserve residue, chain and alternate location.
        key = (line[12:16].strip(), line[16:27])
        xyz = tuple(float(line[i:i+8]) for i in (30, 38, 46))
        if key in points or not all(map(math.isfinite, xyz)):
            return {}
        points[key] = xyz
    return points


def clean_structure_credit(text, source):
    """Check the chain-A subset against four reference landmarks in linear time."""
    lines = text.splitlines()
    try:
        got = _atoms(lines)
    except ValueError:
        return 0.0
    if not got:
        return 0.0
    ref = _atoms(line for line in source.splitlines() if line[21:22] == 'A')
    shared = sorted(got.keys() & ref.keys())
    if len(shared) < 4:
        return 0.0
    anchors = shared[::max(1, len(shared) // 4)][:4]
    # Rigid transformations preserve distances; allow for PDB coordinate rounding.
    if not all(abs(math.dist(got[k], got[a]) - math.dist(ref[k], ref[a])) <= .01
               for a in anchors for k in shared):
        return 0.0
    credit = 0.0 if any(line.startswith('HETATM') for line in lines) else .10
    if all(k[1][5] == 'A' for k in got):
        credit += .05
    credit += .15 * len(shared) / len(got.keys() | ref.keys())
    residues = {k[1][1:] for k in got}
    wanted = {k[1][1:] for k in ref}
    return credit + .10 * len(residues & wanted) / len(residues | wanted)


def worksheet_fraction(values, header, expected, key_cols=1, tolerances=None, allow_extra=False):
    """Match required columns by name. Credit each distinct expected key once."""
    if not values or not expected:
        return 0.0
    names = [str(c).strip() for c in values[0]]
    if any(names.count(c) != 1 for c in header):
        return 0.0
    indices = [names.index(c) for c in header]

    def norm(value):
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    def key(row):
        return tuple(map(norm, row[:key_cols]))

    got = {}
    for raw in values[1:]:
        row = [raw[i] if i < len(raw) else None for i in indices]
        got.setdefault(key(row), []).append(row)

    def equal(i, actual, want):
        if tolerances and header[i] in tolerances:
            return close(actual, want, rel=0, abs_tol=tolerances[header[i]])
        return norm(actual) == norm(want)

    count = 0
    for target in expected:
        match = got.get(key(target), [])
        if len(match) == 1 and all(equal(i, a, b) for i, (a, b) in enumerate(zip(match[0], target))):
            count += 1
    return count / (len(expected) if allow_extra else max(len(expected), len(values) - 1))
