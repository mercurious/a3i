#!/usr/bin/env python3
"""python3 workresults.py SESSION  — offline, no inference, no execution of submitted code.

One outcome per case, never a pooled contest. Compare fixed inputs by pair,
including failures. A claim needs three completed >=512-token code replies
per arm, identical model, settings and quality, >=5% shorter generation and
the separate desktop gates. Depth means observed occupied tokens, not capacity.
"""
from collections import defaultdict
import itertools
import json
import statistics
import sys

import witness
import workguard


def phases(rows):
    out={}
    for field in ('read','generation'):
        phases=[r[field] for r in rows]
        fps=[v for p in phases for v in p['fps']]
        late=[p['chrome']['late_pct'] for p in phases if 'chrome' in p]
        out[field]=dict(fps=min(fps,default=None), windows=len(fps),late_pct=late,
                        missing_windows=sum(not p['fps'] for p in phases),
                        missing_chrome=sum('chrome' not in p for p in phases))
    return out


def groups(rows):
    bands=defaultdict(list)
    for row in rows:
        obs=row['observed']
        t=obs['timings']
        n=t['cache_n']+t['prompt_n']
        end=n+t['predicted_n']
        def level(depth):
            return max(k for k in (0,8192,16384,32768,61440) if depth>=k)
        key=str(level(n)) if level(n)==level(end) else f'{level(n)}–{level(end)} crossing'
        bands[key].append((n,end,t['predicted_n'],t['predicted_ms']))
    out={}
    for key,requests in bands.items():
        n=sum(r[2] for r in requests)
        ms=sum(r[3] for r in requests)
        out[key]=dict(tokens=n,ms=ms,rate=1000*n/ms if ms else None,ms_per_token=ms/n,
                      requests=len(requests),start=min(r[0] for r in requests),end=max(r[1] for r in requests))
    return out


def repetition(tools):
    """Count consecutive identical executed commands, not similar prose or drafts."""
    sequences=[]
    for command,items in itertools.groupby(tools,key=lambda t:t.get('command')):
        if command is None:
            continue
        group=list(items)
        if len(group)>1:
            sequences.append(dict(count=len(group),first=group[0]['at'],last=group[-1].get('ended'),
                                  first_turn=group[0]['turn'],last_turn=group[-1]['turn'],
                                  successes=sum(t.get('ok') is True for t in group),
                                  distinct_results=len({t.get('output_sha256') for t in group})))
    return max(sequences,key=lambda s:s['count'],default=None)


def case(data):
    rows=data['requests']
    tools=data.get('tools',[])
    # Pi can execute several reads at once. Union completed intervals, don't
    # claim a sum of tool durations as non-overlapping agent wall time.
    seconds=last=0
    for tool in sorted(tools,key=lambda x:x['at']):
        if 'ended' in tool:
            seconds+=max(0,tool['ended']-max(last,tool['at']))
            last=max(last,tool['ended'])
    timings=dict(data.get('timing',{}))
    receipt=workguard.OUT/data['session']/data['label']/'receipts.json'
    proof=json.loads(receipt.read_text()) if receipt.exists() else {}
    timings.update(proof.get('timing',{}))
    if 'working' in proof:
        timings['firstWorking']=proof['working']['at']
    check=proof.get('validation',data.get('validation',{}))
    return dict(label=data['label'],state=proof.get('state',data['state']),mode=data['meta']['mode'],model=data['meta']['key'],
                arm=data['meta']['arm'],agent_s=data.get('agent_wall_s'),awake_s=data.get('agent_awake_s'),
                times=timings,proof=proof,requests=len(rows),tools=len(tools),observed_tool_union_s=round(seconds,3),
                nonzero_tools=sum(t.get('ok') is False for t in tools),longest_repeat=repetition(tools),
                after_working_s=(round(data['agent_wall_s']-timings['firstWorking'],3)
                                 if 'firstWorking' in timings else None),
                queue_ms=round(sum(r['observed'].get('queue_ms',0) for r in rows),3),
                reasoning_bytes=sum(r.get('thinking_bytes',0) for r in data.get('messages',[])),
                answer_bytes=sum(r.get('answer_bytes',0) for r in data.get('messages',[])),
                retried=data.get('event_counts',{}).get('auto_retry_start',0),
                compactions=data.get('event_counts',{}).get('compaction_start',0),
                **data.get('aggregate',{}),depth_bands=groups(rows),phases=phases(rows),
                watts=data.get('work_power',{}).get('Total System Power'),supply=data.get('power'),
                other_cores=data.get('other_cpu_cores'),peak_rss_gib=data.get('peak_rss_gib'),
                least_available_gib=data.get('min_available_gib'),peak_swap_mib=data.get('peak_swap_mib'),
                digest=data.get('final_digest'),browser_attempts=len(data.get('browsers',[])),
                self_check=data.get('validation',{}).get('self'),
                independent=check.get('independent',check).get('pass'))


