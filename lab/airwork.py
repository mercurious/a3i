#!/usr/bin/env python3
"""L6 on the 8 GB Air (DOSSIER.md section 17.3): does any of it finish real work?

    atwork.py SESSION LABEL gemma witness|devops|coding --arm A|B
                                       one Pi trial in the lab's box; this module is its guard here
    airwork.py aside SESSION A|B       Aside: workloads/aside/questions.json, each question asked of an
                                       unloaded model; results/air/l6/SESSION/aside-ARM.json
    airwork.py interview SESSION LABEL...
                                       §16.1 step 3: each run's record (brief, verdict, tool calls, final
                                       reply) given to the installed setup (arm A) from an unloaded model,
                                       which is asked what got in its way; the prompt and answer stay
                                       private, results/air/l6/SESSION/interview.json has the timings

The Max's guard (workguard.py) wants a browser console, 45 GiB and the hybrid worker. This one is
the Air's: comeback.py's private router and governor (18733, 18735) with the preset `a3i-presets`
writes for this machine (`c = 32768`, `lazy-mode = on`), the governor's slot cache off as installed
here, a fresh load a trial. Arm B appends Gemma's assistant head to the preset (workplan.AIR_ARMS).
Every request: tokens read and reused, drafts, es2gears windows reading and generating, the GPU's
clock, power and die (`gpu_stats`), the least MemAvailable and most Unevictable, swap.

Stops, a budget of 0 written first (deep.Watch): MemAvailable plus free swap under 1,024 MiB, a new
OOM kill, GPU halt or suspend, the installed router taking a model (the owner's work comes first),
and a trial over its limit (30 minutes for Harbor and Relay). A stopped trial keeps its files and is
not retried. Server logs carry the conversation: they stay in the private trial directory
(results/.progress-work/), with Pi's events and the work; only counts, timings and verdicts go under
results/air/l6/. No browser: watch with `progress.py dash`.
"""
import contextlib
import http.client
import json
import os
import pathlib
import re
import signal
import socket
import sys
import tempfile
import threading
import time

import comeback  # and with it air, which sets run, gate1 and gate2 for this machine
import deep
import gate1
import lazy
import progress
import run
import witness
import workplan

OUT = run.LAB / 'results/air/l6'
ASIDE = run.LAB / 'workloads/aside'
MODEL = workplan.AIR['gemma']
HEAD = run.MODELS['small'].parent / workplan.ASSISTANT
CACHE = pathlib.Path(os.environ.get('XDG_CACHE_HOME') or pathlib.Path.home() / '.cache')
ASIDE_BAR_S = 30.0
ASIDE_CUT_S = 90.0  # an answer still going past three times the bar is ended there
ASIDE_TOKENS = 1024


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False) + '\n')
    tmp.replace(path)


def admit():
    """What must hold before a lab server starts on this machine."""
    held = comeback.installed_holds()
    if held:
        raise witness.Stop(f'the installed router holds {held}; not started')
    leaked = [k for k in os.environ if k.startswith(('PI_', 'OMP_')) or k in ('A3I_DENSE_SHORT', 'LD_PRELOAD')]
    if leaked:
        raise witness.Stop(f'strip {leaked} from the environment first')


def die_c():
    stats = run.GpuStats.open()
    return stats.read()['temp_mc'] / 1e3 if stats else None


def preset_sections(arm):
    if not workplan.AIR_ARMS[arm]['head']:
        return ''
    if run.sha256(HEAD) != workplan.ASSISTANT_SHA256:
        raise RuntimeError(f'{HEAD.name} is not the file L2 measured')
    return f'[{MODEL}]\n' + workplan.HEAD.format(HEAD)


