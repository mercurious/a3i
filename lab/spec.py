#!/usr/bin/env python3
"""A6: cold generation, one slot on the hybrid setup, with spec/timing.patch.

    python3 spec.py qwen4 off mtp1 mtp2 simple mod
    python3 spec.py qwen4 fixed dflash
    python3 spec.py mid fixed dflash
    python3 spec.py compare qwen4
    python3 spec.py placement qwen4 off mtp2 dflash
    python3 spec.py margins qwen4 off mtp1 mtp2 simple mod
    python3 spec.py widths

Two rounds a cell (BENCH_ROUNDS), es2gears beside the server. BENCH_BLOCKS=clean,scroll
adds Chrome to the cold bench. First look only: a 5% gain warrants a bench, not a change
of defaults (../DOSSIER.md §11.4). Compare like builds, prompts and outputs.
"""
import json
import os
import pathlib
import re
import sys
import tempfile
import time
import urllib.error

import bench
import gate0
import gate1
import parity
import run

RES = run.LAB / 'results/spec'
ARGS = {'off': '', 'mtp1': '--spec-type draft-mtp --spec-draft-n-max 1',
        'mtp2': '--spec-type draft-mtp --spec-draft-n-max 2',
        'simple': '--spec-type ngram-simple', 'mod': '--spec-type ngram-mod',
        'fixed': '', 'dflash': '--spec-type draft-dflash2 --spec-draft-n-max 7 -ngld 0 -md {draft}'}
DRAFTS = {'qwen4': 'Qwen4-35B-A3B', 'mid': 'Inkling-2-Mini'}
EDIT = '''Change only the default timeout to 10. Return the whole file without fences or commentary.

import json
import urllib.request


def fetch(url, timeout=5):
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError(f"unexpected HTTP status: {response.status}")
        return json.load(response)


def records(urls):
    for url in urls:
        document = fetch(url)
        for record in document.get("items", []):
            if record.get("enabled", False):
                yield record["id"], record["name"]
'''
CODE = 'Write Python code to merge overlapping half-open intervals. Include examples and tests.'
PROSE = 'Write a detailed story about a lighthouse keeper who receives a letter from the future.'
TOOL = {'type': 'function', 'function': {'name': 'read_file', 'description': 'Read one project file.',
        'parameters': {'type': 'object', 'properties': {'path': {'type': 'string'}}, 'required': ['path']}}}


def chat(text):
    return {'messages': [{'role': 'user', 'content': text}], 'reasoning_effort': 'none'}


def cases(model):
    # Render once per server, then request raw IDs so identical text under a different
    # tokenization cannot pass a greedy comparison. The cold prompt is parity.py's.
    yield 'cold', {'prompt': run.prompt_text(gate1.PROMPT_CHARS[model]),
                   'n_predict': gate1.DECODE_TOKENS[model], 'ignore_eos': True}
    for name, text in [('edit', EDIT), ('code', CODE), ('prose', PROSE)]:
        prompt = run.http_json(gate1.URL + '/apply-template', chat(text))['prompt']
        yield name, {'prompt': prompt, 'n_predict': 192 if name == 'edit' else 96}
    # The a3i clients leave the sampler to the server. Pair seeds across variants.
    yield 'sample', {**chat(CODE), 'max_tokens': 96}
    yield 'tool', {**chat('Call read_file now with path src/main.rs. Do not answer in text.'),
                   'tools': [TOOL], 'max_tokens': 128}


