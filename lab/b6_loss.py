#!/usr/bin/env python3
"""python3 b6_loss.py LABEL [--startup]

Gemma, private router and governor. Inference must survive losing the slot,
its directory or write access. Check actual reuse, refusal and recovery,
including a successful restore with nothing in common. Disk off must neither
restore nor write. Check counts against /completion and keep texts off.
--startup only: private governor, no server or inference, cache controls
and inventory on missing, linked and inaccessible paths.
"""
import contextlib
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import urllib.error
import urllib.request

import b7_profile
import b7_router as svc
import bench
import gate1
import gate2
import progress
import run

MODEL = 'small'


def startup(label):
    run.RES = run.LAB / 'results/b7' / label
    run.RES.mkdir(parents=True)
    result = dict(governor=run.sha256(gate2.GOVERNOR), cases={})
    with tempfile.TemporaryDirectory(dir=run.RES) as tmp, socket.socket() as unused:
        unused.bind(('127.0.0.1', 0))  # no server, no model, no live upstream
        slots = Path(tmp) / 'cache/slots'
        url = svc.GOV + '/a3i/status'

        @contextlib.contextmanager
        def proxy(case, enabled, expected):
            cmd = [str(gate2.GOVERNOR), '--listen', svc.GOV.removeprefix('http://'), '--ctl', str(Path(tmp) / 'ctl'),
                   '--upstream', f'http://127.0.0.1:{unused.getsockname()[1]}', '--no-texts', '--idle-s', '0',
                   '--slot-dir', str(slots), '--slot-cache-gb', str(int(enabled))]
            with svc.service(cmd, {k: v for k, v in os.environ.items() if k != 'A3I_EVENTS'},
                             run.RES / f'{case}.log', url, True):
                status = result['cases'][case] = run.http_json(url, timeout=3)['slot_cache']
                run.save('startup', result)
                if status['directory'] != expected or status['limit_gb'] != int(enabled):
                    raise RuntimeError(f'{case}: {status}')
                print(case, expected, status['files'], status['bytes'])
                yield status

        with proxy('off', False, 'missing'):
            if slots.parent.exists():
                raise RuntimeError('disabled startup created a directory')
        with proxy('enabled', True, 'present') as status:
            if (status['files'] or status['bytes'] or slots.stat().st_mode & 0o777 != 0o700
                    or (slots / 'README.txt').stat().st_mode & 0o777 != 0o600):
                raise RuntimeError('private creation or accounting failed')
        # Sparse, session-created files. Evict the older one, not the notice.
        for n in (1, 2):
            path = slots / f'case{n}.slot'
            with path.open('xb') as f:
                f.truncate(600 << 20)
            os.utime(path, (n, n))
        (slots / 'stale.part').touch()
        with proxy('evict', True, 'present') as status:
            if status['bytes'] != 600 << 20 or {p.name for p in slots.iterdir()} != {'case2.slot', 'README.txt'}:
                raise RuntimeError('incorrect eviction or partial file cleanup')
        target = slots.rename(Path(tmp) / 'untouched')
        slots.symlink_to(target)
        with proxy('symlink', True, 'unavailable') as status:
            if status['files'] is not None:
                raise RuntimeError('unknown inventory reported a count')
            try:
                urllib.request.urlopen(urllib.request.Request(svc.GOV + '/a3i/slots', method='DELETE'), timeout=3)
                raise RuntimeError('deletion followed a symlink')
            except urllib.error.HTTPError as e:
                if e.code != 500:
                    raise
        slots.unlink()
        if not (target / 'case2.slot').is_file():
            raise RuntimeError('external file removed')
        slots.mkdir(mode=0o700)
        (slots / 'README.txt').symlink_to(target / 'case2.slot')
        with proxy('notice-link', True, 'present') as status:
            if status['files'] or (target / 'case2.slot').stat().st_size != 600 << 20 or (target / 'case2.slot').stat().st_blocks:
                raise RuntimeError('notice followed a link')
        slots.chmod(0)
        try:
            with proxy('inaccessible', True, 'unavailable') as status:
                if status['bytes'] is not None:
                    raise RuntimeError('unreadable inventory reported bytes')
        finally:
            slots.chmod(0o700)