def check_worker(pid, arm, log):
    """The worker the router started is the arm's: its arguments and the loader's own lines."""
    argv = pathlib.Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')[:-1]
    args = [a.decode() for a in argv]
    value = lambda k: args[args.index(k) + 1] if k in args else None
    actual = {k: value(k) for k in ('--ctx-size', '--lazy-mode', '--n-gpu-layers', '--spec-type', '--spec-draft-n-max')}
    # the router hands the preset's spec-draft-model on under another of its names
    actual['--spec-draft-model'] = value('--spec-draft-model') or value('--model-draft') or value('-md')
    expected = {'--ctx-size': str(workplan.AIR_CTX), '--lazy-mode': 'on', '--n-gpu-layers': '-1',
                '--spec-type': None, '--spec-draft-n-max': None, '--spec-draft-model': None}
    if workplan.AIR_ARMS[arm]['head']:
        expected.update({'--spec-type': 'draft-mtp', '--spec-draft-n-max': '3', '--spec-draft-model': str(HEAD)})
    if actual != expected:
        raise RuntimeError(f'not the arm {arm} worker: {actual}')
    text = pathlib.Path(log).read_text(errors='replace')
    needed = ['queue global priority LOW', 'lazy read enabled']
    if workplan.AIR_ARMS[arm]['head']:
        needed += [f"loading draft model '{HEAD}'", 'gemma4-assistant']
    missing = [n for n in needed if n not in text]
    if missing:
        raise RuntimeError(f'not in the router log: {missing}')
    return actual


def row_for(t0, split, t1, timings, watch):
    """What the machine did over one request."""
    return {'fps': {'reading': run.GEARS.within(t0, split), 'generating': run.GEARS.within(split, t1)},
            'power': {'reading': run.POWER.within(t0, split), 'generating': run.POWER.within(split, t1)},
            'extremes': watch.take(), 'system': lazy.system(), 'die_c_after': die_c()}


