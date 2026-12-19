#!/usr/bin/env python3
"""python3 b7_boundary.py LABEL WIDTH_CHECK

Exercise 63/64/511/512 before the four-token tail in the selected worker.
Require no paced submits below 64 and actual paced work at the other three
widths. Inspect the server's checkpoint and control deltas, not speed.
"""
import json
import re
import sys

import b7_profile
import b7_router as svc
import bench
import gate1
import gate2
import progress
import run

MODEL = 'qwen38'
WIDTHS = (63, 64, 511, 512)


def main(label, checked):
    prior = json.loads((run.LAB / 'results/b7' / checked / 'widths.json').read_text())
    root, = (svc.BUILDS[k] for k in ('dense', 'preview', 'agent') if k in prior)
    data = svc.begin(label, [MODEL], len(WIDTHS), root)
    check, = prior['runs']
    if ('error' in check or not check.get('cpu') or check.get('passed') != 33 * len(prior['widths']) or
            not set(WIDTHS[1:]).issubset(prior['widths']) or prior[root.name] != data['build']):
        raise RuntimeError('need matching CPU checks for all three offloaded widths')
    data['checked'] = checked

    def probe(row):
        row['probes'] = []
        with svc.router(data, row, root, True) as proc:
            pid = svc.load(data, row, proc.pid, MODEL, 64)
            if run.mapped(pid) != check['mapped'] or run.mapped(pid, ('libggml-cpu-',)) != check['cpu']:
                raise RuntimeError('not the tested driver or Vulkan backend')
            name = bench.router_name(MODEL)
            source = run.http_json(svc.GOV + '/tokenize', dict(model=name, content=run.prompt_text(4000),
                                                             add_special=True))['tokens']
            for width in WIDTHS:
                b7_profile.watched()
                b7_profile.check(data)
                progress.note(f'Checking the actual offload boundary · {width} + 4 tokens, no cache')
                body = dict(model=name, prompt=source[:width+4], cache_prompt=False,
                            temperature=0, n_predict=1, return_tokens=True)
                before = gate1.pace_read()
                reply = run.http_json(svc.GOV + '/completion', body, timeout=120)
                delta = gate2.pace_counts(before)
                progress.step()
                event = run.http_json(svc.GOV + '/a3i/requests')['requests'][-1]
                t = reply['timings']
                row['probes'].append(dict(width=width, observed=event, tokens=reply['tokens'], **delta))
                print(width, event.get('checkpoints'), delta, flush=True)
                if ((t['cache_n'], t['prompt_n'], t['predicted_n']) != (0, width+4, 1)
                        or width not in event['checkpoints'] or bool(delta['submits']) != (width >= 64)):
                    raise RuntimeError(f'unexpected work for width {width}')
            svc.unload(data, MODEL, pid)

    b7_profile.capture(data, 'boundary', 'boundary', probe)


if __name__ == '__main__':
    if len(sys.argv) != 3 or not all(re.fullmatch(r'\w[\w-]*', arg) for arg in sys.argv[1:]):
        sys.exit(__doc__)
    main(*sys.argv[1:])
