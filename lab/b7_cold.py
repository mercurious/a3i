"""BENCH_ROUTER=agent python3 bench.py run LABEL [small|mid|qwen4 ...]

Same cold prompts, output lengths, rounds and desktop blocks. The lab
blocks use b7-server --agent through the normal presets and private
governor. The installed block always measures the unchanged live units.
No service starts, configuration changes or slot saves. Stop on a hardware
fault or another client's work. Require 118 FPS and <=1.1% late reading.

BENCH_ROUTER=local-private measures --local on the three shipped models
without submitting anything through the installation. This is a partial
regression only, never the installed control or a release pass.
"""
from pathlib import Path
import re
import time

import b7_profile
import b7_router as svc
import bench
import gate1
import parity
import progress
import run


def live_cursor():
    state = run.http_json(bench.INSTALLED + '/a3i/requests?since=18446744073709551615', timeout=5)
    if state['active']:
        raise RuntimeError('another client is using the installed governor')
    return state['instance'], state['last']


def saved_slots():
    cache = run.http_json(bench.INSTALLED + '/a3i/status', timeout=5)['slot_cache']
    if not cache:
        return []
    # No slot contents or prompts. A restore touches mtime; a save replaces the inode.
    return sorted((st.st_ino, st.st_size, st.st_mtime_ns) for f in Path(cache['dir']).glob('*.slot')
                  for st in [f.stat()])


def check(data, cursor, count):
    if cursor:
        if live_cursor() != (cursor[0], cursor[1] + count):
            raise RuntimeError('installed governor restarted or served another client; not unloading its worker')
    else:
        b7_profile.watched()
    b7_profile.check(data)


def run_blocks(data, key, model, pid, blocks, cursor=None):
    live = cursor is not None
    url = bench.INSTALLED if live else svc.GOV
    port = int(url.rsplit(':', 1)[1])
    name = bench.router_name(key)
    check(data, cursor, 0)
    progress.note(f'{key} · {url} · cold warm-up, slot restore disabled')
    # Explicit load, warm-up, measurements and eject all bypass the governor's
    # disk-cache handling. Never load, touch or replace a user's saved chat.
    run.http_json(url + '/completion?autoload=false', dict(model=name, n_predict=1, cache_prompt=False,
                  prompt=run.prompt_text(gate1.PROMPT_CHARS[key])), timeout=300)
    count = 1
    progress.step()
    check(data, cursor, count)
    for block, mode in blocks:
        with gate1.desktop(mode):
            rounds = []
            for i in range(parity.ROUNDS):
                check(data, cursor, count)
                progress.note(f'{key} · {block} · cold {i+1}/{parity.ROUNDS}')
                state = bench.governor_state() if live else None
                r = bench.request(key, pid, port, {'model': name}, autoload=False)
                rounds.append(r)
                model['blocks'][block] = rounds
                count += 1
                if live:
                    r['governor'] = [state, bench.governor_state()]
                progress.step()
                run.save(data['label'], data)
                check(data, cursor, count)
                t = r['timings']
                if t['cache_n'] or t['predicted_n'] != gate1.DECODE_TOKENS[key] or not t['prompt_n']:
                    raise RuntimeError(f'cached or incomplete cold request: {t}')
                if mode and 'chrome' not in r['prefill']:
                    raise RuntimeError('missing Chrome prefill window')
        print(bench.line(key, block, rounds), flush=True)
        check(data, cursor, count)


def installed(data, key, model):
    # Never use bench.installed's start/stop logic for an isolated candidate.
    for unit in bench.UNITS:
        if bench.systemctl('is-active', '--quiet', unit).returncode:
            raise RuntimeError(f'live {unit} required')
    router_pid = int(bench.systemctl('show', '-p', 'MainPID', '--value', 'a3i-llama').stdout)
    env = bench.systemctl('show', '-p', 'Environment', '--value', 'a3i-llama').stdout.split()
    cfg = {k: v for e in env if e.startswith(('A3I_CTX=', 'A3I_HYBRID_MIN_GB=', 'GGML_', 'LD_LIBRARY_PATH=', 'HK_SYSMEM='))
           for k, v in [e.split('=', 1)]}
    row = model['installed'] = dict(name=f'{key}-installed', env=cfg, workers=[], before=saved_slots())
    if cfg.get(svc.FLOOR) != '512' or cfg.get('A3I_CTX') != str(bench.CTX):
        raise RuntimeError('installed services not using the measurement defaults')
    start, cursor = time.time(), live_cursor()
    try:
        pid = svc.load(data, row, router_pid, key, 512, bench.INSTALLED)
        row['server_libs'] = row['workers'][0]['mapped']
        run_blocks(data, key, model, pid, [('installed', None)], cursor)
    finally:
        try:
            # The worker may already be up if a selection or library check failed.
            # Never eject after a model change or another client's request.
            expected = cursor[1] + 1 + len(model['blocks'].get('installed', []))
            if row['workers'] and live_cursor() in (cursor, (cursor[0], expected)):
                pid = row['workers'][0]['pid']
                if Path(f'/proc/{pid}').exists() and svc.worker_pid(router_pid) == pid:
                    svc.unload(data, key, pid, bench.INSTALLED)
        finally:
            row['after'] = saved_slots()
            bench.units_log(run.RES / f"gate1-{key}-bench-{data['label']}-installed.log", start)
    if row['before'] != row['after']:
        raise RuntimeError('live slot files changed')
    b7_profile.watched()


def measure(label, models, variant):
    # The placement helpers import perop, which has its own default for run.RES.
    run.RES = bench.RES
    if (bench.ICD or not re.fullmatch(r'\w[\w-]*', label) or (run.RES / f'{label}.json').exists()
            or not set(models).issubset(bench.SETUP)):
        raise SystemExit('need a fresh label, shipped models and no ICD override')
    private = variant == 'local-private'
    if not private and variant not in ('preview', 'agent'):
        raise SystemExit(f'unknown lab router: {variant}')
    if private and set(models) != set(bench.SETUP):
        raise SystemExit('local-private needs all three shipped models')
    root = svc.LOCAL if private else svc.BUILDS[variant]
    per_model = (1 + 2 * parity.ROUNDS) if private else (2 + 3 * parity.ROUNDS)
    data = svc.begin(None, models, len(models) * per_model, root)
    if private:
        data['installed_omitted'] = 'private regression only; no requests through installed workers'
    data.update(label=label, models={}, rounds=parity.ROUNDS, budget_us=bench.BUDGET_US,
                icd=None, driver=run.driver(), router=variant)
    for key in models:
        model = data['models'][key] = dict(setup=dict(bench.SETUP[key], c=str(bench.CTX)), blocks={})
        row = model['candidate'] = dict(name=f'{label}-{key}')
        try:
            with svc.router(data, row, root, True, policy='local' if private else None) as proc:
                pid = svc.load(data, row, proc.pid, key, 512)
                model['server_libs'] = row['workers'][0]['mapped']
                run_blocks(data, key, model, pid, parity.BLOCKS)
                svc.unload(data, key, pid)
            if not private:
                installed(data, key, model)
        except Exception as e:
            model['error'] = str(e)
            raise
        finally:
            model.update(boot=run.boot_state(), gpu_timeouts=bench.gpu_timeouts() - data['gpu_timeouts'])
            run.save(label, data)
