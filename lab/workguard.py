"""Session admission, bounded cancellation, live evidence and hardware stop for §15.

No access to installed model text or management. The approved session started
empty: if that changes, yield, don't try to unload or restore someone else's
worker. Check the installed governor and renderer between runs and while busy.
"""
import contextlib
import json
import os
from pathlib import Path
import signal
import threading
import time

import b7_profile
import b7_router as svc
import bench
import console
import gate0
import gate1
import gate2
import parity
import progress
import run
import witness
from workplan import MODELS

OUT = run.LAB / 'results/work'
URL = f'http://127.0.0.1:{console.PORT}'
BALANCED = (2, 3, 4, 6, 8, 9)


def placement():
    for cpu, group in ((2, '2-5'), (6, '6-9')):
        path = Path(f'/sys/devices/system/cpu/cpu{cpu}/cache/index2/shared_cpu_list')
        if path.read_text().strip() != group or not set(BALANCED).issubset(os.sched_getaffinity(0)):
            raise RuntimeError('need the two verified Firestorm clusters')
    return BALANCED


def pinned(pid):
    masks = []
    for task in Path(f'/proc/{pid}/task').iterdir():
        try:
            mask = os.sched_getaffinity(int(task.name))
        except ProcessLookupError:
            continue
        if len(mask)==1:
            masks.append(dict(tid=int(task.name),cpu=next(iter(mask))))
    if not set(BALANCED).issubset(item['cpu'] for item in masks):
        raise RuntimeError(f'not all six decode workers pinned: {masks}')
    return masks


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False) + '\n')
    tmp.replace(path)


def installed():
    # since=MAX gives the counters and active list without personal history.
    state = run.http_json(bench.INSTALLED + '/a3i/requests?since=18446744073709551615', timeout=3)
    models = run.http_json(bench.INSTALLED + '/v1/models', timeout=3)['data']
    if state['active'] or any(m['status']['value'] != 'unloaded' for m in models):
        raise witness.Stop('installed inference or model selection; yielding the private lab')
    return dict(instance=state['instance'], last=state['last'], loaded=0, active=0)


def dashboard(session):
    view = run.http_json(URL + '/watch', timeout=3)
    if view['session'] != session or view['seen_s'] is None or view['seen_s'] > 25:
        raise witness.Stop('no current viewer for this laboratory session')


def memory():
    with open('/proc/meminfo') as f:
        m = {k[:-1]: int(v) for k, v, *_ in map(str.split, f)}
    return dict(available_gib=round(m['MemAvailable'] / 2**20, 2),
                swap_mib=round((m['SwapTotal'] - m['SwapFree']) / 1024, 1))


def identity(key):
    out = {}
    for name, _, _ in parity.FILES[key]:
        st = (parity.MODELS_DIR / name).stat()
        out[name] = [st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns]
    return out


def files(t, key, verify=False):
    parity.register(key)
    if MODELS[key] != bench.router_name(key):
        raise ValueError('model alias not permitted')
    root = parity.MODELS_DIR / MODELS[key]
    before = identity(key)
    if {str(p.relative_to(parity.MODELS_DIR)) for p in root.glob('*.gguf')} != set(before):
        raise ValueError('unexpected model directory contents')
    path = t.root.parent / (key + '-verified.json')
    if verify:
        checked = dict(files=parity.check_files(key), stat=before)
        if identity(key) != before:
            raise ValueError('model file changed during verification')
        save(path, checked)
    else:
        checked = json.loads(path.read_text())
        if before != checked['stat'] or checked['files'] != {n: h for n, _, h in parity.FILES[key]}:
            raise ValueError('verify changed model files before using them')
    return checked['files']


def safety(t, facts):
    prior = t.root.parent / 'safety.json'
    if not prior.exists():
        save(prior, dict(boot=facts['boot'], gpu_timeouts=facts['gpu_timeouts']))
    return b7_profile.check(json.loads(prior.read_text()))


