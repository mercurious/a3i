#!/usr/bin/env python3
"""python3 b7_router.py LABEL [--preview|--agent|--b3]   check selection and rollback, not speed.

Normal model directory, a3i-presets, one worker, 65,536 tokens, governor
and cache observations, all on private lab paths and ports. Require a 64
floor only on the opted-in dense worker, and the original one after a
model switch, with the switch off and with a custom inherited floor.
--b3: only the verified Qwen4 worker gets 128, not the router, other
models or workers inheriting an explicit custom floor.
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

import activity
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
AGENT = run.LAB.parent / 'deps/b7/agent'
CONTINUITY = run.LAB.parent / 'deps/b7/continuity'
B3 = run.LAB.parent / 'deps/b7/b3'
EXPERTS = run.LAB.parent / 'deps/b7/experts'
LOCAL = run.LAB.parent / 'deps/b7/local'
BUILDS = {root.name: root for root in (DENSE, ARM, ARM6, PREVIEW, AGENT, B3, EXPERTS, LOCAL)}
POLICIES = {B3: ('control', 'gpu', 'host'), EXPERTS: ('control', 'panel'), LOCAL: ('control', 'panel', 'local')}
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
    if any(k in os.environ for k in ('A3I_DENSE_SHORT', 'A3I_SLOT_BRANCH', 'LD_PRELOAD')):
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
def service(cmd, env, log, url, preview):
    with log.open('x') as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env, start_new_session=True)
        try:
            ready(p, url)
            yield p
        finally:
            if not preview and gate1.CTL.exists():
                gate1.pace_set(0, 0, 0)
            p.terminate()
            try:
                p.wait(timeout=60)
            except subprocess.TimeoutExpired:
                if gate1.CTL.exists():
                    gate1.pace_set(0, 0, 0)
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
                raise


def native_head(preset):
    """The caller has checked the full parity digest. No inferred or downloaded draft."""
    path = run.MODELS['qwen38']
    if list(path.parent.glob('*.gguf')) != [path]:
        raise RuntimeError(f'expected just {path.name} in {path.parent}')
    section = f"[{bench.router_name('qwen38')}]\n"
    text = preset.read_text()
    if text.count(section) != 1 or section + 'ngl = 0\n' not in text:
        raise RuntimeError('need the measured hybrid preset for Qwen3.8')
    preset.write_text(text.replace(section, section + 'spec-type = draft-mtp\nspec-draft-n-max = 3\n'))


@contextlib.contextmanager
def router(data, row, root, enabled, floor=512, budget=bench.BUDGET_US, *, slot_dir=None, mtp=False, branch=False,
           no_texts=False, sched_debug=False, policy=None, placement=None, proposals=0, background=False):
    b7_profile.watched()
    b7_profile.check(data)
    if mtp and 'qwen38' not in data['files']:
        raise RuntimeError('need a verified Qwen3.8 model for MTP')
    if policy and 'qwen4' not in data['files']:
        raise RuntimeError('need both verified Qwen4 shards for B3')
    if proposals and (proposals not in (2,3) or mtp or placement or policy or root==SHIPPED or
                      data['files']!={name:h for name,_,h in parity.FILES['qwen4']}):
        raise RuntimeError('need a checked private Qwen4 verifier')
    with services(row, root, enabled, floor, budget, slot_dir=slot_dir, mtp=mtp, branch=branch,
                  no_texts=no_texts, sched_debug=sched_debug, policy=policy,
                  placement=placement, proposals=proposals, background=background) as (proc, _):
        yield proc
    b7_profile.check(data)


@contextlib.contextmanager
def services(row, root, enabled, floor=512, budget=bench.BUDGET_US, *, preview=False, slot_dir=None, mtp=False,
             branch=False, no_texts=False, sched_debug=False, policy=None, placement=None, proposals=0,
             background=False):
    """The measured startup path, also used by a3i-preview without lab telemetry."""
    b7_queue.lab_free()
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(('127.0.0.1', gate2.GOVERNOR_PORT))
    if any(k.startswith('A3I_B3_') for k in os.environ):
        raise RuntimeError('unset inherited B3 overrides')
    if policy:
        compatible = Path('/sys/firmware/devicetree/base/compatible').read_bytes().split(b'\0')
        if (policy not in POLICIES.get(root, ()) or b'apple,t6001' not in compatible
                or os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') < 60 * 2**30):
            raise RuntimeError('B3 requires the private build and M1 Max with 64 GB')
    if branch and (root not in (AGENT, CONTINUITY, SHIPPED) or not slot_dir):
        raise RuntimeError('secondary slots need a compatible build and private disk cache')
    gate1.CTL.unlink(missing_ok=True)
    if preview:
        # The governor restores this pattern on stop, before the router exits.
        gate1.CTL.touch(mode=0o600)
        gate1.pace_set(budget, 0, gate1.PACE_HEAVY_GRAPHS)
    with tempfile.TemporaryDirectory(prefix='a3i-b7-', dir=gate1.CTL.parent) as tmp:
        slots = (slot_dir or Path(tmp)) / 'slots'
        slots.mkdir(mode=0o700, parents=True, exist_ok=True)
        st = slots.stat()
        if slots.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise RuntimeError(f'need a private slot directory owned by this user: {slots}')
        preset = Path(tmp) / 'models.ini'
        # The lab controls the draft per arm after checking the full weights in begin().
        subprocess.run([PRESETS, parity.MODELS_DIR, preset],
                       env=dict(os.environ, A3I_HYBRID_MIN_GB='12', A3I_MTP='0', A3I_QWEN4_SHORT='0'), check=True)
        if mtp:
            native_head(preset)
        if placement or proposals:
            if proposals:
                model = bench.router_name('qwen4')
                options = f'spec-type = draft-mtp\nspec-draft-n-max = {proposals}\n'
                row['proposals'] = proposals
            else:
                model, cores = placement
                mask = sum(1 << i for i in cores)
                options = f'cpu-mask = {mask:#x}\ncpu-strict = 1\n'
            section = f'[{model}]\n'
            text = preset.read_text()
            if preview or text.count(section) != 1 or section + 'ngl = 0\n' not in text:
                raise ValueError('need a single lab-only hybrid section')
            preset.write_text(text.replace(section, section + options))
        shared = dict(os.environ, A3I_EVENTS=str(Path(tmp) / 'events'))
        shared.pop('A3I_DENSE_SHORT', None)
        shared.pop('A3I_QWEN4_SHORT', None)
        shared.pop('A3I_SLOT_BRANCH', None)
        cfg = dict(bench.LOW, GGML_OP_OFFLOAD_MIN_BATCH=str(floor), GGML_VK_PACE_CTL=str(gate1.CTL),
                   GGML_VK_PACE_BUDGET_US=str(budget), GGML_VK_PACE_HEAVY_GRAPHS='1', LD_LIBRARY_PATH=str(root / 'bin'))
        if enabled:
            cfg['A3I_DENSE_SHORT'] = '1'
        if policy and policy != 'control':
            cfg.update(A3I_B3_FILE=str(run.MODELS['qwen4']), A3I_B3_POLICY=policy)
        if branch:
            cfg['A3I_SLOT_BRANCH'] = '1'
        cmd = [str(root / 'bin/llama-server'), '--models-dir', str(parity.MODELS_DIR), '--models-preset', str(preset),
               '--models-max', '1', '-c', str(bench.CTX), '--parallel', '1', '--flash-attn', 'on', '--fit', 'off',
               '--slot-save-path', str(slots), '--host', '127.0.0.1', '--port', str(run.PORT)]
        if sched_debug:
            cfg['GGML_SCHED_DEBUG'] = '2'
            cmd.extend(['-lv', '5'])
        elif not preview:
            cmd.extend(['-lv', '4'])
        if background:
            if preview or not proposals or root==SHIPPED:
                raise ValueError('lower weight is only for private verification diagnostics')
            # Only the private router and the worker it starts. No changes
            # by PID, to the governor, or to the foreground session.
            cmd=['nice','-n','10',*cmd]
        proxy = [str(gate2.GOVERNOR), '--listen', f'127.0.0.1:{gate2.GOVERNOR_PORT}', '--upstream', gate1.URL,
                 '--ctl', str(gate1.CTL), '--slot-dir', str(slots), '--slot-cache-gb', '8' if slot_dir else '0',
                 '--budget-us', str(budget)]
        if not preview or policy:
            proxy.extend(['--idle-s', '0'])
        if no_texts:
            proxy.append('--no-texts')
        row.update(router=cmd, proxy=proxy, env=cfg, preset=preset.read_text(), mtp=mtp, workers=[])
        path = run.RES / (row['name'] + '-router.log')
        if not preview:
            progress.server(path)
        with service(cmd, {**shared, **cfg}, path, gate1.URL + '/health', preview) as proc, \
                activity.follow(path), \
                service(proxy, shared, run.RES / (row['name'] + '-governor.log'), GOV + '/a3i/status', preview) as governor:
            yield proc, governor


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


def worker_pid(router_pid):
    pid, = subprocess.check_output(['pgrep', '-P', str(router_pid), '-x', 'llama-server'], text=True).split()
    return int(pid)


def load(data, row, router_pid, key, expected, url=GOV):
    b7_profile.watched()
    b7_profile.check(data)
    name = bench.router_name(key)
    progress.note(f"{row['name']} · loading {name} through {url}")
    started = time.monotonic()
    run.http_json(url + '/models/load?autoload=false', dict(model=name), timeout=180)
    state = model_state(url, name, 'loaded')
    elapsed = time.monotonic() - started
    pid = worker_pid(router_pid)
    wanted = {FLOOR, 'GGML_VK_PACE_CTL', 'GGML_VK_QUEUE_PRIORITY_LOW', 'A3I_DENSE_SHORT', 'A3I_SLOT_BRANCH',
              'LD_LIBRARY_PATH', 'A3I_B3_HOST_POOL', 'A3I_B3_PANEL', 'A3I_B3_LOCAL'}
    env = {k: v for item in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
           for k, _, v in [item.decode(errors='replace').partition('=')] if k in wanted}
    worker = dict(model=name, pid=pid, load_s=elapsed, args=state['args'], env=env, mapped=run.mapped(pid, LIBS),
                  mem_available_gb=bench.mem_available_gb())
    row['workers'].append(worker)
    print(time.strftime('%T'), row['name'], key, 'floor', env.get(FLOOR), 'loaded in', round(elapsed, 2), 's', flush=True)
    args = state['args']
    if row.get('mtp') and key == 'qwen38':
        if (args[args.index('--spec-type')+1] != 'draft-mtp' or args[args.index('--spec-draft-n-max')+1] != '3'
                or args[args.index('--model')+1] != str(run.MODELS[key])):
            raise RuntimeError('expected embedded Qwen3.8 MTP, three proposals')
    elif row.get('proposals') and key == 'qwen4':
        if (args[args.index('--spec-type')+1] != 'draft-mtp' or args[args.index('--spec-draft-n-max')+1] != str(row['proposals'])
                or args[args.index('--model')+1] != str(run.MODELS[key]) or '--model-draft' in args):
            raise RuntimeError('expected the selected embedded Qwen4 proposal count')
    elif '--spec-type' in args or '--spec-draft-n-max' in args:
        raise RuntimeError('unexpected draft on control worker')
    if env.get(FLOOR) != str(expected) or any(env.get(k) != row['env'].get(k) for k in
            ('GGML_VK_PACE_CTL', 'GGML_VK_QUEUE_PRIORITY_LOW', 'A3I_SLOT_BRANCH')):
        raise RuntimeError(f'unexpected worker configuration: {env}')
    if 'A3I_B3_POLICY' in row['env']:
        selected = key == 'qwen4' and row['env'][FLOOR] == '512'
        host = selected and row['env']['A3I_B3_POLICY'] == 'host'
        panel = selected and row['env']['A3I_B3_POLICY'] in ('panel', 'local')
        local = selected and row['env']['A3I_B3_POLICY'] == 'local'
        if ((env.get('A3I_B3_HOST_POOL') == '1') != host or (env.get('A3I_B3_PANEL') == '1') != panel or
                (env.get('A3I_B3_LOCAL') == '1') != local or
                (selected and args[args.index('--model')+1] != str(run.MODELS[key]))):
            raise RuntimeError('wrong B3 selection')
    lib = Path(row['env']['LD_LIBRARY_PATH']) / 'libggml-vulkan.so'
    if (worker['mapped'].get(str(lib)) != run.sha256(lib) or not all(worker['mapped'].values())
            or '/usr/lib64/libvulkan_asahi.so' not in worker['mapped']):
        raise RuntimeError(f'unexpected worker libraries: {worker["mapped"]}')
    b7_profile.check(data)
    return pid


def unload(data, key, pid, url=GOV, *, save=False):
    name = bench.router_name(key)
    # The model may vanish from the live list before the worker frees its buffers.
    fd = os.pidfd_open(pid)
    try:
        # Never save a benchmark over the user's conversation.
        path = '/models/unload' if save and url == GOV else '/models/unload?autoload=false'
        run.http_json(url + path, dict(model=name), timeout=60)
        if not select.select([fd], [], [], 60)[0]:
            raise RuntimeError(f'{name}: worker still alive after unload')
    finally:
        os.close(fd)
    model_state(url, name, 'unloaded')
    b7_profile.check(data)


def selection(label, root):
    data = begin(label, ['qwen38', 'small', 'mid', 'qwen4'], 0, root)
    target = 'qwen4' if root == B3 else 'qwen38'
    data['model_name'] = target
    for name, enabled, floor, models in [('enabled', True, 512, ['qwen4', 'small', 'mid', 'qwen38']),
                                         ('disabled', False, 512, [target]), ('custom', True, 256, [target])]:
        def check(row):
            policy = 'gpu' if root == B3 and enabled else None
            with router(data, row, root, enabled, floor, mtp=(root in (AGENT, B3) and name == 'enabled'), policy=policy) as proc:
                for model in models:
                    expected = floor
                    if name == 'enabled':
                        if model == 'qwen38':
                            expected = 64
                        elif model == 'qwen4' and root == B3:
                            expected = 128
                    pid = load(data, row, proc.pid, model, expected)
                    unload(data, model, pid)
        b7_profile.capture(data, name, 'selection', check)
    progress.note('Worker selection, switch, custom threshold and rollback checked.')


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[2:] not in ([], ['--preview'], ['--agent'], ['--b3']) or not re.fullmatch(r'\w[\w-]*', sys.argv[1]):
        sys.exit(__doc__)
    selection(sys.argv[1], BUILDS[sys.argv[2][2:]] if sys.argv[2:] else DENSE)
