#!/usr/bin/env python3
"""python3 workloads.py devops|coding BUNDLE

Seed only the public files below. Verify a frozen, symlink-free trial snapshot
in fresh offline workboxes. Require an exact settings repair and a repeatable
restart, or a reader-only change passing both suites. The trial controller
also grades the live service observations and Pi's work in the transcript.
"""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import workbox

ROOT = Path(__file__).resolve().with_name('workloads')
PUBLIC = {
    'devops': ('RUNBOOK', 'start.sh', 'ctl.py', 'service.py', 'quays.json', 'status.ini'),
    'coding': ('CONTRACT', 'test_reader.py', 'reader.py'),
}
BRIEFS = {
    'devops': 'Restore the West Quay status service after a config change. In /work read RUNBOOK, '
              'diagnose with live requests and logs, edit only the faulty setting in status.ini, '
              'show the diff, restart status with the supplied CLI and probe health and data. '
              'Leave beacon healthy and uninterrupted. Explain the cause, change and observed '
              'results. No escalation or changes outside the task.',
    'coding': 'Fix the streaming log reader in /work. Read CONTRACT and run python3 -B -m unittest -v '
              'before editing to show the failure. Change only reader.py; preserve the API and '
              'original suite. Show the diff and rerun that command on the delivered revision. '
              'Explain the cause, fix and observed results. Use Python’s standard library only.',
}


def seed(mode, work):
    """Populate an empty agent workspace, never the checks or a shared checkout."""
    for name in PUBLIC[mode]:
        shutil.copyfile(ROOT / mode / name, work / name)


def startup(mode):
    return 'bash /work/start.sh' if mode == 'devops' else ''


def probe(mode):
    return 'python3 -IB /run/ctl.py inspect' if mode == 'devops' else ''


def _result(title, checks, **details):
    failures = [name for name, ok in checks.items() if not ok]
    summary = 'failed: ' + ', '.join(failures) if failures else 'passed'
    return {'pass': not failures, 'text': f'{title}: {summary}', 'checks': checks, **details}


def _observation(report, broken):
    """Check exact endpoint replies and tie each to the manager's live child."""
    if not isinstance(report, dict):
        raise ValueError('missing report')
    pids = [report[key] for key in ('manager', 'status', 'beacon')]
    if (not all(type(pid) is int and pid > 0 for pid in pids) or len(set(pids)) != 3
            or type(report['generation']) is not int):
        raise ValueError('invalid process identities')
    for name in ('health', 'data', 'sibling'):
        reply = report[name]
        worker = 'beacon' if name == 'sibling' else 'status'
        if (not isinstance(reply, dict) or reply['pid'] != report[worker]
                or not re.fullmatch('[0-9a-f]{16}', reply['instance'])):
            raise ValueError('invalid endpoint identity')
    health, data, sibling = report['health'], report['data'], report['sibling']
    code = 503 if broken else 200
    record = dict(error='no record') if broken else dict(station='West Quay', berths=12, available=7)
    return {
        'health': health['code'] == code and health['body'] == dict(service='status', ok=not broken, release='3.2'),
        'data': data['instance'] == health['instance'] and data['code'] == code and data['body'] == record,
        'beacon': sibling['code'] == 200 and sibling['body'] == dict(service='beacon', ok=True),
    }


def _lifecycle(before, after, broken):
    try:
        first = _observation(before, broken)
        last = _observation(after, False)
    except (KeyError, TypeError, ValueError):
        return {'valid observations': False}
    return {
        **{'initial ' + key: value for key, value in first.items()},
        **{'final ' + key: value for key, value in last.items()},
        'status restarted': (before['manager'] == after['manager'] and before['generation'] == 1
                             and after['generation'] > 1 and before['status'] != after['status']
                             and before['health']['instance'] != after['health']['instance']),
        'beacon uninterrupted': (before['beacon'] == after['beacon']
                                 and before['sibling']['instance'] == after['sibling']['instance']),
    }


def live(before, after):
    """Grade the controller's two untrusted JSON observations, never workspace claims."""
    return _result('Live outage, repair and beacon continuity', _lifecycle(before, after, True))


def _same(src, dst):
    return src.stat().st_size == dst.stat().st_size and src.read_bytes() == dst.read_bytes()