class Guard:
    def __init__(self, trial):
        self.t = trial
        self.finished = threading.Event()
        self.error = None
        self.pid = None
        self.monitor = None
        self.data = {}
        self.start = time.monotonic()
        self.other = bench.busy_seconds()
        self.cpu = 0
        self.reaped_cpu = 0
        self.observed = []
        self.last = 0
        self.since = None
        self.monitoring = False
        self.blocked = False
        self.results = OUT / trial.session / trial.id
        self.results.mkdir(parents=True, mode=0o700)

    def enter(self):
        t = self.t
        dashboard(t.session)
        b7_profile.watched()
        if any(k in os.environ for k in ('A3I_DENSE_SHORT', 'A3I_SLOT_BRANCH', 'LD_PRELOAD')):
            raise witness.Stop('lab environment overrides present')
        self.owner = installed()
        m = memory()
        if m['available_gib'] < 45:
            raise witness.Stop(f'insufficient memory before load: {m}')
        svc.b7_queue.lab_free()
        # Don't unlink another lab's control file, even if it has no TCP listener.
        gate1.CTL = Path(os.environ['XDG_RUNTIME_DIR']) / ('a3i-work-' + t.session + '-pace')
        if gate1.CTL.exists():
            raise witness.Stop(f'private control file still present: {gate1.CTL.name}')
        self.data.update(b7_profile.preflight(0))
        del self.data['runs']
        self.data.update(before=m, installed=self.owner, start=time.strftime('%FT%T%z'),
                         session=t.session, run=t.id, meta=t.meta, requests=self.observed,
                         governor=run.sha256(gate2.GOVERNOR), presets=run.sha256(svc.PRESETS))
        safety(t, self.data)
        run.RES = t.root
        self.monitor = threading.Thread(target=self.watch, daemon=True)
        self.monitor.start()

    def check(self):
        if self.error:
            raise self.error
        self.t.check()

    def interrupt(self, signum, frame):
        if self.blocked and self.error:
            raise self.error

    @contextlib.contextmanager
    def blocking(self):
        # Interrupt only a long read, never acquisition, teardown or an evidence write.
        self.blocked = True
        try:
            self.check()
            yield
        finally:
            self.blocked = False

    def watch(self):
        next_health = next_sample = 0
        try:
            while not self.finished.wait(.35):
                self.t.check(owner_only=not self.blocked)
                now = time.monotonic()
                if installed() != self.owner:
                    raise witness.Stop('installed activity changed; yielding the lab')
                if now >= next_health:
                    dashboard(self.t.session)
                    safety(self.t, self.data)
                    next_health = now + 5
                if now >= next_sample:
                    self.sample()
                    next_sample = now + .95
        except Exception as e:
            self.error = e
            if self.blocked:
                os.kill(os.getpid(), signal.SIGUSR1)

    def sample(self):
        m = memory()
        if m['available_gib'] < 5:
            raise witness.Stop('less than 5 GiB available; draining the lab')
        values = {'free': m['available_gib']}
        if run.POWER.samples:
            power = run.POWER.samples[-1][1].get(bench.SYSTEM_W)
            values['watts'] = round(power, 2) if power is not None else None
        if self.monitoring:
            pid = self.pid
            if pid:
                try:
                    values['rss'] = run.rss_gb(pid)
                    self.cpu = run.cpu_seconds(pid)
                except ProcessLookupError:
                    if self.monitoring:
                        raise
            gears = run.GEARS
            if gears and gears.windows:
                values['fps'] = gears.windows[-1][2]
                values['worst'] = min(x[2] for x in gears.windows)
            snap = self.requests()
            if snap['active']:
                current, = snap['active']
                values['active'] = current
                if current.get('input') is not None:
                    values.update(context=current['input'] + (current.get('generated') or 0), cached=current.get('reused'),
                                  tokens=current.get('generated'), rateLabel='Reading' if current.get('phase')=='reading'
                                  else 'Generating', rate=None, cost=None)
                if current.get('generated') and current.get('first_ms') is not None:
                    elapsed = current['wall_ms'] - current['first_ms']
                    if elapsed > 1500:
                        values.update(rate=current['generated'] * 1000 / elapsed, cost=elapsed / current['generated'],
                                      rateLabel='Live estimate since first output')
            values['cache'] = {k: snap.get(k, []) for k in ('memory', 'events')}
        if not self.t.metrics.get('summarized'):
            self.t.update(**values)
        self.data['min_available_gib'] = min(self.data.get('min_available_gib', 100), m['available_gib'])
        self.data['peak_swap_mib'] = max(self.data.get('peak_swap_mib', 0), m['swap_mib'])
        if values.get('rss'):
            self.data['peak_rss_gib'] = max(self.data.get('peak_rss_gib', 0), values['rss'])

    def requests(self):
        return run.http_json(f'{svc.GOV}/a3i/requests?since={self.last}', timeout=4)

    def record(self, begin, end, key, name, **detail):
        snap = self.requests()
        completed, = snap['requests']
        if completed['model'] != MODELS[key] or completed['id'] != self.last + 1 or snap['active']:
            raise RuntimeError('wrong or overlapping private governor request')
        self.last = completed['id']
        t = completed['timings']
        if not t or not t.get('predicted_n'):
            raise RuntimeError('missing timings')
        n = t['predicted_n']
        drafted,accepted=t.get('draft_n',0),t.get('draft_n_accepted',0)
        if (not 0<=accepted<=min(n,drafted) or
                (n>1 and bool(drafted)!=bool(self.t.meta.get('proposals')))):
            raise RuntimeError('unexpected or inconsistent draft counts')
        ms = t['predicted_ms']
        split = end - ms / 1000
        start = split - t['prompt_ms'] / 1000
        row = dict(name=name, observed=completed, span=[begin, end], cost_ms=ms/n,
                   rate=n*1000/ms if ms else None, **detail)
        self.observed.append(row)
        if self.t.meta.get('balanced') and 'pinned' not in self.data:
            self.data['pinned']=pinned(self.pid)
        self.frames(row, start, split, end)
        progress.timed(t)
        progress.step()
        self.t.update(active=None, latest=completed, context=t['cache_n']+t['prompt_n']+n, cached=t['cache_n'],
                      rate=row['rate'], cost=row['cost_ms'], rateLabel='Last request', tokens=n,
                      late=row['read'].get('chrome', {}).get('late_pct'))
        speed = f"{row['rate']:.2f} tok/s · {ms/n:.2f} ms/token" if ms else 'no decode interval'
        draft = f' · {accepted}/{drafted} proposed tokens accepted' if drafted else ''
        self.t.emit('request', f"#{self.last}: {t['cache_n']} reused + {t['prompt_n']} read ({t['prompt_ms']/1000:.2f} s) · "
                    f"{n} delivered in {ms/1000:.2f} s · {speed}{draft}")
        return row

    @staticmethod
    def frames(row, start, split, end):
        for phase, a, b in [('read', start, split), ('generation', split, end)]:
            row[phase] = dict(span=[a,b], fps=run.GEARS.within(a,b), power=run.POWER.within(a,b),
                              **gate0.window_stats(a,b))

    def summarize(self):
        if not self.observed:
            return
        for r in self.observed:
            a, split = r['read']['span']
            self.frames(r, a, split, r['span'][1])
        rows = [r['observed']['timings'] for r in self.observed]
        n = sum(t['predicted_n'] for t in rows)
        ms = sum(t['predicted_ms'] for t in rows)
        fps = run.GEARS.within(self.since, self.end)
        self.data['gears'] = run.GEARS.windows
        stats = dict(rate=n*1000/ms if ms else None, cost=ms/n, tokens=n, worst=min(fps, default=None),
                     read=sum(t['prompt_n'] for t in rows), reused=sum(t['cache_n'] for t in rows),
                     generation_s=ms/1000, prompt_s=sum(t['prompt_ms'] for t in rows)/1000,
                     depth=max(t['prompt_n']+t['cache_n']+t['predicted_n'] for t in rows))
        self.data['aggregate'] = stats
        power = run.POWER.within(self.since, self.end)
        self.data['work_power'] = power
        self.t.update(**stats, rateLabel='All completed requests', active=None,
                      rss=self.data.get('peak_rss_gib'), free=self.data.get('min_available_gib'),
                      watts=power.get(bench.SYSTEM_W), summarized=True)

    @contextlib.contextmanager
    def worker(self, key, root=svc.SHIPPED, scroll=False, slot_dir=None):
        t = self.t
        self.check()
        self.data['files'] = files(t, key)
        proposals=t.meta.get('proposals',0)
        if proposals and (key!='qwen4' or root==svc.SHIPPED or t.meta.get('balanced')):
            raise RuntimeError('need the isolated Qwen4 verification build')
        if root != svc.SHIPPED:
            manifest = json.loads((root/'build.json').read_text())
            self.data['overlay'] = manifest
            verifier=manifest.get('verifier')
            policy=manifest.get('policy')
            if (verifier['proposals'] if verifier else 0)!=proposals:
                raise RuntimeError('private target and requested proposal count do not agree')
            cpu_build=verifier['cpu_build'] if proposals else root.name
            checks = [cpu_build+'-cpu-check.json']
            if proposals:
                checks.append(cpu_build+'-qwen4-greedy.json')
                if 'work-head.patch' in verifier['patch']:
                    head=json.loads((t.root.parent/(cpu_build+'-head.json')).read_text())
                    if (head['backend']!=manifest['cpu'] or head['matches']!=496640
                            or head['header']!=verifier['headers']['work-head.h']):
                        raise RuntimeError('check masked draft scores on this CPU module first')
                    self.data['head']=head
                suffix='-rollback3.json' if proposals==3 else '-rollback.json'
                rollback=json.loads((t.root.parent/(cpu_build+suffix)).read_text())
                if rollback['backend']!=manifest['cpu']:
                    raise RuntimeError('need the matching proposal rollback check')
                self.data['rollback']=rollback
                edge=json.loads((t.root.parent/(cpu_build+'-boundary.json')).read_text())
                if edge['backend']!=manifest['cpu'] or edge['greedy']!=rollback['greedy']:
                    raise RuntimeError('need matching serial scores across the KV padding boundary')
                self.data['boundary']=edge
            if t.meta['mode'] not in ('qualify','profile'):
                checks.append(t.meta['arm']+'-'+key+'-greedy.json')
            for check in checks:
                proof = json.loads((t.root.parent/check).read_text())
                if proof['backend'] != manifest['cpu'] or not proof['matches']:
                    raise RuntimeError('check this CPU module first: '+check)
                if proposals and check.startswith(t.meta['arm']+'-'):
                    if proof.get('target')!=verifier['sha256'] or proof.get('policy')!=(policy or {}).get('sha256'):
                        raise RuntimeError('recheck greedy IDs on the actual private target and policy')
            tracing='work-trace.patch' in manifest['patch']
            tally='work-tally.patch' in manifest['patch']
            profiling=t.meta['mode']=='profile'
            if tally:
                if (tracing or (not profiling and t.meta['mode']!='qualify')
                        or profiling!=bool(proposals) or profiling!=bool(os.environ.get('A3I_WORK_TALLY'))):
                    raise RuntimeError('cycle observer requires a separate verification profile')
            elif tracing!=profiling or (tracing and proposals):
                raise RuntimeError('single-token traces are for no-draft profiling only')
        self.data['foreground'] = 'Tern dashboards, gears' + (', Chrome scroll' if scroll else '')
        row = self.data['services'] = dict(name='private')
        t.update(action='Starting the private router and governor')
        selected = (MODELS[key], placement()) if t.meta.get('balanced') else None
        background=t.meta.get('background',False)
        if background and t.meta['mode']!='desktop':
            raise ValueError('lower weight requires a separate desktop diagnostic')
        with svc.router(self.data, row, root, False, placement=selected, proposals=proposals,
                        slot_dir=slot_dir,background=background) as proc:
            self.router_pid=proc.pid
            self.check()
            self.data['catalog'] = [m['id'] for m in run.http_json(svc.GOV + '/v1/models', timeout=3)['data']]
            if self.data['catalog'].count(MODELS[key]) != 1:
                raise RuntimeError('missing unique private router ID')
            t.update(action='Loading ' + MODELS[key])
            with self.blocking():
                self.pid = svc.load(self.data, row, proc.pid, key, 512)
            info, = row['workers']
            args = info['args']
            expected = {'--model': str(run.MODELS[key]), '--ctx-size': '65536', '--n-gpu-layers': '0',
                        '--threads': '6', '--threads-batch': '4', '--batch-size': '4096', '--ubatch-size': '4096'}
            if selected:
                expected.update({'--cpu-mask':hex(sum(1 << c for c in selected[1])),'--cpu-strict':'1'})
            info['actual'] = {k: args[args.index(k)+1] for k in expected if k in args}
            if info['actual'] != expected:
                raise RuntimeError(f"not the expected hybrid worker: {info['actual']}")
            log = t.root / 'private-router.log'
            if 'queue global priority LOW' not in log.read_text(errors='replace'):
                raise RuntimeError('LOW queue not observed')
            cpu, = [Path(path) for path in info['mapped'] if 'libggml-cpu-' in path]
            if (cpu.name != 'libggml-cpu-armv8.2_2.so' or
                    info['mapped'][str(cpu)] != run.sha256(root / 'bin' / cpu.name)):
                raise RuntimeError('wrong mapped CPU backend')
            if root != svc.SHIPPED:
                if (info['mapped'][str(cpu)] != manifest['cpu'] or
                        manifest['shipped_cpu'] != run.sha256(svc.SHIPPED/'bin'/cpu.name)):
                    raise RuntimeError('worker CPU hash differs from proof')
                verified={cpu}
                for change in (verifier,policy):
                    if not change:
                        continue
                    target=root/'bin'/change['library']
                    if (info['mapped'].get(str(target))!=change['sha256'] or
                            run.sha256(svc.SHIPPED/'bin'/target.name)!=change['shipped']):
                        raise RuntimeError('private library differs from proof: '+target.name)
                    verified.add(target)
                for filename, value in info['mapped'].items():
                    path = Path(filename)
                    if path not in verified and path.is_relative_to(root) and run.sha256(svc.SHIPPED/'bin'/path.name) != value:
                        raise RuntimeError('unexpected library changed: '+path.name)
            t.update(load=info['load_s'], action='Worker verified; starting frame observation')
            draft=f'{proposals} embedded proposals' if proposals else 'no draft'
            t.emit('check', f"{MODELS[key]} · {bench.CTX:,} · CPU 6/4 · GPU floor 512 · LOW · {draft} · {info['load_s']:.2f} s load",
                   title='Private worker on 18733 via 18735', **{'pass': True})
            if scroll:
                gate0.serve()
            with gate1.desktop('scroll' if scroll else None):
                self.since = time.monotonic()
                self.monitoring = True
                try:
                    self.check()
                    yield self.pid
                    self.check()
                finally:
                    self.monitoring = False
                    self.end = t.done or time.monotonic()
                    if self.pid:
                        self.cpu = run.cpu_seconds(self.pid)
                    self.summarize()
            self.check()
            svc.unload(self.data, key, self.pid)
            self.pid = None

    def save_reload(self, key):
        """Save through the same private governor, wait for the old PID,
        then verify the new worker before requesting its first reply."""
        self.check()
        row=self.data['services']
        before,=row['workers']
        if self.t.meta['mode']!='cache' or before['pid']!=self.pid:
            raise RuntimeError('not a private slot continuity check')
        self.t.update(action='Saving only the private lab slot and unloading its worker')
        self.monitoring=False
        old,self.pid=self.pid,None
        self.reaped_cpu=run.cpu_seconds(old)
        self.cpu=0
        start=time.monotonic()
        with self.blocking():
            svc.unload(self.data,key,old,save=True)
        self.data['eject_s']=time.monotonic()-start
        self.data['saved']=run.http_json(svc.GOV+'/a3i/status',timeout=5)['slot_cache']
        self.check()
        self.t.update(action='Reloading the private worker and verifying every mapped library')
        with self.blocking():
            self.pid=svc.load(self.data,row,self.router_pid,key,512)
        after=row['workers'][-1]
        if (self.pid==old or before['mapped']!=after['mapped'] or before['env']!=after['env']
                or any(after['args'][after['args'].index(k)+1]!=v for k,v in before['actual'].items())):
            raise RuntimeError('worker configuration changed across the return')
        self.monitoring=True

    def close(self):
        self.finished.set()
        if self.monitor:
            self.monitor.join(timeout=10)
        if 'boot' in self.data:
            self.data['after'] = memory()
            self.data['end_boot'] = run.boot_state()
            self.data['end_timeouts'] = bench.gpu_timeouts()
            end = time.monotonic()
            self.data.update(end=time.strftime('%FT%T%z'), power_mean=run.POWER.within(self.start, end),
                             other_cpu_cores=round((bench.busy_seconds()-self.other-self.cpu-self.reaped_cpu)/(end-self.start), 2))
            if gate1.CTL.name == 'a3i-work-' + self.t.session + '-pace':
                gate1.CTL.unlink(missing_ok=True)
            safety(self.t, self.data)


@contextlib.contextmanager
def action(session, label, hardware=True, **meta):
    os.umask(0o077)
    t = witness.Trial(session, label, **meta)
    guard = Guard(t)
    state = 'blocked'
    def interrupt(signum, frame):
        raise witness.Stop('lab runner interrupted by ' + signal.Signals(signum).name)
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    signal.signal(signal.SIGUSR1, guard.interrupt)
    try:
        if hardware:
            guard.enter()
        yield guard
        guard.check()
        state = guard.data.get('verdict', 'passed')
    except BaseException as e:
        if isinstance(e, witness.Limit):
            state = 'timeout'
        if isinstance(e, witness.Stop):
            state = 'stopped'
        guard.data['error'] = f'{type(e).__name__}: {e}'
        if t.volume < 47 << 20:
            t.emit('stop' if state == 'stopped' else 'error', guard.data['error'])
        raise
    finally:
        try:
            if hardware:
                guard.close()
        except BaseException as e:
            state = 'blocked'
            guard.data['drain_error'] = str(e)
            raise
        finally:
            state = t.finish(state, action='Drained')
            guard.data.update(state=state, label=t.id, meta=t.meta)
            save(guard.results / 'result.json', guard.data)
            print(time.strftime('%T'), t.id, state, flush=True)
