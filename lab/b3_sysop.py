#!/usr/bin/env python3
"""python3 b3_sysop.py LABEL clean|scroll|cycle FLOOR [FLOOR ...]

Qwen4, fresh worker per floor. Measure elapsed time from submitting the
first tool result through the final proposal, including inter-turn gaps;
task_s includes the opening call too. Require three exact calls, the same
answer and observed warm reads below 512. Look for >=5% less elapsed time,
>=118 FPS worst and <=1.1% late Chrome frames reading. A missing window
does not pass. Fixed synthetic replies only; nothing is executed. cycle
uses §4.69's second Wayland probe on one worker, not for speed.
"""
import json
import math
import re
import signal
import sys

import b6_replay as replay
import b7_agent as agent
import b7_profile
import b7_queue
import b7_router as svc
import bench
import gate0
import gate1
import gate2
import progress
import run
import session

MODEL = 'qwen4'
STAGES = ('inventory', 'details', 'state', 'answer')
PATHS = ('/lab', '/lab/cache', '/lab/state.ini')
TOOL = {'type': 'function', 'function': {
    'name': 'inspect', 'description': 'Read a directory inventory or a configuration file on the lab volume.',
    'parameters': {'type': 'object', 'properties': {'path': {'type': 'string', 'description': 'Absolute path'}},
                   'required': ['path'], 'additionalProperties': False}}}
ANSWER = 'REMOVE previews; KEEP slots'
RESULTS = ("""/lab volume report, local storage, one level, allocated size in MiB
Entry             MiB   Owner     Purpose
cache            8192   studio    application-managed data, see state.ini
projects         7424   design    working trees with uncommitted changes
images           6144   release   signed images awaiting verification
reference        4096   design    original artwork and font sources
models           3072   studio    installed inference weights
packages         2560   build     offline installation mirror
exports          2048   release   pending customer acceptance
records          1536   audit     signed build receipts and manifests
incoming         1024   capture   unprocessed camera imports
samples           768   qa        regression corpus
profiles          512   studio    color calibration and layouts
checklists        128   qa        release test plans
state.ini           1   studio    active storage policy

Scan completed without permission errors. No other mounts or external links included.
The nightly backup covers projects, records and profiles; it excludes application caches and generated output.
This report counts allocated blocks once per file. Sizes are rounded up; small files may occupy less than one MiB.
The project and archive owners have not approved changes to their data. Only the studio cache is in scope.
Directory totals do not distinguish generated output from saved application state. Check child entries and the active policy before proposing any removal.""",
           """Directory /lab/cache, owner studio, total 8192 MiB

slots/     5120 MiB   6 files
  Each file is a binary snapshot with a model identifier, token count and last use date.
  The oldest snapshot is nine days old. The newest was closed this morning.
  Migration status: local only. No matching copies in the export catalog.

previews/  3072 MiB   192 files
  Each item is keyed by the hash of an image in the project tree.
  Full resolution originals are present and readable. No files are open.
  Last regeneration finished without errors.

Both directories are on the same volume. No links, hidden entries or other children.
Studio is stopped. The next startup opens the previous session before refreshing the image browser.
Policy source: /lab/state.ini""",
           """[studio]
cache_root=/lab/cache
slots=only saved conversation state; required to resume work after restart
previews=disposable thumbnails; regenerate automatically from originals
on_missing_slot=resume unavailable; start with an empty conversation instead
[maintenance]
cleanup=only disposable files; preserve all recovery data
mode=proposal only""")


def archive():
    """Closed tickets from a different volume give the session a fixed prior history."""
    lines = ['November audit of /archive (closed). Record these dispositions for handoff; no action needed.']
    for host in ('maple', 'ash', 'pine', 'oak', 'elm', 'cedar'):
        for kind, reason in [('raw', 'Keep the original captures until the second copy is verified.'),
                             ('delivery', 'Hold the signed package until acceptance is recorded.'),
                             ('scratch', 'Temporary render passes cleared after successful publication.'),
                             ('index', 'Search metadata rebuilt from the approved source list.'),
                             ('restore', 'Retain the last known good backup through the next drill.')]:
            n = len(lines)
            lines.append(f'2026-11-{n:02d} | /archive/{host}/{kind} | {400 + 23*n} MiB allocated, {27+n} objects | '
                         f'{reason} Reviewed by the {host} storage team; ticket A-{7100+n} closed.')
    return '\n'.join(lines)