def request(pid, log, body, seed):
    sampled = 'messages' in body
    url = gate1.URL + ('/v1/chat/completions' if sampled else '/completion')
    params = {'seed': seed} if sampled else {'temperature': 0, 'return_tokens': True}
    before = gate1.pace_read()
    busy, own, start = bench.busy_seconds(), run.cpu_seconds(pid), time.monotonic()
    try:
        reply = run.http_json(url, {**body, **params, 'cache_prompt': False})
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'{e}: {e.read()[:500]!r}') from e
    end = time.monotonic()
    other = (bench.busy_seconds() - busy - (run.cpu_seconds(pid) - own)) / (end - start)
    after = gate1.pace_read()
    t = reply['timings']
    if t['cache_n'] or (body.get('ignore_eos') and t['predicted_n'] != body['n_predict']):
        raise ValueError(f'not a cold, complete request: {t}')
    # print_timings precedes send_final_response. The log contains one marker per request.
    lines = [line for line in log if 'A6 passes=' in line]
    if len(lines) != 1:
        raise RuntimeError(f'{len(lines)} timing records; need spec/timing.patch')
    counts = {k: int(v) for k, v in re.findall(r'(\w+)=(\d+)', lines[0])}
    passes = counts['passes']
    r = dict(timings=t, **counts, wall_s=round(end - start, 4), other_cpu_cores=round(other, 2),
             tokens_per_pass=round((t['predicted_n'] - 1) / passes, 3) if passes else None,
             server_rss_gb=run.rss_gb(pid), mem_available_gb=bench.mem_available_gb(),
             vulkan={k: after[k] - before[k] for k in ('light_graphs', 'submits')})
    if sampled:
        r.update(seed=seed, choice=reply['choices'][0])
        if 'tools' in body:
            calls = r['choice']['message'].get('tool_calls') or []
            fn = calls[0]['function'] if len(calls) == 1 else {}
            try:
                r['valid_call'] = fn.get('name') == 'read_file' and json.loads(fn['arguments']) == {'path': 'src/main.rs'}
            except (ValueError, KeyError):
                r['valid_call'] = False
    else:
        r.update(tokens=reply['tokens'], text=reply['content'])
        if len(r['tokens']) != t['predicted_n']:
            raise ValueError('incomplete generated token IDs')
    return r, start, end


def measure(srv, log, model, name, out, save):
    # A small, copyable prompt exercises each path before the parity-sized request.
    smoke = {'prompt': 'Repeat this list:\n' + ', '.join(map(str, range(50))) + '\n\n0, 1, 2,',
             'n_predict': 80, 'ignore_eos': True}
    out['smoke'], _, _ = request(srv.pid, log, smoke, 0)
    print(name, 'smoke', out['smoke']['timings'], flush=True)
    save()
    if (name.startswith('mtp') or name == 'dflash') and not out['smoke']['timings'].get('draft_n'):
        raise RuntimeError('model draft proposed no tokens')
    prompts = dict(cases(model))
    for block, mode in bench.blocks('clean,scroll'):
        with gate1.desktop(mode):
            rows = out.setdefault(block, {})
            out[block + '_idle'] = bench.idle_power(3)
            spans = []
            for i in range(int(os.environ.get('BENCH_ROUNDS', '2'))):
                for case, body in prompts.items():
                    if mode and case != 'cold':
                        continue
                    try:
                        r, start, end = request(srv.pid, log, body, 42 + i)
                        t = r['timings']
                        spans.append((r, start, end))
                        print(f"{name} {block} {i} {case}: {t['predicted_per_second']:.2f} t/s, "
                              f"{t.get('draft_n_accepted', 0)}/{t.get('draft_n', 0)} accepted, "
                              f"{r['tokens_per_pass']} tok/pass, {r['wall_s']} s", flush=True)
                    except Exception as e:
                        r = {'error': str(e)}
                        print(name, block, case, e, flush=True)
                    rows.setdefault(case, []).append(r)
                    save()
                    if srv.poll() is not None:
                        raise RuntimeError(f'server exited {srv.returncode}')
            time.sleep(1.5)  # include the last overlapping es2gears window
            for r, start, end in spans:
                t = r['timings']
                r.update(parity.phases(start, start + t['prompt_ms'] / 1000, end,
                                       t['prompt_per_second'], t['predicted_per_second']))
            out[block + '_fps'] = run.GEARS.within(spans[0][1], spans[-1][2]) if spans else []
            save()


def variant(model, name):
    draft = run.LAB.parent / 'deps/dflash2' / f'{DRAFTS[model]}-DFlash2-Q8_0.gguf'
    lib = '../deps/dflash2' if name in ('fixed', 'dflash') else 'llama-pace-dev'
    return {**bench.HYBRID, 'lib': lib, 'args': ARGS[name].format(draft=draft).replace(' ', '+')}


def results(model, name):
    return json.loads((RES / f'{model}-{name}.json').read_text())


def first_difference(a, b):
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    if len(a) != len(b):
        return min(len(a), len(b))
    return None


