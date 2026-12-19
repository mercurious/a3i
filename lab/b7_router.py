#!/usr/bin/env python3
"""python3 b7_router.py LABEL [--preview]   check dense selection and rollback, not speed.

Normal model directory, a3i-presets, one worker, 65,536 tokens, governor
and cache observations, all on private lab paths and ports. Require a 64
floor only on the opted-in dense worker, and the original one after a
model switch, with the switch off and with a custom inherited floor.
"""
import contextlib
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error

import b7_profile
import b7_queue
import bench
import gate1
import gate2
import parity
import progress
import run

DENSE = run.LAB.parent / 'deps/b7/dense'
ARM = run.LAB.parent / 'deps/b7/arm'
ARM6 = run.LAB.parent / 'deps/b7/arm6'
PREVIEW = run.LAB.parent / 'deps/b7/preview'
BUILDS = {root.name: root for root in (DENSE, ARM, ARM6, PREVIEW)}
SHIPPED = run.LAB / 'llama-paced'
PRESETS = run.LAB.parent / 'systemd/a3i-presets'
GOV = f'http://127.0.0.1:{gate2.GOVERNOR_PORT}'
FLOOR = 'GGML_OP_OFFLOAD_MIN_BATCH'
LIBS = ('libggml-', 'libvulkan_asahi', 'libllama', 'llama-server', 'libomp')


def manifest(root):
    lines = (root / 'build.txt').read_text().splitlines()
    for line in lines[1:]:
        digest, name = line.split('  ')
        if run.sha256(run.LAB.parent / name) != digest:
            raise RuntimeError(f'build manifest mismatch: {name}')
    return lines


def begin(label, models, count, root=DENSE):
    if label is not None:
        run.RES = run.LAB / 'results/b7' / label
        run.RES.mkdir(parents=True)
    for sig in (signal.SIGALRM, signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, b7_queue.interrupt)
    b7_profile.watched()
    if 'A3I_DENSE_SHORT' in os.environ or 'LD_PRELOAD' in os.environ:
        sys.exit('unset lab overrides')
    data = b7_profile.conditions(count)
    data['build'] = manifest(root) if root != SHIPPED else []
    progress.note('Checking router, governor and model files. Installed services stay up.')
    parity.register('qwen38')
    data.update(machine=parity.machine(), governor=run.sha256(gate2.GOVERNOR), presets=run.sha256(PRESETS),
                files={m: parity.check_files(m) for m in models})
    return data


def ready(proc, url):
    deadline = time.monotonic() + 60
    while proc.poll() is None and time.monotonic() < deadline:
        try:
            if run.http_json(url, timeout=2):
                return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(.2)
    raise RuntimeError(f'{url} not ready; see lab log')


@contextlib.contextmanager
def service(cmd, env, log, url):
    with log.open('x') as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            ready(p, url)
            yield p
        finally:
            if gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)
            p.terminate()
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
                raise


@contextlib.contextmanager
def router(data, row, root, enabled, floor=512, budget=bench.BUDGET_US):
    b7_queue.lab_free()
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('127.0.0.1', gate2.GOVERNOR_PORT))
    b7_profile.watched()
    b7_profile.check(data)
    gate1.CTL.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix='a3i-b7-', dir=gate1.CTL.parent) as tmp:
        slots = Path(tmp) / 'slots'
        slots.mkdir(mode=0o700)
        preset = Path(tmp) / 'models.ini'
        subprocess.run([PRESETS, parity.MODELS_DIR, preset], env=dict(os.environ, A3I_HYBRID_MIN_GB='12'), check=True)
        shared = dict(os.environ, A3I_EVENTS=str(Path(tmp) / 'events'))
        cfg = dict(bench.LOW, GGML_OP_OFFLOAD_MIN_BATCH=str(floor), GGML_VK_PACE_CTL=str(gate1.CTL),
                   GGML_VK_PACE_BUDGET_US=str(budget), GGML_VK_PACE_HEAVY_GRAPHS='1', LD_LIBRARY_PATH=str(root / 'bin'))
        if enabled:
            cfg['A3I_DENSE_SHORT'] = '1'
        cmd = [str(root / 'bin/llama-server'), '--models-dir', str(parity.MODELS_DIR), '--models-preset', str(preset),
               '--models-max', '1', '-c', str(bench.CTX), '--parallel', '1', '--flash-attn', 'on', '--fit', 'off',
               '--slot-save-path', str(slots), '--host', '127.0.0.1', '--port', str(run.PORT), '-lv', '4']
        proxy = [str(gate2.GOVERNOR), '--listen', f'127.0.0.1:{gate2.GOVERNOR_PORT}', '--upstream', gate1.URL,
                 '--ctl', str(gate1.CTL), '--slot-dir', str(slots), '--slot-cache-gb', '0',
                 '--budget-us', str(budget), '--idle-s', '0']
        row.update(router=cmd, proxy=proxy, env=cfg, preset=preset.read_text(), workers=[])
        path = run.RES / (row['name'] + '-router.log')
        progress.server(path)
        with service(cmd, {**shared, **cfg}, path, gate1.URL + '/health') as proc, \
                service(proxy, shared, run.RES / (row['name'] + '-governor.log'), GOV + '/a3i/status'):
            yield proc
    b7_profile.check(data)