class Guard:
    """workguard.Guard's part that atwork.py and workbridge.py use, for this machine."""

    def __init__(self, trial):
        self.t = trial
        self.arm = trial.meta['arm']
        self.data = {}
        self.error = None
        self.observed = []
        self.last = 0
        self.watch = None
        self.since = self.end = None
        self.finished = threading.Event()
        self.results = OUT / trial.session / trial.id
        self.results.mkdir(parents=True, mode=0o700)

    def enter(self):
        admit()
        self.boot = run.boot_state()
        run.RES = self.t.root  # private: the server's log carries the conversation
        gate1.CTL = pathlib.Path(os.environ['XDG_RUNTIME_DIR']) / f'a3i-l6-{self.t.session}-pace'
        if gate1.CTL.exists():
            raise witness.Stop(f'private control file still present: {gate1.CTL.name}')
        run.POWER = run.Power()
        run.GEARS = run.Gears()
        self.data.update(start=time.strftime('%FT%T%z'), session=self.t.session, run=self.t.id, meta=self.t.meta,
                         boot=self.boot, kernel=os.uname().release, driver=run.driver(), before=lazy.system(),
                         die_c_before=die_c(), ac=comeback_ac(), requests=self.observed,
                         governor=run.sha256(comeback.gate2.GOVERNOR), presets=run.sha256(comeback.PRESETS),
                         other_busy=lazy.busy_seconds())
        self.started = time.monotonic()
        self.watch = deep.Watch(self.boot)
        self.watch.start()
        threading.Thread(target=self.owner, daemon=True).start()

    def owner(self):
        """The installed router taking a model is the owner at work: the lab yields."""
        while not self.finished.wait(5):
            with contextlib.suppress(OSError):
                held = comeback.installed_holds()
                if held:
                    self.error = witness.Stop(f'the installed router loaded {held}; yielding')
                    with contextlib.suppress(OSError):
                        gate1.pace_set(0, 0, 0)
                    return

    def check(self):
        if self.watch and self.watch.stop:
            raise witness.Stop(self.watch.stop)
        if self.error:
            raise self.error
        try:
            self.t.check()
        except witness.Limit:
            with contextlib.suppress(OSError):
                gate1.pace_set(0, 0, 0)
            raise

    @contextlib.contextmanager
    def worker(self, key, root=None):
        if key != 'gemma':
            raise ValueError('the Air runs Gemma for L6')
        self.check()
        st = run.MODELS['small'].stat()
        self.data['files'] = {MODEL: [st.st_size, st.st_mtime_ns]}
        sections = preset_sections(self.arm)
        if sections:
            self.data['files'][HEAD.name] = workplan.ASSISTANT_SHA256
        self.t.update(action='Starting the private router and governor')
        with tempfile.TemporaryDirectory(prefix='a3i-l6-', dir=CACHE) as work, \
                comeback.services(pathlib.Path(work), workplan.AIR_CTX, 'l6', sections, 0) as (router, _, preset):
            self.data['preset'] = preset
            self.t.update(action='Loading ' + MODEL)
            loaded = deep.load(router, self.watch, MODEL, 'l6')
            pid = comeback.worker(router)
            loaded['worker'] = check_worker(pid, self.arm, run.RES / 'l6-router.log')
            loaded['die_c'] = die_c()
            self.data['load'] = loaded
            self.t.update(load=loaded['seconds'])
            head = ' · assistant head, 3 proposals' if sections else ' · no draft'
            self.t.emit('check', f"{MODEL} · {workplan.AIR_CTX:,} · lazy · LOW{head} · {loaded['seconds']:.2f} s load · "
                        f"Unevictable {loaded['system']['Unevictable']:,} MiB", title='Private worker on 18733 via 18735',
                        **{'pass': True})
            print(time.strftime('%T'), self.t.id, f"loaded in {loaded['seconds']} s, Unevictable "
                  f"{loaded['system']['Unevictable']:,} MiB, MemAvailable {loaded['system']['MemAvailable']:,}, "
                  f"die {loaded['die_c']} C", flush=True)
            progress.note(f"{self.t.id}: loaded, Unevictable {loaded['system']['Unevictable']:,} MiB")
            self.since = time.monotonic()
            try:
                yield pid
            finally:
                self.end = time.monotonic()
                self.summarize()
            self.data['worker_cpu_s'] = run.cpu_seconds(pid)

    def record(self, begin, end, key, name, **detail):
        snap = run.http_json(f'{deep.GOV}/a3i/requests?since={self.last}', timeout=5)
        completed, = snap['requests']
        if completed['model'] != MODEL or completed['id'] != self.last + 1 or snap['active']:
            raise RuntimeError('wrong or overlapping private governor request')
        self.last = completed['id']
        t = completed['timings']
        if not t or not t.get('predicted_n'):
            raise RuntimeError('missing timings')
        n, ms = t['predicted_n'], t['predicted_ms']
        if t.get('draft_n') and not workplan.AIR_ARMS[self.arm]['head']:
            raise RuntimeError('proposals on the arm without the head')
        split = end - ms / 1000
        row = dict(name=name, observed=completed, span=[begin, end], cost_ms=ms / n, rate=n * 1000 / ms if ms else None,
                   **row_for(split - t['prompt_ms'] / 1000, split, end, t, self.watch), **detail)
        self.observed.append(row)
        progress.timed(t)
        progress.step()
        gpu = row['power']['reading'].get('gpu') or row['power']['generating'].get('gpu') or {}
        self.t.update(context=t['cache_n'] + t['prompt_n'] + n, cached=t['cache_n'], rate=row['rate'],
                      cost=row['cost_ms'], tokens=n)
        draft = f" · {t.get('draft_n_accepted', 0)}/{t['draft_n']} proposals taken" if t.get('draft_n') else ''
        self.t.emit('request', f"#{self.last}: {t['cache_n']} reused + {t['prompt_n']} read ({t['prompt_ms']/1000:.2f} s) · "
                    f"{n} delivered in {ms/1000:.2f} s{draft} · {gpu.get('mean_mhz_on')} MHz, die {gpu.get('die_c')} C")
        return row

    def summarize(self):
        rows = [r['observed']['timings'] for r in self.observed]
        if not rows:
            return
        n = sum(t['predicted_n'] for t in rows)
        ms = sum(t['predicted_ms'] for t in rows)
        reading = [f for r in self.observed for f in r['fps']['reading']]
        generating = [f for r in self.observed for f in r['fps']['generating']]
        gpus = [g for r in self.observed for g in (r['power']['reading'].get('gpu'), r['power']['generating'].get('gpu'))
                if g and g.get('mean_mhz_on')]
        self.data['aggregate'] = dict(
            requests=len(rows), tokens=n, rate=n * 1000 / ms if ms else None, generation_s=ms / 1000,
            prompt_s=sum(t['prompt_ms'] for t in rows) / 1000, read=sum(t['prompt_n'] for t in rows),
            reused=sum(t['cache_n'] for t in rows), depth=max(t['prompt_n'] + t['cache_n'] + t['predicted_n'] for t in rows),
            drafted=sum(t.get('draft_n', 0) for t in rows), accepted=sum(t.get('draft_n_accepted', 0) for t in rows),
            fps_reading_least=min(reading, default=None), fps_reading_windows=len(reading),
            fps_reading_under=sum(f < 52.5 for f in reading), fps_generating_least=min(generating, default=None),
            fps_generating_windows=len(generating), fps_generating_under=sum(f < 55 for f in generating),
            mhz=[min((g['mean_mhz_on'] for g in gpus), default=None), max((g['mean_mhz_on'] for g in gpus), default=None)],
            die_c=[min((g['die_c'] for g in gpus), default=None), max((g['die_c'] for g in gpus), default=None)],
            least_available_mib=min(r['extremes'].get('MemAvailable', r['system']['MemAvailable']) for r in self.observed),
            most_unevictable_mib=max(r['extremes'].get('Unevictable', r['system']['Unevictable']) for r in self.observed))
        self.data['gears'] = run.GEARS.windows
        self.data['work_power'] = run.POWER.within(self.since, self.end)

    def close(self):
        self.finished.set()
        if self.watch:
            self.watch.done.set()
            self.data['stopped_by'] = self.watch.stop
        if 'boot' in self.data:
            self.data.update(after=lazy.system(), end_boot=run.boot_state(), die_c_after=die_c(),
                             end=time.strftime('%FT%T%z'))
            # the worker's own CPU is in the busy seconds too: what is left is everything else at work
            self.data['other_cpu_cores'] = round((lazy.busy_seconds() - self.data.pop('other_busy')
                                                  - self.data.get('worker_cpu_s', 0)) / (time.monotonic() - self.started), 2)
            gate1.CTL.unlink(missing_ok=True)
        if run.GEARS:
            run.stop_frames(run.GEARS.proc)