def check_texts(value, key=None):
    """Only classification and identity strings belong in /a3i/requests."""
    if key in ('prompt', 'messages', 'content', 'text', 'answer', 'said') or (key == 'tokens' and isinstance(value, list)):
        raise RuntimeError(f'unexpected content in telemetry: {key}')
    if isinstance(value, dict):
        for k, v in value.items():
            check_texts(v, k)
    elif isinstance(value, list):
        for item in value:
            check_texts(item)
    elif isinstance(value, str) and key not in ('model', 'path', 'source', 'reason', 'disk_restore', 'tier', 'action', 'speculative'):
        raise RuntimeError(f'unexpected text in telemetry: {key}')


def exercise(data, row, proc, slots):
    notice = slots / 'README.txt'
    row.update(turns={}, controls=[], events=[], inventory=[])

    def inventory(count):
        cache = run.http_json(svc.GOV + '/a3i/status', timeout=5)['slot_cache']
        row['inventory'].append(cache)
        if (cache['dir'] != str(slots) or cache['files'] != count or slots.stat().st_mode & 0o077
                or notice.stat().st_mode & 0o777 != 0o600 or not notice.stat().st_size):
            raise RuntimeError('unexpected private cache inventory or notice')
        if count:
            path, = slots.glob('*.slot')
            if path.is_symlink() or path.stat().st_nlink != 1 or not cache['bytes'] or path.stat().st_size != cache['bytes']:
                raise RuntimeError('expected one private saved slot')
            return path
        if cache['bytes'] or set(slots.iterdir()) != {notice}:
            raise RuntimeError('expected only the notice')

    last = 0

    def observe(action=None):
        nonlocal last
        state = run.http_json(f'{svc.GOV}/a3i/requests?since={last}', timeout=5)
        last = state['last']
        check_texts(state)
        new = state['events'][len(row['events']):]
        row['events'] = state['events']
        disk = [e['action'] for e in new if e['tier'] == 'disk']
        if disk != ([action] if action else []):
            raise RuntimeError(f'expected disk action {action}, got {disk}')
        return state['requests']

    def control(path, expected, action=None, body=None):
        url = svc.GOV + '/a3i/slots' + path
        if path:
            reply = run.http_json(url, body if body is not None else {}, timeout=120)
        else:
            with urllib.request.urlopen(urllib.request.Request(url, method='DELETE'), timeout=30) as response:
                reply = json.load(response)
        row['controls'].append(dict(path=path, body=body, reply=reply))
        if observe(action) or reply != expected:
            raise RuntimeError(f'{url}: expected {expected}, got {reply}')

    def save():
        control('/save', dict(saved=1, failed=0), 'save')
        return inventory(1)

    def load():
        return svc.load(data, row, proc.pid, MODEL, 512)

    def without_events():
        # Same worker, but no event socket on this private governor. Timings
        # alone cannot attribute a match to any particular source.
        with socket.socket() as port:
            port.bind(('127.0.0.1', 0))
            addr = f'127.0.0.1:{port.getsockname()[1]}'
        url = 'http://' + addr
        cmd = [str(gate2.GOVERNOR), '--listen', addr, '--ctl', str(slots.parent / 'isolated-ctl'),
               '--upstream', gate1.URL, '--no-texts', '--idle-s', '0']
        with svc.service(cmd, {k: v for k, v in os.environ.items() if k != 'A3I_EVENTS'},
                         run.RES / 'without-events.log', url + '/a3i/status', True):
            reply = run.http_json(url + '/completion', dict(model=data['model_name'], prompt=data['inputs']['same'],
                                  cache_prompt=True, temperature=0, n_predict=1), timeout=90)
            progress.step()
            event, = run.http_json(url + '/a3i/requests', timeout=5)['requests']
            row['without_events'] = event
            check_texts(event)
            if (event['first_ms'] is not None or
                    not all(math.isclose(event['timings'][k], v) for k, v in reply['timings'].items()) or
                    any(k in event for k in ('matched', 'reread', 'queue_ms', 'source', 'restore_ms', 'ram_restore_ms'))):
                raise RuntimeError('lost observations were assigned a value')
        b7_profile.check(data)

    def complete(name, disk, source='cold', *, reuse=False, prompt='same', cache=True):
        b7_profile.watched()
        b7_profile.check(data)
        tokens = data['inputs'][prompt]
        progress.note(f'Gemma · {name} · {len(tokens)} input tokens')
        body = dict(model=data['model_name'], prompt=tokens, cache_prompt=cache, temperature=0, seed=42,
                    n_predict=1, ignore_eos=True, return_tokens=True)
        reply = run.http_json(svc.GOV + '/completion', body, timeout=180)
        progress.step()
        item = row['turns'][name] = dict(prompt=prompt, cache_prompt=cache, reply=reply)
        event, = observe({'restored': 'restore', 'rejected': 'reject'}.get(disk))
        item.update(observed=event, boot=b7_profile.check(data))
        run.save('loss', data)
        t = reply['timings']
        read, reused = t['prompt_n'], t['cache_n']
        print(name, event.get('disk_restore'), event.get('source'), 'matched', event.get('matched'),
              'reused', reused, 'read', read, 'reread', event.get('reread'), flush=True)
        # Repeating the entire input reserves at least one token for logits.
        # No check depends on which token was sampled, or on its text.
        if (event['disk_restore'] != disk or event['source'] != source or event['capacity'] != 65536
                or event['first_ms'] is not None or (event.get('restore_ms') is not None) != (disk == 'restored')
                or (event.get('ram_restore_ms') is not None) != (source == 'ram')
                or event['input'] != len(tokens) or read + reused != len(tokens) or not 0 < read <= len(tokens)
                or event['read'] != read or event['reused'] != reused or bool(reused) != reuse
                or event['generated'] != t['predicted_n'] or t['predicted_n'] != 1
                or event['matched'] != (len(tokens) if reuse else 0)
                or (event['reread'] != max(0, event['matched'] - reused) if cache else 'reread' in event)):
            raise RuntimeError(f'{name}: unexpected completion or cache accounting')

    # Lose the directory after the router starts but before it spawns a worker.
    inventory(0)
    notice.unlink()
    slots.rmdir()
    pid = load()
    complete('directory gone', 'missing')
    if slots.exists():
        raise RuntimeError('lookup recreated the directory')
    path = save()
    path.unlink()
    svc.unload(data, MODEL, pid, save=False)
    inventory(0)

    pid = load()
    complete('file gone', 'missing')
    slots.chmod(0o500)
    try:
        control('/save', dict(saved=0, failed=1), 'save_failed')
        complete('read only', 'skipped', 'live', reuse=True)
        inventory(0)
    finally:
        slots.chmod(0o700)
    path = save()
    svc.unload(data, MODEL, pid, save=False)

    pid = load()
    complete('same input', 'restored', 'disk', reuse=True)
    complete('side request', 'skipped', 'live', prompt='other')
    complete('RAM return', 'skipped', 'ram', reuse=True)
    complete('reuse off', 'skipped', cache=False)
    svc.unload(data, MODEL, pid, save=False)

    pid = load()
    complete('unrelated input', 'restored', 'disk', prompt='other')
    svc.unload(data, MODEL, pid, save=False)
    with path.open('r+b') as f:
        f.truncate(1)  # break the primary header, not an optional appendix
    pid = load()
    complete('damaged', 'rejected')
    inventory(0)
    path = save()
    svc.unload(data, MODEL, pid, save=False)

    # Leave a real, matching slot available. Turning persistence off is not
    # the same as disabling prompt reuse, so reread must still be observed.
    before = path.stat()
    notice.unlink()
    control('/limit', dict(limit_gb=0, dropped=0), body=dict(gb=0))
    pid = load()
    complete('disk off', 'disabled')
    without_events()
    control('/save', dict(saved=0, failed=0))
    svc.unload(data, MODEL, pid, save=False)
    after = path.stat()
    if (set(slots.iterdir()) != {path} or not os.path.samestat(before, after)
            or before.st_mtime_ns != after.st_mtime_ns or before.st_size != after.st_size):
        raise RuntimeError('disabled cache wrote a file')
    control('/limit', dict(limit_gb=8, dropped=0), body=dict(gb=8))
    inventory(1)
    control('', dict(removed=1), 'clear')
    inventory(0)
    try:
        with urllib.request.urlopen(svc.GOV + '/a3i/live', timeout=5):
            raise RuntimeError('live text view enabled')
    except urllib.error.HTTPError as e:
        with e:
            row['live_status'] = e.code
            if e.code != 404:
                raise


def main(label):
    data = svc.begin(label, [MODEL], 11, svc.CONTINUITY)
    data.update(model_name=bench.router_name(MODEL),
                inputs=dict(same=list(range(10000, 10064)), other=list(range(20000, 20064))))

    def measure(row):
        with tempfile.TemporaryDirectory(dir=run.RES) as tmp, \
                svc.router(data, row, svc.CONTINUITY, False, slot_dir=Path(tmp), no_texts=True) as proc:
            exercise(data, row, proc, Path(tmp) / 'slots')

    b7_profile.capture(data, 'loss', 'loss', measure)


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ['--startup']) or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    os.umask(0o077)
    (startup if sys.argv[2:] else main)(sys.argv[1])
