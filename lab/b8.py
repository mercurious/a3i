#!/usr/bin/env python3
"""python3 b8.py LABEL [--panel CHECK | --threads WIDTH_RUN | --rewind CHECK]   Qwen3.8 verification.

--rewind: on the integrated agent build, compare every next logit after
trimming a live or serialized four-row verification. Require bit equality,
one permitted rollback and rejection beyond the pending window.

--threads: four CPU positions only, same panel library and inputs as a
completed --panel run. Try the six generation threads for verification
instead of the four hybrid prompt threads. No wide prompts or GPU changes.
Require identical decisions and >=5% less time to try a server.

Use §4.59's Fedora control, all GPU and host weights, no draft. CPU checks
before the model, then a separate placement process per arm before timing.
Require identical fixed input tokens and one output row per input. A pass
must beat its width in single steps even with perfect acceptance to pursue.
No server speed or desktop verdict. Keep the dashboards up and router empty.
--panel: only host weights on the CPU build checked by b7_panel.py. Use
scheduler debugging for placement, never in the separate timed process.
"""
import gzip
import json
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import time

import activity
import b7_profile
import b7_queue
import b7_router
import b7_turn
import b7_widths
import bench
import gate1
import parity
import perop
import progress
import run

BIN = b7_profile.BIN
EXE = BIN.parent / 'verification'
MODEL = 'qwen38'
WIDTHS = (1, 2, 4, 8, 16)
N = WIDTHS[-1]
ROUNDS = 3


def inputs():
    # 96 prefix tokens, one output. Verification asks for all outputs, so
    # the vocabulary projection is now wide too. Other weights are already
    # represented among the 33 wide shapes (including layer 63).
    ops = b7_widths.products([96, *WIDTHS])
    lines = [perop.parse(x) for x in perop.ops_text(MODEL).splitlines()]
    head, = [spec for spec, name, _, _ in lines if name == 'result_output']
    fields = head.split()
    if fields[2:4] != ['248320', '1'] or fields[-9:-3] != ['0', '5120', '1', '1', '1', '4']:
        raise RuntimeError('not the Qwen3.8 output projection')
    for width in WIDTHS:
        fields[3] = fields[-7] = str(width)
        fields[-2] = fields[-1] = str(width * int(fields[-3]))
        ops[f'headx{width}'] = ' '.join(fields)
    return ops


def check_products(data, row):
    ops = inputs()
    path = run.RES / 'verify.ops'
    path.write_text(''.join(f'{spec} {name}\n' for name, spec in ops.items()))
    log = run.RES / 'test.log'
    env = dict(b7_profile.PACE, LD_LIBRARY_PATH=str(BIN), TEST_ARG_PARALLEL_WORKERS='1')
    row.update(env=env, inputs=run.sha256(path))
    b7_profile.watched()
    progress.note(f'Qwen3.8 · CPU agreement on {len(ops)} dense products including the output head')
    b7_profile.backend_ops(data, row, 'test', path, list(ops), log, env, data['expected'])
    row['passed'] = sum(s.startswith('  MUL_MAT(name=') and s.endswith('): OK')
                        for s in perop.ANSI.sub('', log.read_text()).splitlines())
    if row['passed'] != len(ops) or 'queue global priority LOW' not in log.with_suffix('.stderr').read_text():
        raise RuntimeError('incomplete CPU matches or missing LOW queue')
    print(row['passed'], 'verification product matches', flush=True)


def placement(path):
    graphs = b7_profile.assignments(path, {'MUL_MAT'})
    if len(graphs) != len(WIDTHS)+1:
        raise RuntimeError(f'prefix + five verification graphs expected, got {len(graphs)}')
    out = {}
    for w, g in zip([96, *WIDTHS], graphs, strict=True):
        groups = {}
        for device, counts in g['products'].items():
            widths = {}
            for key, count in counts.items():
                cols = int(key.split()[1].split('x')[1])
                widths[cols] = widths.get(cols, 0) + count
            groups[device] = widths
        out[w] = dict(splits=g['splits'], products=groups, nodes={d: sum(c.values()) for d, c in g['devices'].items()})
    return out