def comeback_ac():
    return pathlib.Path('/sys/class/power_supply/macsmc-ac/online').read_text().strip() == '1'


@contextlib.contextmanager
def action(session, label, **meta):
    """workguard.action for the Air: claim the label, guard the trial, keep its result."""
    os.umask(0o077)
    t = witness.Trial(session, label, **meta)
    guard = Guard(t)
    state = 'blocked'

    def interrupt(signum, frame):
        raise witness.Stop('lab runner interrupted by ' + signal.Signals(signum).name)
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    try:
        with deep.awake() as guard.data['kept_awake']:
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
        with contextlib.suppress(Exception):
            t.emit('stop' if state == 'stopped' else 'error', guard.data['error'])
        raise
    finally:
        try:
            guard.close()
        finally:
            state = t.finish(state, action='Drained')
            guard.data.update(state=state, label=t.id)
            save(guard.results / 'result.json', guard.data)
            print(time.strftime('%T'), t.id, state, flush=True)


def normalise(text):
    s = text.strip()
    fence = re.fullmatch(r'```[\w-]*\n?(.*?)\n?```', s, re.S)
    if fence:
        s = fence[1].strip()
    if len(s) > 1 and s[0] == s[-1] == '`':
        s = s[1:-1].strip()
    s = s.removesuffix('.')
    return re.sub(r'\s+', ' ', s).replace('"', '').replace("'", '').strip()


def grade(q, content):
    answer = normalise(content)
    if 'accept' in q:
        return {'exact': answer in q['accept']}
    one = content.strip()
    return {'one line': '\n' not in one, 'short': 3 <= len(answer) <= 72,
            'names the timeout': 'timeout' in answer.lower(), 'names the value': '60' in answer,
            'no full stop': not one.endswith('.')}


def aside_messages(spec, q):
    text = q['ask']
    if 'file' in q:
        text = f"```\n{(ASIDE / q['file']).read_text()}```\n\n{q['ask']}"
    return [{'role': 'system', 'content': spec['system']}, {'role': 'user', 'content': text}]


