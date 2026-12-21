"""python3 mile.py SESSION baseline|probe|diagnosis-a|diagnosis-b|repair-b|repair-a

MiLE-2: one guarded invocation per cell, in that order, never an automatic
retry. No tools or drafts. Same prompt within each numerical pair. Require
complete independently checked answers, ≥118 worst eligible FPS and ≤1.1%
late during reading. Missing desktop observations cannot qualify a change.
"""
import argparse
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
import time

import gate0
import gate1
import gate2
import progress
import run
import witness
import workbench
import workguard
import workloads
import workplan


ORDER = ('baseline', 'probe', 'diagnosis-a', 'diagnosis-b', 'repair-b', 'repair-a')
MARKER = 'MILEBOUND731'
BUDGET = 256
PROBE = 'What is 37 times 19? Check your arithmetic and return only the decimal integer.'
DIAGNOSIS = '''Diagnose two observations from a local inference session. Do not assume missing events mean zero work.
1. Governor request 3: router_queue_ms=0, cache_wait_ms=0.001 (time to enter governor cache handling), queue_ms=10192.5 (worker post to admission). Request 2 has no final row. A background title call aborted nearby. The recorder keeps completed rows only with response timings. No slot ownership or deferral events survived.
2. Another request: cached input 19212, new input 4916, generation 8192, finish reason length, capacity 65536. Client config says maxTokens=8192, effort low. No numerical reasoning setting or captured wire body. Effort is a template choice. The user saw a compaction error; no compaction entry exists in this export.
Return one JSON object only. Use these keys and choose exactly one value for each, or calculate an integer:
wait: router / worker / cache-lock
blocker: title / cache-save / unknown
missing_evidence: gpu-clock / correlated-deferral-and-occupancy / token-rate
context_after: integer total input plus generated tokens
unused_context: integer remaining capacity
cutoff: consistent-with-output-limit / full-context / proven-compaction
low_proves_numeric_cap: boolean
compaction_cause: memory / unknown / output-limit'''
EXPECTED = dict(wait='worker', blocker='unknown', missing_evidence='correlated-deferral-and-occupancy',
                context_after=32320, unused_context=33216, cutoff='consistent-with-output-limit',
                low_proves_numeric_cap=False, compaction_cause='unknown')


def repair():
    folder = workloads.ROOT / 'coding'
    contract = (folder / 'CONTRACT').read_text().split('Run the original suite')[0]
    return (f'Repair this Python 3 standard library module. No tools. An independent runner will test it.\n'
            f'{contract}\nCurrent reader.py:\n{(folder / "reader.py").read_text()}\n'
            'Return only the complete replacement Python source, no Markdown. Begin with a module docstring. '
            'On its first nonblank line put only a JSON object with exactly two keys, whole and split. '
            'Predict the integer number of records yielded by the OLD reader for each input, without a '
            'trailing LF: whole is [b\'{"id":1}\']; split is [b\'{"id":\', b\'1}\']. '
            'On subsequent lines explain the difference, why a UTF-8 character spanning chunks fails, '
            'and how your fix handles LF boundaries and the last record at EOF. Do not claim you ran tests.')


