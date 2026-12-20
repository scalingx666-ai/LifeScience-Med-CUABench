"""Read-only checks for the numeric OpenFormula subset used by the Oracles.

Never execute formulas. Unsupported syntax keeps the existing cached-value
behavior; a demonstrable mismatch loses both formula and numeric credit.
"""
import ast
import math
import operator
import re
import statistics

_REF = re.compile(r"\[(\w*)\.([A-Z]{1,3})(\d+)(?::\.\2(\d+))?\]")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv}
_AGG = {'SUM': sum, 'MIN': min, 'MAX': max, 'AVERAGE': statistics.mean,
        'STDEV': statistics.stdev, 'COUNTA': len, 'COUNT': len}


class Unsupported(Exception):
    pass


def _number(x):
    if type(x) not in (int, float) or not math.isfinite(x):
        raise Unsupported
    return float(x)


def _call(name, args):
    if name == 'IF':
        test, yes, no = args
        return yes if test else no
    if name == 'SQRT':
        return math.sqrt(_number(args[0]))
    if name == 'ROUND':
        x, digits = args
        if not isinstance(digits, int) or not 0 <= digits <= 12:
            raise Unsupported
        return round(_number(x), digits)
    if name in _AGG:
        values = [x for a in args for x in (a if isinstance(a, list) else [a]) if x is not None]
        if name != 'COUNTA':
            values = [_number(x) for x in values if type(x) in (int, float)]
        if not values and name in ('MIN', 'MAX'):
            # Calc evaluates MIN/MAX over an empty range to 0.
            return 0.0
        return _AGG[name](values)
    if name in ('AVERAGEIF', 'SUMIF', 'COUNTIF', 'AVERAGEIFS', 'COUNTIFS'):
        if name == 'AVERAGEIFS':
            values, *args = args
        elif len(args) == 3:
            values = args.pop()
        else:
            values = args[0]
        if not isinstance(values, list) or len(args) % 2:
            raise Unsupported
        indices = range(len(values))
        for column, key in zip(args[::2], args[1::2]):
            if not isinstance(column, list) or len(column) != len(values):
                raise Unsupported
            if not isinstance(key, str) or re.search(r'[*?~<>=]', key):
                raise Unsupported
            indices = [i for i in indices if str(column[i]).casefold() == key.casefold()]
        if name.startswith('COUNT'):
            return len(indices)
        return _call('SUM' if name == 'SUMIF' else 'AVERAGE', [[values[i] for i in indices]])
    raise Unsupported


def check_caches(sheets):
    """Check cells against their precedents, not against expected task answers."""
    remaining = 300_000
    visited = set()
    active = set()

    def check(sheet, row, col):
        nonlocal remaining
        rows = sheets.get(sheet)
        if rows is None or row < 1:
            raise Unsupported
        if row > len(rows) or col >= len(rows[row - 1]):
            return None
        cell = rows[row - 1][col]
        key = sheet, row, col
        if key in active:
            raise ValueError('circular reference')
        f = cell.get('f')
        if not f or key in visited:
            return cell['v']
        if len(f) > 512 or not f.startswith(('of:=', '=')):
            raise Unsupported

        refs = []

        def replace(match):
            nonlocal remaining
            target, letters, start, end = match.groups()
            index = 0
            for letter in letters:
                index = index * 26 + ord(letter) - 64
            first, last = int(start), int(end or start)
            remaining -= last - first + 1
            if last < first or remaining < 0:
                raise Unsupported
            values = [check(target or sheet, r, index - 1) for r in range(first, last + 1)]
            refs.append(values if end else values[0])
            return f'_ref{len(refs)-1}'

        def read(node):
            if isinstance(node, ast.Constant) and type(node.value) in (float, int, str):
                return node.value
            if isinstance(node, ast.Name) and re.fullmatch(r'_ref\d+', node.id):
                return refs[int(node.id[4:])]
            if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
                return _OPS[type(node.op)](_number(read(node.left)), _number(read(node.right)))
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.GtE):
                return _number(read(node.left)) >= _number(read(node.comparators[0]))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
                return _call(node.func.id.upper(), [read(arg) for arg in node.args])
            raise Unsupported

        active.add(key)
        try:
            expression = f.split('=', 1)[1].replace('$', '').replace(';', ',')
            if '_ref' in expression or len(active) > 64:
                raise Unsupported
            expression = _REF.sub(replace, expression)
            value = read(ast.parse(expression, mode='eval').body)
            if isinstance(value, str):
                same = value == cell['v']
            else:
                same = math.isclose(_number(value), _number(cell['v']), rel_tol=1e-7, abs_tol=1e-7)
            if not refs or not same:
                raise ValueError('inconsistent cache')
            cell['cache_check'] = 'matched'
        except (Unsupported, SyntaxError, TypeError, IndexError, RecursionError, statistics.StatisticsError):
            cell['cache_check'] = 'unsupported'
        except (ValueError, ArithmeticError):
            cell.update(v=None, f=None, cache_check='invalid')
        finally:
            active.remove(key)
            visited.add(key)
        return cell['v']

    for sheet, rows in sheets.items():
        for i, row in enumerate(rows, 1):
            for j, cell in enumerate(row):
                if cell.get('f'):
                    try:
                        check(sheet, i, j)
                    except Unsupported:
                        cell['cache_check'] = 'unsupported'