def aside_ask(watch, messages, arm, max_tokens=ASIDE_TOKENS, cut_s=ASIDE_CUT_S):
    """One streamed answer through the governor, asked of an unloaded model: the load is in it."""
    body = {'model': MODEL, 'messages': messages, 'stream': True, 'max_tokens': max_tokens,
            'timings_per_token': True, **workplan.SAMPLER}
    thinking = workplan.AIR_ARMS[arm]['thinking']
    if thinking is not None:
        body['chat_template_kwargs'] = {'enable_thinking': thinking}
    last = run.http_json(deep.GOV + '/a3i/requests', timeout=5)['last']
    progress.asked(body)
    conn = http.client.HTTPConnection('127.0.0.1', comeback.gate2.GOVERNOR_PORT, timeout=cut_s + 30)
    t0, first, content, thought, timings, cut = time.monotonic(), None, '', 0, {}, False
    watch.take()
    watch.conn = conn
    try:
        with contextlib.closing(conn):
            conn.request('POST', '/v1/chat/completions', json.dumps(body), {'Content-Type': 'application/json'})
            with conn.getresponse() as resp:
                if resp.status != 200:
                    raise RuntimeError(f'the governor answered {resp.status}: {resp.read()[:300]!r}')
                for line in resp:
                    if time.monotonic() - t0 > cut_s:
                        cut = True
                        conn.sock.shutdown(socket.SHUT_RDWR)
                        break
                    if not line.startswith(b'data: {'):
                        continue
                    piece = json.loads(line[6:])
                    timings = piece.get('timings') or timings
                    said = (piece.get('choices') or [{}])[0].get('delta', {})
                    if said.get('reasoning_content'):
                        thought += len(said['reasoning_content'])
                        first = first or time.monotonic()
                    if said.get('content'):
                        first = first or time.monotonic()
                        content += said['content']
                        progress.said(said['content'])
    except (OSError, http.client.HTTPException, ValueError):
        if not (watch.stop or cut):
            raise
    finally:
        watch.conn = None
    if watch.stop:
        raise RuntimeError(f'stopped: {watch.stop}')
    t1 = time.monotonic()
    progress.timed(timings)
    progress.step()
    time.sleep(1.5)  # the last es2gears window
    observed = run.http_json(f'{deep.GOV}/a3i/requests?since={last}', timeout=5)['requests']
    split = first or t1
    return {'first_s': round(split - t0, 2), 'end_s': round(t1 - t0, 2), 'cut': cut, 'content': content,
            'reasoning_chars': thought, 'timings': {k: timings.get(k) for k in deep.KEPT + ('draft_n', 'draft_n_accepted')},
            'observed': observed, **row_for(t0, split, t1, timings, watch)}


