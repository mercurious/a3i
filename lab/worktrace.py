#!/usr/bin/env python3
"""python3 worktrace.py SESSION LABEL  — account for a completed 65-token trace.

Wall is the non-overlapping interval from the first worker entering a node
through the last finishing it, then the gap to the next first entry. Internal
barrier time and scheduling slack are means over workers, NOT additional wall.
Payload is logical weight bytes, not a DRAM counter. The first target sample
comes from prefill. Require all 64 generation graphs and the pinned CPU ABI.
"""
from collections import Counter, defaultdict
import gzip
import json
import shutil
import statistics
import struct
import sys

import witness
import workguard

HEAD = struct.Struct('<3Q')
WORKER = struct.Struct('<QQiiii')
NODE = struct.Struct('<Qiiii32s16s48s16i18Q')
THREADS = 6


def graphs(f):
    while header:=f.read(HEAD.size):
        start,end,n = HEAD.unpack(header)
        cpus = [WORKER.unpack(f.read(WORKER.size)) for _ in range(THREADS)]
        if not 0 < n < 100000 or start>=end:
            raise ValueError('bad graph header')
        nodes = []
        for _ in range(n):
            size,i,k,m,top,op,dtype,name,*values = NODE.unpack(f.read(NODE.size))
            op,dtype,name = (s.split(b'\0')[0].decode() for s in (op,dtype,name))
            stamps = values[16:]
            first = min(stamps[0::3])
            last = max(stamps[1::3])
            wall = last-first
            if not start<=first<=last<=end or not all(0<=b<=z-a for a,z,b in zip(stamps[::3],stamps[1::3],stamps[2::3])):
                raise ValueError(f'bad work interval {i}')
            mean = (sum(stamps[1::3])-sum(stamps[::3]))/THREADS
            internal = sum(stamps[2::3])/THREADS
            row = dict(i=i,op=op,dtype=dtype,k=k,m=m,name=name,ids=values[:top],first=first,last=last,
                       weight=size, span=wall, internal=internal, slack=wall-mean, work=mean-internal, gap=0)
            if nodes:
                prev=nodes[-1]
                if first<prev['last']:
                    raise ValueError('overlapping graph nodes')
                prev['gap']=first-prev['last']
            nodes.append(row)
        yield start,end,cpus,nodes


def kind(node):
    op=node['op']
    if op=='MUL_MAT_ID':
        return 'routed '+node['dtype']
    if op=='MUL_MAT':
        return 'dense '+node['dtype']
    return op


def totals(sums,n):
    out={}
    for key,c in sorted(sums.items(),key=lambda x:-x[1]['span']):
        item = {k+'_ms':round(c[k]/1e6/n,5) for k in ('span','work','internal','slack','gap')}
        item.update(nodes=c['nodes']/n,MB=round(c['weight']/1e6/n,3),
                    payload_GBs=round(c['weight']/c['span'],3) if c['weight'] and c['span'] else None)
        out[key]=item
    return out


def analyze(f,request):
    t=request['observed']['timings']
    a,b=request['generation']['span']
    by_kind,by_shape=defaultdict(Counter),defaultdict(Counter)
    per_graph=[]
    cpu=Counter()
    locations=Counter()
    routes=[]
    frames=0
    for start,end,workers,nodes in graphs(f):
        frames+=1
        if not a*1e9<=end<=b*1e9:
            continue
        layer={}
        for _,ns,first,last,switches,moved in workers:
            cpu.update(ns=ns,switches=switches,moved=moved)
            locations[first]+=1
        sums=Counter()
        for row in nodes:
            key=kind(row)
            counts={k:row[k] for k in ('span','work','internal','slack','gap','weight')}
            counts['nodes']=1
            sums.update(counts)
            by_kind[key].update(counts)
            if row['weight']:
                by_shape[f"{key} {row['k']}x{row['m']}"].update(counts)
            if row['ids']:
                if any(x<0 for x in row['ids']) or len(set(row['ids']))!=len(row['ids']):
                    raise ValueError('expected distinct active experts')
                layer[row['i']] = set(row['ids']),row['weight']//len(row['ids'])
        routes.append(layer)
        if sums['span']+sums['gap']!=nodes[-1]['last']-nodes[0]['first']:
            raise ValueError('timeline is incomplete')
        per_graph.append(dict(graph_ms=round((end-start)/1e6,5),
                         **{k+'_ms':round(sums[k]/1e6,5) for k in ('work','internal','slack','span','gap')},
                         active_MB=round(sums['weight']/1e6,3),nodes=sums['nodes']))
    n=len(per_graph)
    if n!=t['predicted_n']-1 or n!=64:
        raise ValueError(f'{n} generation graphs from {frames}; expected 64')
    summary={key:round(statistics.mean(row[key] for row in per_graph),5) for key in per_graph[0]}
    summary.update(instrumented_ms=t['predicted_ms']/n,
                   outside_graph_ms=round(t['predicted_ms']/n-summary['graph_ms'],4),
                   cpu_cores=round(cpu['ns']/1e6/sum(g['graph_ms'] for g in per_graph),3))
    overlap={}
    # Adjacent actual single-token routes, not claims about a hypothetical verifier's logits.
    for width in (2,3,4):
        requested=unique=0
        for j in range(n-width+1):
            batch=routes[j:j+width]
            for i,(ids,size) in batch[0].items():
                requested += len(ids)*size*width
                unique += len(set.union(*(r[i][0] for r in batch)))*size
        if requested:
            overlap[width]=dict(share_saved=1-unique/requested, weight_multiple=unique*width/requested)
    return dict(graphs=n,total_graphs=frames,summary=summary,by_kind=totals(by_kind,n),by_shape=totals(by_shape,n),
                cpu_start_counts=locations,switches=cpu['switches'],changed_core=cpu['moved'],
                routed_overlap=overlap,per_graph=per_graph)


def main(session,label):
    root=workguard.OUT/witness.identifier(session)/witness.identifier(label)
    data=json.loads((root/'result.json').read_text())
    if data['state']!='passed' or data['meta']['mode']!='profile':
        raise ValueError('not a completed profile')
    request,=data['requests']
    path=root/'decode.bin.gz'
    if not path.exists():
        with (witness.directory(session)/label/'decode.bin').open('rb') as src, gzip.open(path,'xb',compresslevel=3) as dst:
            shutil.copyfileobj(src,dst)
    with gzip.open(path,'rb') as f:
        result=analyze(f,request)
    workguard.save(root/'profile.json',result)
    print(result['summary'])
    for group,row in list(result['by_kind'].items())[:15]:
        print(group,row)
    print('CPU starts',result['cpu_start_counts'],'routed weights',result['routed_overlap'])


if __name__=='__main__':
    if len(sys.argv)!=3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