def host_placement(path):
    # Release binaries lack the profile overlay. Ignore reserve graphs before
    # the first width marker. The destination assignment follows the node name.
    node = re.compile(r'node #\s*\d+ \(\s*MUL_MAT\): .*?\[\s*(\w+) [^\]]*\] use=\d+,c=1:')
    out, width = {}, None
    with path.open(errors='replace') as f:
        for line in f:
            if line.startswith('verify width '):
                width = int(line.split()[-1])
                out[width] = dict(products={})
            elif width and (m := node.search(line)):
                group = out[width]['products'].setdefault(m[1], {width: 0})
                group[width] += 1
    return out


def read_pass(proc, raw, width, count, layout, threads):
    start = time.monotonic()
    proc.stdin.write(f'{width} {count} {threads}\n')
    proc.stdin.flush()
    times, logits = [], []
    for line in proc.stdout:
        raw.write(line)
        kind, *fields = line.split()
        if kind == 'pass':
            at, n, us = map(int, fields)
            if at != len(times)*width or n != width or us <= 0:
                raise RuntimeError(f'unexpected pass: {line}')
            times.append(us)
        elif kind == 'logits':
            at, best, ref = map(int, fields[:3])
            rm, cm, rms, maximum = map(float, fields[3:])
            if at != len(logits) or not 0 <= best < 248320 or not 0 <= ref < 248320:
                raise RuntimeError(f'bad logit row: {line}')
            logits.append(dict(best=best, ref=ref, ref_margin=rm, margin=cm, rms=rms, max_abs=maximum))
        elif line == f'end {width} {count}\n':
            if len(times)*width != count or len(logits) != (0 if layout else count):
                break
            raw.flush()
            return dict(width=width, pass_us=times, logits=logits, elapsed_s=time.monotonic()-start,
                        changed=sum(x['best'] != x['ref'] for x in logits))
        else:
            raise RuntimeError(f'unexpected output: {line}')
    raise RuntimeError('incomplete native verification; see stderr')