def aside(session, arm):
    """Ten questions, each of a model that is not loaded, through the arm's router and governor."""
    admit()
    spec = json.loads((ASIDE / 'questions.json').read_text())
    out_dir = OUT / session
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    private = witness.directory(session) / f'aside-{arm}'
    private.mkdir(mode=0o700)
    run.RES = private
    gate1.CTL = pathlib.Path(os.environ['XDG_RUNTIME_DIR']) / f'a3i-l6-{session}-pace'
    if gate1.CTL.exists():
        raise witness.Stop(f'private control file still present: {gate1.CTL.name}')
    signal.signal(signal.SIGTERM, lambda *_: sys.exit('airwork.py: terminated'))
    progress.plan(len(spec['questions']))
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    start = run.boot_state()
    out = {'taken': time.strftime('%Y-%m-%d %H:%M'), 'arm': arm, 'kernel': os.uname().release, 'driver': run.driver(),
           'boot': start, 'ac': comeback_ac(), 'die_c_before': die_c(), 'model': MODEL, 'bar_s': ASIDE_BAR_S,
           'cut_s': ASIDE_CUT_S, 'max_tokens': ASIDE_TOKENS, 'questions_sha256': run.sha256(ASIDE / 'questions.json'),
           'busy_before': lazy.busy_seconds(), 'rows': []}
    answers = {}
    watch = deep.Watch(start)
    path = out_dir / f'aside-{arm}.json'
    t_start = time.monotonic()
    try:
        with deep.awake() as out['kept_awake'], tempfile.TemporaryDirectory(prefix='a3i-l6-', dir=CACHE) as work, \
                comeback.services(pathlib.Path(work), workplan.AIR_CTX, 'l6', preset_sections(arm), 0) as (router, slots, preset):
            out.update(preset=preset, before=lazy.system())
            watch.start()
            for q in spec['questions']:
                row = {'id': q['id']}
                out['rows'].append(row)
                if comeback.worker(router):
                    row['unload'] = comeback.unload(router, slots)
                if comeback.installed_holds():
                    raise RuntimeError('stopped: the installed router loaded a model; yielding')
                row.update(aside_ask(watch, aside_messages(spec, q), arm))
                if 'worker' not in out:
                    pid = comeback.worker(router)
                    out['worker'] = check_worker(pid, arm, run.RES / 'l6-router.log')
                    out['loader'] = lazy.loader(run.RES / 'l6-router.log')
                answers[q['id']] = row.pop('content')
                row['answer_chars'] = len(answers[q['id']])
                row['checks'] = grade(q, answers[q['id']])
                row['correct'] = all(row['checks'].values())
                row['within_bar'] = not row['cut'] and row['end_s'] <= ASIDE_BAR_S
                row['pass'] = row['correct'] and row['within_bar']
                gpu = row['power']['generating'].get('gpu') or row['power']['reading'].get('gpu') or {}
                print(f"{q['id']}: {'pass' if row['pass'] else 'FAIL'} correct {row['correct']}, first {row['first_s']} s, "
                      f"end {row['end_s']} s{' (cut)' if row['cut'] else ''}, read {row['timings']['prompt_n']}, "
                      f"out {row['timings']['predicted_n']}, thought {row['reasoning_chars']} chars, "
                      f"{gpu.get('mean_mhz_on')} MHz, die {gpu.get('die_c')} C", flush=True)
                progress.note(f"aside {arm} {q['id']}: {'pass' if row['pass'] else 'fail'}, {row['end_s']} s")
                save(path, out)
                lazy.faults(start)
    except RuntimeError as e:
        out['error'] = str(e)
        print(f'airwork.py: {e}', flush=True)
    finally:
        watch.done.set()
        out['stopped_by'] = watch.stop
        out['boot_after'] = run.boot_state()
        out['die_c_after'] = die_c()
        out['wall_s'] = round(time.monotonic() - t_start, 1)
        out['other_cpu_cores'] = round((lazy.busy_seconds() - out.pop('busy_before')) / out['wall_s'], 2)
        rows = [r for r in out['rows'] if 'pass' in r]
        out['verdict'] = {'pass': len(rows) == len(spec['questions']) and all(r['pass'] for r in rows),
                          'passed': sum(r['pass'] for r in rows), 'correct': sum(r['correct'] for r in rows),
                          'within_bar': sum(r['within_bar'] for r in rows), 'asked': len(rows)}
        save(path, out)
        save(private / 'answers.json', answers)
        gate1.CTL.unlink(missing_ok=True)
        run.stop_frames(run.GEARS.proc)
    print(f"aside {arm}: {out['verdict']}", flush=True)
    sys.exit(1 if 'error' in out else 0)


INTERVIEW_SYSTEM = 'You are the local model that did the tasks below, in Pi, on this computer.'
INTERVIEW_ASK = (
    'Those were your own runs. Answer from them, in under 400 words:\n'
    '1. What got in your way? Point to specific steps of specific runs.\n'
    '2. What observation, had you had it at that moment, would have changed your next action?\n'
    '3. Propose one change to how you are run here (tools, instructions, settings or the machine) '
    'and a test that could show it does not help.')