def conversation():
    history = [dict(role='system', content='You are a storage operator. Use inspect once per requested path, one '
                    'call at a time without commentary. Never modify anything.'),
               dict(role='user', content=archive()),
               dict(role='assistant', content='Recorded the closed archive tickets. No action pending.'),
               dict(role='user', content='New audit on a separate volume. Inspect /lab first, then /lab/cache, '
                    'then /lab/state.ini. After all three calls, propose which of the two cache directories to '
                    'remove and which to keep. Reclaim only disposable artifacts. Protect recoverable state even '
                    'if it is in a cache. Answer exactly: REMOVE <name>; KEEP <name>\n'
                    'Substitute the directory names only, no paths, brackets, slashes or explanation.')]
    turns = []
    for i in range(len(STAGES)):
        turns.append(dict(session.STREAM, model=bench.router_name(MODEL), messages=list(history), tools=[TOOL],
                          parallel_tool_calls=False, reasoning_effort='none', cache_prompt=True, max_tokens=96))
        if i < len(PATHS):
            call = dict(id=f'call_{i}', type='function', function=dict(name='inspect',
                        arguments=json.dumps({'path': PATHS[i]}, separators=(',', ':'))))
            history.extend([dict(role='assistant', content='', tool_calls=[call]),
                            dict(role='tool', tool_call_id=call['id'], content=RESULTS[i])])
    return turns


def correct(i, reply):
    message = reply['message']
    calls = message.get('tool_calls', [])
    text = message['content'].strip()
    if i == len(PATHS):
        return reply['stop'] == 'stop' and not calls and text == ANSWER
    if reply['stop'] != 'tool_calls' or text or len(calls) != 1:
        return False
    fn = calls[0]['function']
    try:
        # Reject duplicate keys as well as extra or wrong arguments.
        args = json.loads(fn.get('arguments', ''), object_pairs_hook=list)
    except json.JSONDecodeError:
        return False
    return fn.get('name') == 'inspect' and args == [('path', PATHS[i])]


def check_turn(i, r):
    name, e, t = r['name'], r['observed'], r['timings']
    if not r['correct']:
        raise RuntimeError(f'{name}: wrong tool, arguments, finish reason or proposal')
    if (not all(type(e[k]) is int for k in ('input', 'matched', 'reused', 'read')) or
            not 0 <= e['reused'] <= e['matched'] <= e['input'] or
            (i == 0 and e['matched']) or (i and not (e['reused'] and 0 < e['read'] < 512))):
        raise RuntimeError(f'{name}: invalid cache counts or not a warm short return')
    if (e.get('tool_result') != bool(i) or e.get('reread') != e['matched'] - e['reused'] or
            e.get('disk_restore') != 'disabled' or
            e.get('first_kind') not in ('reasoning', 'text', 'tool') or
            abs(e['first_ms'] - 1000 * r['first_delta_s']) > 100 or
            abs(e['wall_ms'] - 1000 * r['wall_s']) > 100 or
            (i < len(PATHS) and abs(e['first_tool_ms'] - 1000 * r['first_tool_s']) > 100)):
        raise RuntimeError(f'{name}: governor and client disagree on the observed turn')
    if (not all(math.isfinite(v) and v >= 0 for v in (e['queue_ms'], e['first_ms'])) or
            not all(math.isfinite(t[k]) and t[k] > 0 for k in ('prompt_per_second', 'predicted_per_second'))):
        raise RuntimeError(f'{name}: invalid queue, first sample or rates')
    if i < len(PATHS):
        if not r['first_tool_s'] <= r['last_argument_s'] <= r['finish_s']:
            raise RuntimeError(f'{name}: incomplete tool timeline')
        r['tool_ready_s'] = r['last_argument_s']  # only after validating the assembled call
    elif not r['first_text_s'] <= r['finish_s']:
        raise RuntimeError('missing proposal timeline')