def pairs(runs):
    matched=defaultdict(list)
    for r in runs:
        if 'pair' in r:
            matched[r['meta']['key'],r['pair']['id']].append(r)
    for (key,ident),both in matched.items():
        if len(both)!=2:
            yield dict(model=key,id=ident,complete=False,labels=[r['label'] for r in both])
            continue
        a,b=sorted(both,key=lambda r:r['meta']['arm']!='shipped')
        if a['meta']['arm']!='shipped' or b['meta']['arm']=='shipped':
            raise ValueError('expected one shipped worker per pair')
        result=dict(model=key,id=ident,labels=[a['label'],b['label']],arm=b['meta']['arm'],first=a['pair']['first'])
        if any(len(r['requests'])!=2 for r in (a,b)):
            yield dict(result,complete=False)
            continue
        for field in ('widget','code','files'):
            if a[field]!=b[field]:
                raise ValueError(f'{ident}: differing {field}')
        for x,y in zip(a['requests'],b['requests']):
            if x['request_sha256']!=y['request_sha256']:
                raise ValueError(f'{ident}: different request bytes')
        widget=[r['requests'][0] for r in (a,b)]
        code=[r['requests'][1] for r in (a,b)]
        yield dict(result,complete=all(r['state']=='passed' for r in (a,b)),
                   widget_tps=[r['server_rate'] for r in widget],code_tps=[r['rate'] for r in code],
                   code_ms_per_token=[r['cost_ms'] for r in code],
                   code_generated=[r['observed']['timings']['predicted_n'] for r in code],
                   code_equal=code[0]['answer_sha256']==code[1]['answer_sha256'],
                   generation_s=[r['observed']['timings']['predicted_ms']/1000 for r in code],
                   fps=[r['aggregate']['worst'] for r in (a,b)],
                   desktop=[phases(r['requests']) for r in (a,b)],
                   saved_pct=100*(1-code[1]['cost_ms']/code[0]['cost_ms']))


def comparison(rows):
    groups=defaultdict(list)
    for r in rows:
        if 'arm' in r:
            groups[r['model'],r['arm']].append(r)
    for (key,arm),cases in groups.items():
        complete=[r for r in cases if r['complete']]
        out=dict(model=key,arm=arm,attempts=len(cases),qualified=len(complete))
        if complete:
            for field in ('widget_tps','code_tps','code_ms_per_token','generation_s'):
                out[field]=[statistics.median(r[field][i] for r in complete) for i in (0,1)]
            a,b=out['code_ms_per_token']
            out.update(saved_pct=100*(1-b/a),saved_ms=a-b,remaining_25_ms=b-40,remaining_30_ms=b-1000/30,
                       both_orders={r['first']==r['labels'][0] for r in complete}=={True,False},
                       same_answers=all(r['code_equal'] for r in complete))
        yield out


def main(session):
    root=workguard.OUT/witness.identifier(session)
    runs=[json.loads(p.read_text()) for p in sorted(root.glob('*/result.json'))]
    trials=[case(r) for r in runs if r['meta']['mode'] in ('devops','coding','creative')]
    paired=list(pairs(runs))
    summary=dict(trials=trials,pairs=paired,medians=list(comparison(paired)))
    workguard.save(root/'summary.json',summary)
    for row in trials:
        print(row['label'],row['state'],row['agent_s'],row.get('rate'),row.get('worst'),row.get('depth'))
    for row in summary['medians']:
        print(row)


if __name__=='__main__':
    if len(sys.argv)!=2:
        sys.exit(__doc__)
    main(sys.argv[1])