def compare(model):
    for name in ARGS:
        if not (RES / f'{model}-{name}.json').exists():
            continue
        data = results(model, name)
        if 'error' in data:
            print(name, data['error'])
        control = results(model, 'fixed' if name in ('fixed', 'dflash') else 'off')
        for block in ('clean', 'scroll'):
            for case, rows in data.get(block, {}).items():
                if any('error' in r for r in rows):
                    print(name, block, case, [r.get('error') for r in rows])
                    continue
                ref = control[block][case][0]
                diffs = [first_difference(ref['tokens'], r['tokens']) for r in rows if 'tokens' in r]
                fps = [f for r in rows for phase in ('prefill', 'decode') for f in r[phase]['gears_fps_windows']]
                print(f'{name:7} {block:6} {case:6}', end=' ')
                for r in rows:
                    t = r['timings']
                    print(f"{t['predicted_per_second']:5.2f} t/s {r['wall_s']:5.1f}s "
                          f"{t.get('draft_n_accepted', 0):3}/{t.get('draft_n', 0):3} {r['passes']:3} passes", end=' | ')
                print('fps', round(min(fps)) if fps else '-', 'first diff (0-based)', diffs,
                      'valid calls', [r['valid_call'] for r in rows if 'valid_call' in r])


def margins(model, control, names):
    # Re-run the control, not a fresh prefill of the common prefix: that changes
    # batch widths too. Score all divergent positions for a prompt in one pass.
    ref = results(model, control)['clean']
    differences = {}
    for name in names:
        for case, rows in results(model, name)['clean'].items():
            for r in rows:
                if 'tokens' not in r:
                    continue
                base = ref[case][0]['tokens']
                i = first_difference(base, r['tokens'])
                if i is not None and i < min(len(base), len(r['tokens'])):
                    differences.setdefault(case, {}).setdefault(i, {})[name] = r['tokens'][i]
    if not differences:
        return
    out = {}
    stem = f'margins-{control}'
    with bench.server(model, stem, variant(model, control)):
        gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
        prompts = dict(cases(model))
        for case, positions in differences.items():
            body = {**prompts[case], 'temperature': 0, 'return_tokens': True, 'cache_prompt': False,
                    'n_probs': 5, 'n_predict': max(positions) + 1}
            reply = run.http_json(gate1.URL + '/completion', body)
            out[case] = {'timings': reply['timings'], 'positions': {}}
            for i, tokens in positions.items():
                base = ref[case][0]['tokens']
                if reply['tokens'][:i+1] != base[:i+1]:
                    raise ValueError(f'{case}: control did not reproduce to token {i}')
                top = reply['completion_probabilities'][i]['top_logprobs']
                out[case]['positions'][i] = {'control': base[i], 'variants': tokens, 'top': top}
                print(case, i, tokens, top[:2], flush=True)
            run.save(f'{model}-{stem}', out)


def widths():
    # Is the draft necessary for a different argmax? Reproduce the same prefix
    # without a draft, then feed the last two IDs separately and together.
    model = 'qwen4'
    base = results(model, 'off')['clean']
    draft = results(model, 'mtp1')['clean']
    out = {}
    with bench.server(model, 'widths', variant(model, 'off')):
        gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
        for case, body in cases(model):
            if 'prompt' not in body:
                continue
            ids = base[case][0]['tokens']
            other = draft[case][0]['tokens']
            i = first_difference(ids, other)
            if i is None or i < 2:
                continue
            prompt = run.http_json(gate1.URL + '/tokenize', {
                'content': body['prompt'], 'add_special': True, 'parse_special': True})['tokens']
            row = out[case] = {'offset': i, 'off': ids[i], 'mtp1': other[i], 'runs': []}
            for width in (1, 2):
                params = {**body, 'temperature': 0, 'return_tokens': True}
                prefix = run.http_json(gate1.URL + '/completion', {
                    **params, 'cache_prompt': False, 'n_predict': i - 1})
                # The final sampled token isn't in KV yet.
                if prefix['tokens'] != ids[:i-1] or prefix['timings']['prompt_n'] != len(prompt):
                    raise ValueError(f'{case}: prefix changed')
                reply = run.http_json(gate1.URL + '/completion', {
                    **params, 'prompt': prompt + ids[:i-2+width], 'cache_prompt': True,
                    'n_predict': 3 - width, 'n_probs': 5})
                t = reply['timings']
                if t['prompt_n'] != width or t['cache_n'] != len(prompt) + i - 2:
                    raise ValueError(f'{case}: cannot isolate width {width}: {t}')
                if width == 1 and reply['tokens'][0] != ids[i-1]:
                    raise ValueError(f'{case}: inputs differ')
                row['runs'].append({'timings': t, 'token': reply['tokens'][-1],
                                    'top': reply['completion_probabilities'][-1]['top_logprobs']})
                print(case, width, reply['tokens'][-1], 'off', ids[i], 'mtp1', other[i], flush=True)
                run.save('qwen4-widths', out)