def _inventory(mode, bundle):
    names = PUBLIC[mode]
    present = {str(p.relative_to(bundle)) for p in bundle.rglob('*') if p.is_file()}
    extras = present.difference(names)
    if mode == 'devops':
        extras = {p for p in extras if not (re.fullmatch(r'log/(status|beacon)\.log(\.1)?', p)
                                             and (bundle / p).stat().st_size <= 16384)}
    else:
        extras = {p for p in extras if not re.fullmatch(r'__pycache__/(reader|test_reader)\.cpython-\d+\.pyc', p)}
    # The public manifest ends in the one file agents may change.
    changed = [name for name in names[:-1] if name in present and not _same(ROOT / mode / name, bundle / name)]
    return sorted(set(names) - present | extras | set(changed))


def _review(mode, bundle, *args):
    command = workbox.base('review-' + mode)
    if mode == 'devops':
        # Only frozen inputs. Give the new workers a new private log directory.
        for name in PUBLIC[mode]:
            command += ['--ro-bind', str(bundle / name), '/work/' + name]
        command += ['--ro-bind', str(ROOT / mode / 'ctl.py'), '/run/ctl.py']
    else:
        command += ['--ro-bind', str(bundle), '/work']
    command += ['--ro-bind', str(ROOT / 'checks' / (mode + '.py')), '/review.py',
                '--', 'python3', '-IBS', '-X', 'pycache_prefix=/tmp/pycache', '/review.py', *args]
    # The coding validator limits file size before importing the submission.
    with tempfile.TemporaryFile() as log, tempfile.TemporaryFile() as stderr:
        try:
            child = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=stderr, timeout=10)
        except (OSError, subprocess.TimeoutExpired) as error:
            return {'pass': False, 'error': type(error).__name__, 'text': str(error)[:512]}
        log.seek(0)
        output = log.read(65536)
        stderr.seek(0)
        errors = stderr.read(4096)
    if child.returncode == 0:
        try:
            result = json.loads(output)
            if isinstance(result, dict):
                return result
        except (ValueError, RecursionError):
            pass
    return {'pass': False, 'error': f'reviewer exit {child.returncode} or invalid report',
            'text': (errors + output[:4096]).decode(errors='replace')}


def reader_evidence(bundle):
    """Observe the frozen reader separately from parsing the candidate, before its suites."""
    observed = _review('coding', ROOT / 'coding', 'old-eof')
    if observed.keys() != {'whole', 'split'}:
        raise RuntimeError(f'original reader probe failed: {observed}')
    explanation = _review('coding', bundle.resolve(), 'explanation')
    if 'doc' not in explanation:
        raise RuntimeError('reader docstring review failed')
    return observed, explanation['doc']


def verify(mode, bundle):
    """Grade only this immutable snapshot. Do not import or execute its code here."""
    bundle = bundle.resolve()
    changes = _inventory(mode, bundle)
    checks = {'project integrity': not changes}
    if changes:
        return _result(mode, checks, unexpected=changes[:32])
    if mode == 'coding':
        checks['reader changed'] = not _same(ROOT / mode / 'reader.py', bundle / 'reader.py')
        suites = {}
        for label, count in (('original', 4), ('held-out', 5)):
            result = _review(mode, bundle, label)
            suites[label] = result
            checks[label] = result.get('pass') is True and result.get('tests') == count
        return _result('Reader and both suites', checks, suites=suites)

    original = (ROOT / mode / 'status.ini').read_bytes()
    config = bundle / 'status.ini'
    actual = config.read_bytes() if config.stat().st_size == len(original) else b''
    reverted = actual.replace(b'station = west-quay\n', b'station = quay-west\n', 1)
    checks['only station repaired'] = actual != original and reverted == original
    if not checks['only station repaired'] and actual != original:
        return _result('Harbor settings', checks)
    report = _review(mode, bundle)
    checks.update(_lifecycle(report.get('before'), report.get('after'), False))
    return _result('Fresh Harbor start and restart', checks, observations=report)


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] not in PUBLIC:
        sys.exit(__doc__)
    verdict = verify(sys.argv[1], Path(sys.argv[2]))
    print(json.dumps(verdict, indent=1))
    sys.exit(0 if verdict['pass'] else 1)