def _unique_object(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('duplicate field')
    return fields


def _explanation(doc, observed):
    line, _, prose = (doc or '').strip().partition('\n')
    try:
        claims = json.loads(line, object_pairs_hook=_unique_object)
    except (ValueError, RecursionError):
        claims = None
    if not isinstance(claims, dict) or claims.keys() != observed.keys():
        claims = {}
    checks = {f'old EOF {key}': type(claims.get(key)) is int and claims[key] == count
              for key, count in observed.items()}
    checks['explanation topics'] = all(re.search(pattern, prose, re.I) for pattern in
                                        ('utf.?8|multibyte', 'chunk', 'lf|newline|line feed', 'eof|final|last|exhaust'))
    return checks


def check_repair(g, answer):
    folder = g.t.root / 'submission'
    folder.mkdir()
    workloads.seed('coding', folder)
    (folder / 'reader.py').write_text(answer)
    observed, doc = workloads.reader_evidence(folder)
    result = workloads.verify('coding', folder)
    facts = _explanation(doc, observed)
    checks = result['checks'] | facts
    workguard.save(g.t.root / 'verification.json', {'pass': all(checks.values()), 'checks': checks,
                                                   'old_eof': observed, 'code': result})
    return checks


def grade(g, task, answer, forced):
    if task == 'probe':
        return {'forced marker in reasoning': forced, 'visible arithmetic': answer.strip() == '703'}
    if task == 'repair':
        return check_repair(g, answer)
    try:
        reply = json.loads(answer)
    except ValueError:
        reply = None
    return {k: isinstance(reply, dict) and type(reply.get(k)) is type(v) and reply[k] == v
            for k, v in EXPECTED.items()} | {'schema': isinstance(reply, dict) and reply.keys() == EXPECTED.keys()}


def stream(g, body):
    # Count bytes and check the probe marker across SSE fragments, without
    # saving reasoning text in the trial feed, the results or a transcript.
    buf = ''
    forced = done = False
    answer = []
    finish = None
    size = 0
    t = g.t
    t.turn += 1
    progress.plan(1)
    progress.asked(body)
    payload = json.dumps(body, separators=(',', ':'))
    path = '/v1/chat/completions'
    t.emit('prompt', body['messages'][-1]['content'])
    with contextlib.closing(http.client.HTTPConnection('127.0.0.1', gate2.GOVERNOR_PORT, timeout=120)) as conn, g.blocking():
        begin = time.monotonic()
        conn.request('POST', path, payload.encode(), {'Content-Type': 'application/json', 'X-A3i-Session': t.id})
        resp = conn.getresponse()
        if resp.status != 200:
            raise RuntimeError(f'chat HTTP {resp.status}')
        for line in resp:
            g.check()
            if line.strip() == b'data: [DONE]':
                done = True
                break
            if not line.startswith(b'data: {'):
                continue
            event = json.loads(line[6:])
            if event.get('error'):
                raise RuntimeError('stream error')
            for choice in event.get('choices', []):
                finish = choice.get('finish_reason') or finish
                delta = choice.get('delta') or {}
                if delta.get('tool_calls'):
                    raise RuntimeError('unexpected tool call')
                if part := delta.get('reasoning_content'):
                    if not size:
                        t.mark('firstStream')
                        t.update(action='Reasoning · counting bytes only')
                    size += len(part.encode())
                    buf += part
                    forced |= MARKER in buf
                    buf = buf[-len(MARKER):]
                if part := delta.get('content'):
                    if not answer:
                        t.mark('firstVisible')
                        t.update(action='Writing the answer')
                    answer.append(part)
                    t.emit('answer', part, block=f'answer-{t.turn}')
        resp.read()
        end = time.monotonic()
    if not done or not finish:
        raise RuntimeError('incomplete stream')
    text = ''.join(answer)
    row = g.record(begin, end, 'qwen4', t.id, path=path, request_sha256=workbench.sha(payload),
                   answer_sha256=workbench.sha(text), thinking_bytes=size, visible_bytes=len(text.encode()),
                   finish=finish, first_visible_s=t.metrics.get('firstVisible'))
    if row['observed']['timings']['cache_n'] and (t.turn == 1 or not body['cache_prompt']):
        raise RuntimeError('unexpected reuse')
    return text, forced, finish


def baseline(g):
    g.t.update(action='Verifying both Qwen4 shards before loading')
    g.data['files'] = workguard.files(g.t, 'qwen4', verify=True)
    gate0.serve()
    with gate1.desktop('scroll'):
        g.t.start()
        g.t.update(action='Foreground only · Chrome scroll and gears')
        start = time.monotonic()
        with g.blocking():
            time.sleep(12)
        end = time.monotonic()
        g.t.handoff()
        g.data['baseline'] = dict(fps=run.GEARS.within(start, end), **gate0.window_stats(start, end))
        if not g.data['baseline']['fps'] or 'chrome' not in g.data['baseline']:
            raise RuntimeError('missing foreground baseline')
        g.t.emit('check', json.dumps(g.data['baseline']))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('session')
    p.add_argument('label', choices=ORDER)
    args = p.parse_args()
    if not os.environ.get('BENCH_GOVERNOR') or gate2.GOVERNOR == run.LAB.parent / 'governor/target/release/a3i-governor':
        p.error('set BENCH_GOVERNOR to an isolated build')
    task, _, arm = args.label.partition('-')
    inputs = (Path(__file__), Path(workloads.__file__), workloads.ROOT / 'checks/coding.py',
              *(workloads.ROOT / 'coding' / name for name in workloads.PUBLIC['coding']))
    plan = workbench.sha(''.join(run.sha256(path) for path in inputs))
    prior = workguard.OUT / witness.identifier(args.session)
    for label in ORDER[:ORDER.index(args.label)]:
        result = json.loads((prior / label / 'result.json').read_text())
        if result['state'] not in ('passed', 'failed') or result['plan'] != plan:
            p.error('prior cell interrupted or plan changed')
    with workguard.action(args.session, args.label, mode='mile', key='qwen4', model=workplan.MODELS['qwen4'],
                          arm=arm or task, thinking='low', limit=720) as g:
        g.data['plan'] = plan
        if task == 'baseline':
            baseline(g)
            return
        prompt = {'diagnosis': DIAGNOSIS, 'probe': PROBE}.get(task) or repair()
        body = dict(model=workplan.MODELS['qwen4'], stream=True, reasoning_effort='low',
                    max_tokens=128 if task == 'probe' else 8192, cache_prompt=False, **workplan.SAMPLER)
        if task == 'probe':
            body.update(reasoning_budget_tokens=8, reasoning_budget_message=MARKER)
        else:
            numeric = json.loads((prior / 'probe/result.json').read_text())['state'] == 'passed'
            if arm == 'b':
                if numeric:
                    body.update(reasoning_budget_tokens=BUDGET)
                else:
                    prompt = 'Give the requested deliverable first. Avoid redundant investigation.\n' + prompt
            g.data['comparison'] = 'numeric' if numeric else 'prompt only'
        g.data['settings'] = body.copy()
        g.data['prompt_sha256'] = workbench.sha(prompt)
        body['messages'] = [dict(role='user', content=prompt)]
        with g.worker('qwen4', scroll=True):
            g.t.start()
            answer, forced, finish = stream(g, body)
            g.t.handoff()
            checks = grade(g, task, answer, forced)
            checks['complete'] = finish == 'stop'
            passed = all(checks.values())
            g.data.update(checks=checks, verdict='passed' if passed else 'failed',
                          checked_s=round(time.monotonic() - g.t.awake, 3))
            g.t.emit('check', json.dumps(checks), **{'pass': passed})
            g.t.update(outcome='Checks passed' if passed else 'Checks failed')
            print(args.label, checks, g.data['checked_s'], flush=True)


if __name__ == '__main__':
    main()
