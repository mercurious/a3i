#!/usr/bin/env python3
"""python3 b6_log.py results/b7/LABEL/{replay or context}.json ... > turns.jsonl

Gate 4, offline: one line per observed request, no message text or ids.
Keep a failed reply, or a failed run with no reply. A matching position
not reused costs a read; a change from the previous *input* is not a miss
on the state chosen by the server. No speed verdict from a cache fraction.
Frame bars: >=118 FPS worst, <=1.1% late Chrome frames while reading.
No eligible phase window is null, not a pass.
"""
import json
from pathlib import Path
import sys


def records(path):
    data = json.loads(path.read_text())
    row, = data['runs']
    common = dict(run=path.parent.name, scroll=data['scroll'], power=data['power'])
    if not row['turns']:
        yield dict(common, error=row['error'])
        return
    for name, r in row['turns'].items():
        e, t = r['observed'], r['timings']
        if (e['read'] + e['reused'] != e['input'] or e['input'] != r['input_n'] or
                e['reused'] != t['cache_n'] or e['read'] != t['prompt_n'] or
                not e['reused'] <= e['matched'] <= e['input']):
            raise ValueError(f'{path}: {name}: inconsistent cache accounting')
        read, gen = r.get('prefill', {}), r.get('decode', {})
        yield dict(common, turn=name, model=e['model'], started=e['started'], correct=r['correct'],
                   input=e['input'], previous_input_common=r['previous_input_common'],
                   source=e['source'], reason=e['reason'], matched=e['matched'], reused=e['reused'],
                   reread=e['matched'] - e['reused'], read=e['read'], generated=t['predicted_n'],
                   queue_ms=e['queue_ms'], first_token_ms=round(1000 * r['first_token_s'], 3),
                   visible_ms=round(1000 * r['first_delta_s'], 3), end_ms=round(1000 * r['wall_s'], 3),
                   read_ms=t['prompt_ms'], generation_ms=t['predicted_ms'],
                   read_tps=round(t['prompt_per_second'], 3), generation_tps=round(t['predicted_per_second'], 3),
                   read_submits=read.get('submits'), read_fps=min(read.get('gears_fps_windows', []), default=None),
                   generation_fps=min(gen.get('gears_fps_windows', []), default=None),
                   late_pct=read.get('chrome', {}).get('late_pct'), available_gb=r['mem_available_gb'],
                   swap_mib=r['swap_mib'])


if __name__ == '__main__':
    if not sys.argv[1:]:
        sys.exit(__doc__)
    for source in sys.argv[1:]:
        for item in records(Path(source)):
            print(json.dumps(item, separators=(',', ':'), allow_nan=False))
