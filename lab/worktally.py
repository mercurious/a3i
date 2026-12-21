#!/usr/bin/env python3
"""python3 worktally.py SESSION LABEL — offline, on the traced private MTP profile only.

Use the actual generation interval, complete CPU graph envelopes and native
accept/proposal counts. Report unmatched graph shapes, not inferred passes.
Within an envelope measure each node from earliest entry to latest finish;
the remainder includes synchronization. A weight union is not DRAM traffic.
Do not add the proposal timer to wall time. No throughput verdict from tracing.
"""
from collections import Counter, defaultdict
import gzip
import json
import shutil
import struct
import sys

import witness
import workcycles
import workguard

GRAPH=struct.Struct('<4Q')
NODE=struct.Struct('<3Q6i32s')


def read(f, shortlist):
    previous=0
    while head:=f.read(GRAPH.size):
        start,end,threads,n=GRAPH.unpack(head)
        if not previous<=start<=end or not 1<=threads<=6 or n>=100000:
            raise ValueError('unordered CPU graph or unexpected worker count')
        previous=end
        cursor=start
        groups=defaultdict(Counter)
        heads=[]
        panels=[]
        routes=Counter()
        block=f.read(n*NODE.size)
        if len(block)!=n*NODE.size:
            raise ValueError('truncated graph')
        for a,b,size,k,m,width,selected,distinct,_,op in NODE.iter_unpack(block):
            if not cursor<=a<=b<=end:
                raise ValueError('overlapping CPU node envelopes')
            cursor=b
            name=op.split(b'\0')[0].decode()
            if name.startswith('routed '):
                routes[width]+=1
            if name.startswith('dense ') and m==248320:
                heads.append(width)
                name='output '+name.split()[1]
            elif shortlist and name=='dense q6_K' and k==2048 and width==1 and m in (49152,1024):
                # work-head.h makes two views of the same proposal projection.
                panels.append(m)
                name='shortlist output q6_K'
            groups[name].update(ns=b-a,unique=size*distinct,selected=size*selected,nodes=1)
        groups['between nodes']['ns']=end-start-sum(c['ns'] for c in groups.values())
        yield start,end,threads,heads,routes,groups,panels


def summarize(f,request,account,shortlist):
    a,b=[round(t*1e9) for t in request['generation']['span']]
    roles=defaultdict(Counter)
    shapes=Counter()
    counters=defaultdict(Counter)
    timeline=[]
    omitted=0
    # The governor observes the response *after* generation. The true
    # start is bounded by request start + read and response end − generation.
    earliest=a-round(account['outside_ms']*1e6)
    for start,end,threads,heads,routes,groups,panels in read(f,shortlist):
        if start<earliest or end>b:
            omitted+=1
            continue
        if panels:
            if sorted(panels)!=[1024,49152] or heads or routes!={1:3}:
                raise ValueError('incomplete or misplaced shortlist projection')
            heads.append(1)
        if len(heads)>1 or len(routes)>1:
            raise ValueError('unexpected projection or route layout')
        width=next(iter(routes),0)
        products=sum(routes.values())
        if products==120 and heads==[width]:
            role='target' if width>1 else 'serial tail'
        elif products==3 and heads==[1] and width==1:
            role='draft'
            if shortlist and not panels:
                raise ValueError('expected the two-range proposal graph')
        elif products==3 and heads==[0]:
            role='catch-up'
        else:
            raise ValueError(f'unknown generation graph: {products} products, {width} positions, heads {heads}')
        label=f'{role} · {threads} threads · route {products}×{width} · output {heads[0] if heads else 0}'
        shapes[label]+=1
        dt=end-start
        roles[role].update(graphs=1,ns=dt)
        for name,count in groups.items():
            counters[role+' / '+name].update(count)
        timeline.append(dict(start_us=round((start-a)/1000),ms=dt/1e6,shape=label))
    cycles=account['accept_calls']
    if (not cycles or roles['target']['graphs']!=cycles or roles['draft']['graphs']!=account['proposed']
            or roles['serial tail']['graphs']!=account['residual_tokens']
            or roles['catch-up']['graphs']!=cycles+roles['serial tail']['graphs']):
        raise ValueError('native draft and target counts do not reconcile')
    outside=(b-a)-sum(v['ns'] for v in roles.values())
    if outside<0 or abs(account['generation_ms']-(b-a)/1e6)>.01:
        raise ValueError('trace and generation clocks disagree')
    result={}
    for key,c in sorted(counters.items(),key=lambda pair:-pair[1]['ns']):
        row=dict(nodes=c['nodes'],ms_per_call=c['ns']/cycles/1e6)
        if c['selected']:
            row.update(selected_MB=c['selected']/cycles/1e6,unique_MB=c['unique']/cycles/1e6)
        result[key]=row
    return dict(accept_calls=cycles,delivered=account['delivered'],accepted=account['accepted'],
                proposed=account['proposed'],residual_tokens=account['residual_tokens'],
                ms_per_call=account['generation_ms']/cycles,outside_graph_ms_per_call=outside/cycles/1e6,
                draft_timer_ms_per_call=account['draft_call_ms']/cycles,
                roles={k:dict(graphs=v['graphs'],ms_per_call=v['ns']/cycles/1e6) for k,v in roles.items()},
                start_uncertainty_ms=account['outside_ms'],shapes=shapes,groups=result,graphs_excluded=omitted,timeline=timeline)


def main(session,label):
    root=workguard.OUT/witness.identifier(session)/witness.identifier(label)
    data=json.loads((root/'result.json').read_text())
    if (data['state']!='passed' or data['meta']['mode']!='profile' or 'work-tally.patch' not in data['overlay']['patch']
            or data['agreement']['first_difference'] is not None):
        raise ValueError('need a qualified matching cycle trace')
    request,=data['requests']
    path=root/'passes.bin.gz'
    if not path.exists():
        with (witness.directory(session)/label/'passes.bin').open('rb') as src,gzip.open(path,'xb',compresslevel=3) as dst:
            shutil.copyfileobj(src,dst)
    workcycles.cycles(session,label)
    account,=json.loads((root/'cycles.json').read_text())
    with gzip.open(path,'rb') as f:
        result=summarize(f,request,account,'work-head.patch' in data['overlay']['verifier']['patch'])
    workguard.save(root/'breakdown.json',result)
    print(result['shapes'])
    print(result['roles'],'outside',result['outside_graph_ms_per_call'])
    for key,row in list(result['groups'].items())[:15]:
        print(key,row)


if __name__=='__main__':
    if len(sys.argv)!=3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