def placement(model, names):
    # At -lv 5 every scheduler split includes the node assignments. Keep one
    # example per op and backend per graph, not the repeated rows of every layer.
    node = re.compile(r'node #\s*\d+ \(\s*(\S+?)\):.*?\[\s*(\w+)')
    for name in names:
        kind = 'placement-' + name
        v = variant(model, name)
        v.update(GGML_SCHED_DEBUG='2', args=v['args'] + '+-lv+5')
        graphs = []
        with tempfile.TemporaryDirectory() as directory:
            run.RES = pathlib.Path(directory)
            with bench.server(model, kind, v):
                gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                log = run.RES / f'gate1-{model}-{kind}.log'
                offset = log.stat().st_size
                reply = run.http_json(gate1.URL + '/completion', {
                    'prompt': 'The first five integers are 1, 2, 3,', 'n_predict': 10,
                    'temperature': 0, 'cache_prompt': False, 'ignore_eos': True})
            with log.open('rb') as f:
                f.seek(offset)
                for raw in f:
                    line = raw.decode(errors='replace').strip()
                    if '## SPLIT #0:' in line:
                        graphs.append({'counts': {}, 'examples': {}})
                    match = node.search(line)
                    if match:
                        key = ' '.join(match.groups())
                        graph = graphs[-1]
                        graph['counts'][key] = graph['counts'].get(key, 0) + 1
                        graph['examples'].setdefault(key, line[:200])
        run.RES = RES
        if not any(g['counts'] for g in graphs):
            raise RuntimeError('no scheduler assignments')
        run.save(f'{model}-{kind}', {'spec': v, 'timings': reply['timings'], 'graphs': graphs})
        print(model, name, [{k: n for k, n in g['counts'].items() if 'MUL_MAT' in k} for g in graphs], flush=True)


def main():
    run.RES = RES
    if sys.argv[1:] == ['widths']:
        return widths()
    if len(sys.argv) == 3 and sys.argv[1] == 'compare':
        return compare(sys.argv[2])
    if len(sys.argv) >= 4 and sys.argv[1] == 'placement':
        return placement(sys.argv[2], sys.argv[3:])
    if len(sys.argv) >= 5 and sys.argv[1] == 'margins':
        return margins(sys.argv[2], sys.argv[3], sys.argv[4:])
    if len(sys.argv) < 3 or sys.argv[1] not in ('mid', 'qwen4') or not set(sys.argv[2:]) <= ARGS.keys():
        sys.exit(__doc__)
    model = sys.argv[1]
    RES.mkdir(exist_ok=True)
    gate0.serve()
    run.POWER = run.Power()
    for name in sys.argv[2:]:
        kind = 'spec-' + name
        v = variant(model, name)
        out = {'model': model, 'variant': name, 'spec': v, 'started': time.strftime('%F %T'),
               'machine': parity.machine()}
        def save():
            run.save(f'{model}-{name}', out)
        faults, kills = bench.gpu_timeouts(), bench.oom_kills()
        try:
            with bench.server(model, kind, v) as srv, (RES / f'gate1-{model}-{kind}.log').open() as log:
                gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                measure(srv, log, model, name, out, save)
        except Exception as e:
            out['error'] = str(e)
            print(name, e, flush=True)
        out.update(gpu_timeouts=bench.gpu_timeouts() - faults, oom_kills=bench.oom_kills() - kills)
        save()
        if out['gpu_timeouts'] or out['oom_kills']:
            sys.exit('kernel fault; stopping')


if __name__ == '__main__':
    main()
