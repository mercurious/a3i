"""python3 mile_report.py SESSION [--evidence] — one JSON line per public MiLE tool trial.

Desktop pass requires ≥118 worst FPS and ≤1.1% late for every read.
An observed miss wins over missing data. Strata has no desktop verdict.
"""
import json
from pathlib import Path


def _get(row, *keys):
    for key in keys:
        if row is None:
            break
        row = row.get(key)
    return row


def _sum_tokens(rows, *path):
    total = 0
    for row in rows:
        value = _get(row, *path)
        if type(value) is not int or value < 0:
            return None
        total += value
    return total if rows else None


def _desktop_verdict(fps, requests, count):
    if fps is not None and fps < 118:
        return 'fail'
    complete = fps is not None and count > 0 and len(requests) == count
    for request in requests:
        late = _get(request, 'read', 'chrome', 'late_pct')
        if late is None:
            complete = False
        elif late > 1.1:
            return 'fail'
    return 'pass' if complete else 'unknown'


def summarize(row):
    calls = row.get('calls', ())
    invalid = incomplete = 0
    for call in calls:
        action = call.get('action')
        if action == 'invalid':
            invalid += 1
        elif action is None or action == 'incomplete':
            incomplete += 1

    if _get(row, 'meta', 'key') == 'd12':
        output = _sum_tokens(calls, 'usage', 'output')
        desktop = None
    else:
        requests = row.get('requests', ())
        output = (_sum_tokens(requests, 'observed', 'timings', 'predicted_n')
                  if len(requests) == len(calls) else None)
        desktop = _desktop_verdict(_get(row, 'aggregate', 'worst'), requests, len(calls))
    return dict(calls=len(calls), invalid=invalid, incomplete=incomplete, output=output, desktop=desktop)


def desktop_evidence(row):
    """Per-position desktop evidence for one non-d12 trial row."""
    if _get(row, 'meta', 'key') == 'd12':
        return None
    calls = row.get('calls') or ()
    requests = row.get('requests') or ()
    fps = _get(row, 'aggregate', 'worst')
    late = []
    missing = []
    extra = []
    for position in range(1, max(len(calls), len(requests)) + 1):
        if position > len(calls):
            extra.append(position)
        request = requests[position - 1] if position <= len(requests) else None
        pct = _get(request, 'read', 'chrome', 'late_pct')
        if pct is None:
            missing.append(position)
        elif pct > 1.1:
            late.append(position)
    return dict(fps=fps, late=late, missing=missing, extra=extra)


def main():
    import argparse
    import witness

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session', type=witness.identifier)
    parser.add_argument('--evidence', action='store_true', help='include worst FPS and 1-based late, missing and extra read positions')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent / 'results/work' / args.session
    found = False
    for path in sorted(root.glob('*/result.json')):
        row = json.loads(path.read_text())
        if row['meta']['mode'] not in ('mile3', 'mile4', 'mile5', 'mile6'):
            continue
        found = True
        result = dict(label=row['label'], state=row['state'], **summarize(row))
        if args.evidence:
            result['evidence'] = desktop_evidence(row)
        print(json.dumps(result))
    if not found:
        parser.error('no MiLE tool trials in ' + root.name)


if __name__ == '__main__':
    main()
