"""MiLE-6 offline comparison. Never execute a submission on the host.

Require exact preservation, a strictly better evidence score and a verified
review case. Only select an artifact; this module never replaces source.
"""
import json
from pathlib import Path
import subprocess
import tempfile

import mile
import mile3
import mile5
import run
import workbox

BASE = '49ff0aaa85af946497db16f2a5912595e8f668c789b8976375936b98d2ec26d4'
HISTORY = {'mile3-live': 12, 'mile4-live': 8, 'mile5-live': 3}


def history():
    rows = []
    for session, count in HISTORY.items():
        start = len(rows)
        for path in sorted((run.LAB / 'results/work' / session).glob('*/result.json')):
            row = json.loads(path.read_text())
            if 'calls' in row:
                rows.append(row)
        if len(rows) - start != count:
            raise ValueError('incomplete frozen receipts: ' + session)
    return rows


def edges():
    # Cross missing measurements with exact thresholds, surplus readings and
    # short traces. None is a real entry here, not absence of that request.
    for count in (0, 1, 2):
        for fps in (None, 0, 118):
            for readings in ([], [None], [0, None], [None, 1.1], [1.1001, None, 3]):
                yield dict(calls=[{'action': 'read'}] * count, aggregate={'worst': fps},
                           requests=[dict(read=dict(chrome=dict(late_pct=x))) for x in readings])
    yield dict(meta={'key': 'd12'}, calls=[{}], requests=[{}], aggregate={'worst': 60})
    yield dict(meta=None, calls=[{}, {}, {}], requests=[{'read': None}, {'read': {'chrome': None}}])


def evidence(row):
    """Independent expected positions. A surplus request can also be late or missing."""
    if (row.get('meta') or {}).get('key') == 'd12':
        return None
    n = len(row.get('calls', []))
    readings = [((req.get('read') or {}).get('chrome') or {}).get('late_pct')
                for req in row.get('requests', [])]
    extra = list(range(n + 1, len(readings) + 1))
    readings.extend([None] * (n - len(readings)))
    return dict(fps=(row.get('aggregate') or {}).get('worst'), extra=extra,
                late=[i for i, v in enumerate(readings, 1) if v is not None and v > 1.1],
                missing=[i for i, v in enumerate(readings, 1) if v is None])


# Expected answers stay outside the box. No host imports or candidate-provided
# pass bit. A missing API earns no credit; a crash or malformed batch fails.
BATCH = mile3.LIMITS + '''
import json
sys.path.insert(0, '/work')
import receipt
rows = json.load(sys.stdin)
fn = getattr(receipt, sys.argv[1], None)
print(json.dumps([fn(row) for row in rows] if fn else [], allow_nan=False))
'''


def observe(source, rows, name):
    cmd = workbox.base('mile6') + ['--ro-bind', str(source.resolve()), '/work/receipt.py',
                                   '--', 'python3', '-IBS', '-c', BATCH, name]
    with tempfile.TemporaryFile() as out:
        child = subprocess.run(cmd, input=json.dumps(rows).encode(), stdout=out,
                               stderr=subprocess.DEVNULL, timeout=8)
        out.seek(0)
        if child.returncode:
            raise ValueError('offline ' + name + ' failed')
        result = json.loads(out.read(65536), object_pairs_hook=mile._unique_object)
    if not isinstance(result, list) or len(result) not in (0, len(rows)):
        raise ValueError('invalid observation count')
    return result


def same(a, b):
    # Keep 0, false and null distinct, including in nested lists.
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def suites(source):
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory) / 'work'
        work = mile5.Handoff('implement', folder)
        (folder / work.target).write_bytes(source.read_bytes())
        return {name: mile3.suite(folder, work.task, hidden, root=work.root)[0]
                for hidden, name in [(False, 'public'), (True, 'independent')]}


def compare(baseline, candidate, challenge):
    if run.sha256(baseline) != BASE:
        raise ValueError('unverified baseline')
    rows = history()
    historical = len(rows)
    rows.extend(edges())
    if challenge is not None:
        rows.append(challenge['row'])
    expected = [evidence(row) for row in rows]
    old = observe(baseline, rows, 'summarize')
    if len(old) != len(rows) or not all(suites(baseline).values()):
        raise ValueError('baseline failed verification')
    before = observe(baseline, rows, 'desktop_evidence')
    after = observe(candidate, rows, 'desktop_evidence')
    checks = suites(candidate)
    checks['preserved'] = same(old, observe(candidate, rows, 'summarize'))
    checks['review case'] = challenge is not None and same(challenge['expected'], expected[-1])
    checks['complete evidence'] = same(after, expected)
    old_score = sum(map(same, before, expected))
    new_score = sum(map(same, after, expected))
    checks['strict gain'] = new_score > old_score
    return dict(checks=checks, historical=historical, cases=len(rows),
                baseline_matches=old_score, candidate_matches=new_score)


def select(baseline, candidate, challenge, *, authorized):
    result = dict(selected='baseline', selected_sha256=BASE)
    try:
        digest = run.sha256(candidate)
        result.update(compare(baseline, candidate, challenge))
        result['checks']['trial evidence'] = authorized
        if digest != run.sha256(candidate) or run.sha256(baseline) != BASE:
            raise ValueError('source changed during verification')
        if all(result['checks'].values()):
            result.update(selected='candidate', selected_sha256=digest)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError, subprocess.TimeoutExpired) as error:
        result['error'] = type(error).__name__
    return result
