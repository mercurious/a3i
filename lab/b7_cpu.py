#!/usr/bin/env python3
"""python3 b7_cpu.py LABEL [--floor CHECK | --arm CHECK]   Qwen3.8, 65,536, 96 in / 64 sampled.

Below 512 new tokens both phases run on CPU. Compare the shipped hybrid to
CPU with and without repack on the same greedy work. Two opposite orders,
wall per request, generation t/s and frames. Follow a >=5% gain, not a
release gate. Require the lab console, empty router and governor dashboard.

--floor: after b7_widths.py CHECK, change only the hybrid threshold to 64
for two more requests. Same control, same 92-token batch and four-token tail.
--arm: after b7_panel.py CHECK, require the same greedy ids as §4.70.
"""
import json
import re
import signal
import sys
import time

import b7_profile
import b7_queue
import b7_router
import bench
import gate1
import metal
import parity
import progress
import run
import session

MODEL = 'qwen38'
ARMS = {'hybrid': '', 'cpu': 'device=none', 'plain': 'device=none,args=--no-repack'}


def request(data, row, pid, body):
    b7_profile.watched()
    b7_profile.check(data)
    progress.note(f"{row['name']}: 96 uncached in, 64 out · same CPU threads, one slot")
    before = gate1.pace_read()
    cpu = session.cpu_start(pid)
    start = time.monotonic()
    reply = run.http_json(gate1.URL + '/completion', body, timeout=180)
    end = time.monotonic()
    t = reply['timings']
    row.update(span=[start, end], wall_request_s=end - start, timings=t, tokens=reply['tokens'],
               server_rss_gb=run.rss_gb(pid), mem_available_gb=bench.mem_available_gb(),
               cpu=session.cpu_end(pid, cpu), submits=gate1.pace_read()['submits'] - before['submits'])
    progress.step()
    if ((t['cache_n'], t['prompt_n'], t['predicted_n'], len(row['tokens'])) != (0, 96, 64, 64)
            or bool(row['submits']) != (row['spec']['min_batch'] == '64')):
        raise RuntimeError(f"unexpected work: {t}, {row['submits']} paced submits")
    b7_profile.check(data)
    row.update(parity.phases(start, start + t['prompt_ms'] / 1000, end,
                             t['prompt_per_second'], t['predicted_per_second']))
    print(time.strftime('%T'), row['name'], f"{end-start:.3f} s,",
          row['prefill']['tok_s'], '/', row['decode']['tok_s'], 't/s', row['cpu'], flush=True)


def arm(data, row, spec):
    b7_queue.lab_free()
    b7_profile.watched()
    b7_profile.check(data)
    row.update(spec=spec, mem_available_before_gb=bench.mem_available_gb())
    with bench.server(MODEL, row['name'], spec) as srv:
        try:
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            row.update(mapped=run.mapped(srv.pid, ('libggml-', 'libvulkan_asahi', 'libllama', 'llama-server', 'libomp')))
            if 'expected' in data and run.mapped(srv.pid) != data['expected']:
                raise RuntimeError('not the checked backend and driver')
            if not any('libggml-cpu-' in p for p in row['mapped']) or not all(row['mapped'].values()):
                raise RuntimeError('missing CPU library or library replaced')
            prompt = metal.long_tokens(MODEL, 96)
            body = dict(prompt=prompt, temperature=0, seed=42, ignore_eos=True, n_predict=64,
                        cache_prompt=False, return_tokens=True)
            if body != data.setdefault('request', body):
                raise RuntimeError('prompt or sampler changed from the reference')
            if 'cpu_sha256' in data and data['cpu_sha256'] not in row['mapped'].values():
                raise RuntimeError('CPU backend differs from the checked graph library')
            with gate1.desktop(None):
                row['gears'] = run.GEARS.windows
                row['idle_power'] = bench.idle_power(6)
                request(data, row, srv.pid, body)
                if 'greedy' in data and row['tokens'] != data['greedy']:
                    raise RuntimeError('greedy ids differ from the shipped hybrid')
        finally:
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)


def main(label, mode=None, check=None):
    run.RES = run.LAB / 'results/b7' / label
    run.RES.mkdir(parents=True)
    parity.register(MODEL)
    b7_profile.watched()
    arms = {None: ARMS, '--floor': {'floor': 'min_batch=64'}, '--arm': {'arm': ''}}[mode]
    order = [*arms, *reversed(arms)]
    data = b7_profile.conditions(len(order))
    del data['build']  # not the lab overlay: record the actual mapped libraries instead
    if mode == '--arm':
        prior = json.loads((run.RES.parent / check / 'panel.json').read_text())
        row, = [r for r in prior['runs'] if r['name'] == 'check-panel']
        control = json.loads((run.RES.parent / 'qwen38-host/cpu.json').read_text())
        root = b7_router.BUILDS[prior.get('variant', 'arm')]
        arms['arm'] = f'lib={root}'
        data['build'] = b7_router.manifest(root)
        if not row.get('values') or 'error' in row:
            raise RuntimeError('ARM panel not qualified')
        data.update(checked=check, cpu_sha256=row['cpu'], request=control['request'], greedy=control['runs'][0]['tokens'])
        progress.note('Qwen3.8: test all 64 greedy ids against the shipped hybrid. Same 512-token floor.')
    elif mode == '--floor':
        prior = json.loads((run.RES.parent / check / 'widths.json').read_text())
        row, = prior['runs']
        if (not {64, 92}.issubset(prior['widths']) or row.get('passed') != 33 * len(prior['widths'])
                or 'error' in row):
            raise RuntimeError('short dense products not qualified')
        data.update(checked=check, expected=row['mapped'])
        progress.note('Qwen3.8: read the same short turn on Vulkan, still generate on CPU. Checking weights.')
    else:
        progress.note('Qwen3.8: why did CPU alone generate faster than the hybrid? Checking weights.')
    data.update(model=MODEL, files=parity.check_files(MODEL), machine=parity.machine(), order=order)
    for i, name in enumerate(order):
        _, spec = bench.variant(MODEL, f'{name}:{arms[name]}')
        spec['args'] = spec.get('args', '') + '+-lv+4'
        b7_profile.capture(data, f'{i+1}-{name}', 'cpu', lambda row: arm(data, row, spec))


if __name__ == '__main__':
    if not ((len(sys.argv) == 2 or (len(sys.argv) == 4 and sys.argv[2] in ('--floor', '--arm')))
            and all(re.fullmatch(r'\w[\w-]*', value) for value in sys.argv[1::2])):
        sys.exit(__doc__)
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, b7_queue.interrupt)
    main(*sys.argv[1:])