def model_state(url, name, target):
    deadline = time.monotonic() + 150
    while True:
        models = run.http_json(url + '/v1/models', timeout=5)['data']
        state, = [m['status'] for m in models if m['id'] == name]
        if state['value'] == target:
            return state
        if state['value'] == 'failed' or time.monotonic() >= deadline:
            raise RuntimeError(f"{name}: expected {target}, got {state['value']}")
        time.sleep(.25)


def load(data, row, router_pid, key, expected, url=GOV):
    b7_profile.watched()
    b7_profile.check(data)
    name = bench.router_name(key)
    progress.note(f"{row['name']} · loading {name} through {url}")
    started = time.monotonic()
    run.http_json(url + '/models/load?autoload=false', dict(model=name), timeout=180)
    state = model_state(url, name, 'loaded')
    elapsed = time.monotonic() - started
    pid, = subprocess.check_output(['pgrep', '-P', str(router_pid), '-x', 'llama-server'], text=True).split()
    wanted = {FLOOR, 'GGML_VK_PACE_CTL', 'GGML_VK_QUEUE_PRIORITY_LOW', 'A3I_DENSE_SHORT', 'LD_LIBRARY_PATH'}
    env = {k: v for item in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
           for k, _, v in [item.decode(errors='replace').partition('=')] if k in wanted}
    worker = dict(model=name, load_s=elapsed, args=state['args'], env=env, mapped=run.mapped(pid, LIBS),
                  mem_available_gb=bench.mem_available_gb())
    row['workers'].append(worker)
    print(time.strftime('%T'), row['name'], key, 'floor', env.get(FLOOR), 'loaded in', round(elapsed, 2), 's', flush=True)
    if env.get(FLOOR) != str(expected) or env.get('GGML_VK_PACE_CTL') != row['env']['GGML_VK_PACE_CTL']:
        raise RuntimeError(f'unexpected worker configuration: {env}')
    lib = Path(row['env']['LD_LIBRARY_PATH']) / 'libggml-vulkan.so'
    if (worker['mapped'].get(str(lib)) != run.sha256(lib) or not all(worker['mapped'].values())
            or '/usr/lib64/libvulkan_asahi.so' not in worker['mapped']):
        raise RuntimeError(f'unexpected worker libraries: {worker["mapped"]}')
    b7_profile.check(data)
    return int(pid)


def unload(data, key, pid, url=GOV):
    name = bench.router_name(key)
    # The model may vanish from the live list before the worker frees its buffers.
    fd = os.pidfd_open(pid)
    try:
        # Never save a benchmark over the user's conversation.
        run.http_json(url + '/models/unload?autoload=false', dict(model=name), timeout=60)
        if not select.select([fd], [], [], 60)[0]:
            raise RuntimeError(f'{name}: worker still alive after unload')
    finally:
        os.close(fd)
    model_state(url, name, 'unloaded')
    b7_profile.check(data)


def selection(label, root):
    data = begin(label, ['qwen38', 'small', 'mid', 'qwen4'], 0, root)
    for name, enabled, floor, models in [('enabled', True, 512, ['qwen38', 'small', 'mid', 'qwen4']),
                                         ('disabled', False, 512, ['qwen38']), ('custom', True, 256, ['qwen38'])]:
        def check(row):
            with router(data, row, root, enabled, floor) as proc:
                for model in models:
                    expected = 64 if name == 'enabled' and model == 'qwen38' else floor
                    pid = load(data, row, proc.pid, model, expected)
                    unload(data, model, pid)
        b7_profile.capture(data, name, 'selection', check)
    progress.note('Dense selection checked; other models, custom threshold and rollback left on the original path.')


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ['--preview']) or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    selection(sys.argv[1], PREVIEW if sys.argv[2:] else DENSE)