def measure(data, row, device, layout):
    b7_profile.watched()
    b7_queue.lab_free()
    b7_profile.check(data)
    path = run.RES / (row['name'] + '.nodes')
    panel = data.get('panel')
    lib = panel['bin'] if panel else str(BIN)
    env = dict(b7_profile.PACE, LD_LIBRARY_PATH=lib, GGML_OP_OFFLOAD_MIN_BATCH='512',
               GGML_VK_PACE_CTL=str(gate1.CTL))
    if layout:
        if panel:
            env['GGML_SCHED_DEBUG'] = '2'
        else:
            env['A3I_PLACEMENT'] = str(path)
    gate1.CTL.unlink(missing_ok=True)
    row.update(env=env, device=device, layout=layout, work=[], mem_before=bench.mem_available_gb())
    errfile = run.RES / (row['name'] + '.stderr')
    rewind = data.get('rewind', False)
    cmd = [EXE, lib, run.MODELS[MODEL], device, 'rewind' if rewind else 'layout' if layout else 'time']
    with errfile.open('x') as err, (run.RES / (row['name'] + '.log')).open('x') as raw, activity.native() as publish, \
            subprocess.Popen(cmd, env=dict(os.environ, **env), text=True, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=err) as proc:
        try:
            signal.alarm(180)
            progress.server(errfile)
            progress.note(f'{device} · 96 fixed prefix ids and a private sequence checkpoint')
            proc.stdin.write(' '.join(map(str, data['tokens'])) + '\n')
            proc.stdin.flush()
            line = proc.stdout.readline()
            raw.write(line)
            if not line.startswith('ready 248320 '):
                raise RuntimeError(f'no Qwen3.8 checkpoint: {line!r}; see {errfile.name}')
            publish('Writing')
            _, _, size, first = line.split()
            row.update(checkpoint_bytes=int(size), first=int(first), mapped=b7_profile.mapped(proc.pid, data['expected']),
                       cpu=run.mapped(proc.pid, ('libggml-cpu-', 'libllama.so', 'libomp')), mem_loaded=bench.mem_available_gb())
            if panel and panel['cpu'] not in row['cpu'].values():
                raise RuntimeError('the CPU library differs from the bitwise check')
            if 'queue global priority LOW' not in errfile.read_text():
                raise RuntimeError('no LOW priority queue')
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            if rewind:
                progress.note('Comparing live and restored logits after retaining one to four verification positions.')
                for trim in range(4):
                    line = proc.stdout.readline()
                    raw.write(line)
                    if not line.startswith(f'matched {trim} 248320 '):
                        raise RuntimeError(f'replay mismatch at trim {trim}; see {errfile.name}')
                    row['work'].append(dict(trim=trim, matched=248320, top=int(line.split()[3])))
                    progress.step()
                line = proc.stdout.readline()
                raw.write(line)
                if line != 'bounds live restored single-use wide\n':
                    raise RuntimeError('rewind bound check failed')
                row['bounds'] = line.strip()
            for i in range(0 if rewind else 1 if layout else ROUNDS + 1):
                if data.get('thread_control'):
                    order = [(4, 4), (4, 6)] if i else [(1, 4), (4, 4), (4, 6)]
                else:
                    order = [(width, 4) for width in WIDTHS]
                for width, threads in (reversed(order) if i % 2 else order):
                    signal.alarm(120)
                    b7_profile.check(data)
                    b7_profile.watched()
                    progress.note(f"{row['name']} · {'warm-up' if i==0 else 'round '+str(i)} · {width} logits per pass, "
                                  f"{threads if width > 1 else 6} CPU threads")
                    count = width if layout or (i == 0 and width > 1) else N
                    group = read_pass(proc, raw, width, count, layout, threads)
                    group.update(round=i, threads=threads if width > 1 else 6)
                    row['work'].append(group)
                    progress.step()
                    if not layout:
                        print(row['name'], i, width, group['threads'], 'threads,', round(statistics.mean(group['pass_us'])/1000, 2), 'ms,',
                              group['changed'], 'different argmax /', count, flush=True)
                    if not layout and width == 1 and group['changed']:
                        raise RuntimeError('one-token greedy path did not repeat')
            proc.stdin.close()
            if proc.wait(timeout=30):
                raise RuntimeError(f'{row["name"]} exited {proc.returncode}')
        finally:
            signal.alarm(0)
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if path.exists():
                with path.open('rb') as src, gzip.open(path.with_suffix('.nodes.gz'), 'xb') as dest:
                    shutil.copyfileobj(src, dest)
    if rewind:
        print('Live and restored: 993280 identical scores;', row['bounds'], flush=True)
    elif layout:
        if panel:
            row['placement'] = host_placement(errfile)
            b7_queue.archive(errfile)
        else:
            row['placement'] = placement(path)
            path.unlink()
        for w in WIDTHS:
            want = {'CPU' if device == 'host' else 'Vulkan0': {w: 497}}
            if row['placement'][w]['products'] != want:
                raise RuntimeError(f'{device} width {w}: {row["placement"][w]}')
    else:
        timed = [g for g in row['work'] if g['round']]
        if data.get('thread_control'):
            if any(g['logits'] != timed[0]['logits'] for g in timed[1:]):
                raise RuntimeError('verification logits summaries changed between thread counts')
            by_thread = {n: [statistics.mean(g['pass_us']) for g in timed if g['threads'] == n] for n in (4, 6)}
            row['thread_us'] = by_thread
            row['share'] = statistics.median(by_thread[6]) / statistics.median(by_thread[4])
            print('six / four threads:', round(row['share'], 4), flush=True)
            return
        cost = {w: [sum(g['pass_us']) / len(g['pass_us']) for g in timed if g['width'] == w] for w in WIDTHS}
        row['mean_pass_us'] = cost
        base = statistics.median(cost[1])
        row['break_even_tokens'] = {w: statistics.median(v) / base for w, v in cost.items()}
        print(device, 'tokens required per pass before draft costs', row['break_even_tokens'], flush=True)