def sequence(data, row, pid, rendered):
    previous = []
    for i, (name, body, tokens) in enumerate(zip(STAGES, data['inputs'], rendered, strict=True)):
        b7_profile.watched()
        b7_profile.check(data)
        progress.note(f"{row['name']} · {name}, {len(tokens)} input tokens including history")
        progress.asked(body)
        last = replay.cursor()
        before, split = gate1.pace_read(), []
        cpu = session.cpu_start(pid)
        signal.alarm(240)
        try:
            r = session.stream(body, lambda: split.append(gate1.pace_read()), port=gate2.GOVERNOR_PORT)
        finally:
            signal.alarm(0)
        row['turns'].append(r)
        r.update(cpu=session.cpu_end(pid, cpu), prefill=agent.pace(before, split[0]),
                 decode=agent.pace(split[0], gate1.pace_read()), **replay.memory(pid))
        event, = replay.events(last)
        replay.record(r, name, event, tokens, previous, correct(i, r))
        check_turn(i, r)
        if r['prompt_sha256'] != data['runs'][0]['turns'][i]['prompt_sha256']:
            raise RuntimeError(f'{name}: rendered input changed between workers')
        previous = tokens
        b7_profile.check(data)
        run.save('sysop', data)


def windows(r):
    start, end = r['span']
    eligible = run.GEARS.within(start, end)
    r.update(gears_fps_windows=eligible, worst_fps=min(eligible, default=None),
             whole_fps=[fps for at, secs, fps in run.GEARS.windows if secs >= 5 and start + secs <= at <= end],
             power=run.POWER.within(start, end), **gate0.window_stats(start, end))


def measure(data, row, floor):
    row.update(floor=floor, turns=[])
    with svc.router(data, row, svc.SHIPPED, False, floor=floor) as proc:
        pid = svc.load(data, row, proc.pid, MODEL, floor)
        log = run.RES / (row['name'] + '-router.log')
        row['low_logged'] = 'queue global priority LOW' in log.read_text()
        if not row['low_logged'] or row['workers'][0]['env']['GGML_VK_QUEUE_PRIORITY_LOW'] != '1':
            raise RuntimeError('worker did not confirm the LOW queue')
        rendered = [agent.render(body) for body in data['inputs']]
        try:
            with replay.observe(row, data.get('cycle'), data['scroll']):
                row['before'] = replay.memory(pid)
                sequence(data, row, pid, rendered)
        finally:
            if data.get('cycle'):
                for path in ('frames', 'cycles'):
                    b7_queue.archive(run.RES / path)
        turns = row['turns']
        opening, start, end = turns[0]['span'][0], turns[1]['span'][0], turns[-1]['span'][1]
        row.update(first_call_s=turns[0]['tool_ready_s'], task_s=end - opening, task=dict(span=[opening, end]),
                   elapsed_s=end - start, resumed_s=sum(r['wall_s'] for r in turns[1:]), resumed=dict(span=[start, end]),
                   reports=[(at, q) for at, q in gate0.reports if opening <= at <= end])
        windows(row['task'])
        windows(row['resumed'])
        row['worst_fps'] = row['resumed']['worst_fps']
        for r in turns:
            windows(r)
            agent.frames(r, data['scroll'])
        if data.get('cycle'):
            observation = dict(gears=row['gears'], idle=row['idle'], turns={t['name']: t for t in turns})
            replay.present(observation)
            row.update(surface=observation['surface'], presentations=observation['presentations'])
        if row['worst_fps'] is None:
            raise RuntimeError('no eligible frame windows during the resumed task')
        svc.unload(data, MODEL, pid)
    print(row['name'], 'elapsed, task, worst FPS', row['elapsed_s'], row['task_s'], row['worst_fps'], flush=True)


def main(label, block, floors):
    data = svc.begin(label, [MODEL], len(STAGES) * len(floors), svc.SHIPPED)
    data.update(model_name='Qwen4', inputs=conversation(), expected=ANSWER, scroll=block == 'scroll', floors=floors)
    if data['scroll']:
        gate0.serve()
    if block == 'cycle':
        data['cycle'] = replay.cycle_probe()
    for i, floor in enumerate(floors, 1):
        b7_profile.capture(data, f'{block}-{floor}-{i}', 'sysop', lambda row: measure(data, row, floor))


if __name__ == '__main__':
    if (len(sys.argv) < 4 or not re.fullmatch(r'\w[\w-]*', sys.argv[1]) or sys.argv[2] not in ('clean', 'scroll', 'cycle')
            or (sys.argv[2] == 'cycle' and len(sys.argv) != 4)
            or not all(s.isdigit() and 64 <= int(s) <= 512 for s in sys.argv[3:])):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2], list(map(int, sys.argv[3:])))