def digest(session, label):
    """A run as its record has it: the brief, the arm, the verdict, each tool call and the final reply."""
    import workloads
    r = json.loads((OUT / session / label / 'result.json').read_text())
    mode, arm = r['meta']['mode'], r['meta']['arm']
    events = [json.loads(line) for line in (witness.directory(session) / label / 'pi.jsonl').read_text().splitlines()
              if line.startswith('{')]
    replies = [text for e in events if e['type'] == 'message_end' and e['message']['role'] == 'assistant'
               for text in [''.join(p.get('text', '') for p in e['message']['content'] if p['type'] == 'text')] if text]
    timing = r.get('timing', {})
    failed = [k for k, ok in (r.get('validation') or {}).get('checks', {}).items() if not ok]
    lines = [f"## Run {label}: {'Harbor' if mode == 'devops' else 'Relay' if mode == 'coding' else 'tool check'}, arm {arm}",
             'Settings: ' + {'A': 'thinking on (server default), tools read, bash, edit, write',
                             'B': 'thinking off, a draft head, tools read, bash, edit; reads capped at 120 lines, '
                                  'command output at its last 80 lines',
                             'C': 'thinking on (server default), a draft head, tools read, bash, edit, write'}[arm] + '.',
             'Brief: ' + (workloads.BRIEFS.get(mode) or workplan.WITNESS),
             f"Outcome: {r['state']}" + (f", failed checks: {', '.join(failed)}" if failed else '')
             + (f"; verified {timing['verified']:.0f} s after the brief" if 'verified' in timing else '')
             + (f"; handed off at {timing['settled']:.0f} s" if 'settled' in timing else '')
             + (f"; ended: {r['cutoff']}" if r.get('cutoff') else ''),
             f"Requests: {len(r.get('calls', []))}, thinking {sum(m['thinking_bytes'] for m in r.get('messages', []))} bytes."]
    for x in r.get('tools', []):
        what = x.get('command') or json.dumps({k: v for k, v in x.items() if k == 'path'})
        status = 'exit ' + str(x.get('exit')) if x['tool'] == 'bash' else ('ok' if x.get('ok') else 'error')
        lines.append(f"- {x['at']:.0f} s {x['tool']}: {what[:300]} -> {status}, {x.get('output_bytes', 0)} bytes back")
    if replies:
        lines.append('Your final reply: ' + replies[-1][:1500])
    return '\n'.join(lines)


def interview(session, labels):
    """§16.1 step 3: the installed setup (arm A) asked once, from an unloaded model, what got in its way."""
    admit()
    text = '\n\n'.join(digest(session, label) for label in labels) + '\n\n' + INTERVIEW_ASK
    private = witness.directory(session) / 'interview'
    private.mkdir(mode=0o700)
    (private / 'prompt.txt').write_text(text)
    run.RES = private
    gate1.CTL = pathlib.Path(os.environ['XDG_RUNTIME_DIR']) / f'a3i-l6-{session}-pace'
    progress.plan(1)
    run.POWER = run.Power()
    run.GEARS = run.Gears()
    start = run.boot_state()
    watch = deep.Watch(start)
    out = {'taken': time.strftime('%Y-%m-%d %H:%M'), 'arm': 'A', 'runs': labels, 'boot': start, 'ac': comeback_ac(),
           'die_c_before': die_c(), 'prompt_sha256': run.sha256(private / 'prompt.txt')}
    try:
        with deep.awake(), tempfile.TemporaryDirectory(prefix='a3i-l6-', dir=CACHE) as work, \
                comeback.services(pathlib.Path(work), workplan.AIR_CTX, 'l6', '', 0):
            watch.start()
            row = aside_ask(watch, [{'role': 'system', 'content': INTERVIEW_SYSTEM}, {'role': 'user', 'content': text}],
                            'A', max_tokens=2048, cut_s=900)
            (private / 'answer.txt').write_text(row.pop('content'))
            out['row'] = row
            lazy.faults(start)
    finally:
        watch.done.set()
        out['stopped_by'] = watch.stop
        out['boot_after'] = run.boot_state()
        out['die_c_after'] = die_c()
        save(OUT / session / 'interview.json', out)
        gate1.CTL.unlink(missing_ok=True)
        run.stop_frames(run.GEARS.proc)
    t = out['row']['timings']
    print(f"interview: read {t['prompt_n']}, wrote {t['predicted_n']}, {out['row']['end_s']} s; "
          f"answer in {private / 'answer.txt'}", flush=True)


def main():
    match sys.argv[1:]:
        case ['aside', session, arm] if arm in workplan.AIR_ARMS:
            aside(witness.identifier(session), arm)
        case ['interview', session, *labels] if labels:
            interview(witness.identifier(session), [witness.identifier(x) for x in labels])
        case _:
            sys.exit(__doc__)


if __name__ == '__main__':
    main()