def main(label, checked=None, mode=None):
    threads = mode == '--threads'
    rewind = mode == '--rewind'
    run.RES = run.LAB / 'results/b7' / label
    run.RES.mkdir(parents=True)
    for sig in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, b7_queue.interrupt)
    parity.register(MODEL)
    b7_profile.watched()
    devices = ('host',) if checked else ('host', 'gpu')
    count = 3 + 2*ROUNDS if threads else len(devices) * len(WIDTHS) * (ROUNDS+2)
    data = b7_profile.conditions(4 if rewind else count)
    if rewind:
        data.update(rewind=True, n_rs_seq=3)
    source = run.LAB / 'b8.cpp'
    headers = run.LAB.parent / 'build-src'
    cmd = ['clang++', '-O3', '-std=c++17', '-Wall', '-Wextra', '-Werror', f'-I{headers}/include',
           f'-I{headers}/ggml/include', str(source), '-o', str(EXE), f'-L{BIN}', '-lllama', '-lggml', '-lggml-base']
    subprocess.run(cmd, check=True)
    prior = run.RES.parent / 'qwen38-host/cpu.json'
    record = json.loads(prior.read_text())
    tokens = record['request']['prompt'] + record['runs'][0]['tokens'][:N]
    if len(tokens) != 96+N or record['runs'][0]['tokens'] != record['runs'][-1]['tokens']:
        raise RuntimeError('expected §4.70 fixed token ids')
    _, expected = b7_turn.arms()['system']
    data.update(source=run.sha256(source), compile=cmd, exe=run.sha256(EXE), expected=expected,
                context=8192, prefix=96, continuation=N, n_threads=6, n_threads_batch=4, flash_attn=True,
                model=MODEL, machine=parity.machine(), files=parity.check_files(MODEL),
                input_sha256=run.sha256(prior), tokens=tokens)
    if threads:
        data['thread_control'] = checked
        control = json.loads((run.RES.parent / checked / 'widths.json').read_text())
        if (control['tokens'] != tokens or control['files'] != data['files'] or
                [r['name'] for r in control['runs'] if 'error' not in r] != ['layout-host', 'time-host'] or
                control['runs'][0]['placement']['4']['products'] != {'CPU': {'4': 497}}):
            raise RuntimeError('expected the same verified four-wide CPU workload')
        checked = control['panel']['checked']
    if checked:
        prior = json.loads((run.RES.parent / checked / 'panel.json').read_text())
        root = b7_router.BUILDS[prior.get('variant', 'arm')]
        product, = [r for r in prior['runs'] if r['name'] == 'check-panel']
        data['build'] = b7_router.manifest(root)
        if product.get('error') or not product.get('values') or prior['build'] != data['build']:
            raise RuntimeError('panel graph checks required before native verification')
        data['panel'] = dict(checked=checked, bin=str(root / 'bin'), cpu=product['cpu'])
        vk = root / 'bin/libggml-vulkan.so'
        fedora = '/usr/lib64/libvulkan_asahi.so'
        data['expected'] = {fedora: expected[fedora], str(vk): run.sha256(vk)}
    else:
        b7_profile.capture(data, 'check-products', 'widths', lambda row: check_products(data, row))
    for layout in ((False,) if threads or rewind else (True, False)):
        for device in devices:
            name = ('rewind-' if rewind else 'layout-' if layout else 'time-') + device
            b7_profile.capture(data, name, 'widths', lambda row: measure(data, row, device, layout))


if __name__ == '__main__':
    if not ((len(sys.argv) == 2 or (len(sys.argv) == 4 and sys.argv[2] in ('--panel', '--threads', '--rewind')))
            and all(re.fullmatch(r'\w[\w-]*', s) for s in sys.argv[1::2])):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[3] if len(sys.argv) == 4 else None, sys.argv[2] if len(sys.argv) == 4 else None)
