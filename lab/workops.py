#!/usr/bin/env python3
"""python3 workops.py SESSION LABEL BUILD [--stream|--clusters|--columns|--attention|--gqa|--head|--quad CONTROL|--routed CONTROL PROFILE]

Compare single-column ARM results against the actual release module, including
noncontiguous activations, unaligned tails, routed and skipped ids and scales.
Require byte equality before any kernel timings. A streaming microbenchmark
measures payload rate, never a full model speed or the desktop gate.
"""
from collections import Counter, defaultdict
import gzip
import json
import os
import resource
import statistics
import struct
import subprocess
import sys
import time

import b7_router as svc
import bench
import run
import witness
import workbuild
import workguard
import worktrace


def validate(root):
    manifest=json.loads((root/'build.json').read_text())
    for kind,folder in [('patch',run.LAB/'perop'),('headers',run.LAB)]:
        if not all(run.sha256(folder/f)==digest for f,digest in manifest[kind].items()):
            raise RuntimeError(f'changed {kind} for {root.name}')
    if (manifest['cpu']!=run.sha256(root/'bin'/workbuild.CPU) or
            manifest['shipped_cpu']!=run.sha256(svc.SHIPPED/'bin'/workbuild.CPU)):
        raise RuntimeError('wrong CPU image')
    return manifest


def replay(g,label):
    """Four adjacent serial samples, never a draft trajectory or a throughput estimate."""
    root=g.results.parent/witness.identifier(label)
    profile=json.loads((root/'result.json').read_text())
    if (profile['state']!='passed' or profile['meta']['key']!='qwen4'
            or 'work-trace.patch' not in profile['overlay']['patch']):
        raise ValueError('expected the shipped decode trace')
    a,b=profile['requests'][0]['generation']['span']
    steps=[]
    with gzip.open(root/'decode.bin.gz') as f:
        for start,end,_,nodes in worktrace.graphs(f):
            if a*1e9<=end<=b*1e9:
                steps.append([n for n in nodes if n['op']=='MUL_MAT_ID'])
    if len(steps)!=64 or any(len(s)!=120 for s in steps):
        raise ValueError('need all 64 graphs of the fixed serial replay')
    cases=defaultdict(list)
    for i in range(0,len(steps),4):
        for group in zip(*steps[i:i+4]):
            key,={(n['dtype'],n['k'],n['m']) for n in group}
            route=[x for n in group for x in n['ids']]
            if len(route)!=32 or min(route)<0 or max(route)>=256:
                raise ValueError('unexpected routes')
            cases[key].append(route)
    path=g.t.root/'routes.bin'
    histograms={}
    with path.open('xb') as f:
        for key in [('q4_K',2048,512),('q5_K',2048,512),('q5_K',512,2048),('q6_K',512,2048)]:
            rows=cases[key]
            if len(rows)<96:
                raise ValueError('missing recorded expert choices')
            hits=Counter()
            for i in range(96):
                ids=rows[i*len(rows)//96]
                hits.update(Counter(ids).values())
                f.write(struct.pack('<32i',*ids))
            histograms[str(key)]=hits
    g.data['routes']=dict(label=label,cases=96,sha256=run.sha256(path),hits=histograms)


def run_case(g,exe,root,label,action,ref=None,cores=None):
    g.check()
    lib=root/'bin'
    cmd=[exe,action]+([ref] if ref else [])
    if action=='routed':
        cmd.append(g.t.root/'routes.bin')
    log=g.results/(label+'.log')
    env=dict(os.environ,LD_LIBRARY_PATH=str(lib))
    if cores:
        env.update(OMP_PROC_BIND='close', OMP_PLACES=','.join('{%d}'%i for i in cores))
    before=resource.getrusage(resource.RUSAGE_CHILDREN)
    start, busy=time.monotonic(),bench.busy_seconds()
    with log.open('x') as f, g.blocking():
        p=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=45,env=env)
    seconds=time.monotonic()-start
    after=resource.getrusage(resource.RUSAGE_CHILDREN)
    own=after.ru_utime-before.ru_utime+after.ru_stime-before.ru_stime
    g.cpu+=own
    g.data.setdefault('conditions',{})[label]=dict(seconds=seconds,child_cores=own/seconds,
                                                 other_cores=(bench.busy_seconds()-busy-own)/seconds)
    if p.returncode:
        raise RuntimeError(f'{action} exited {p.returncode}: {log}')
    first,*lines=log.read_text().splitlines()
    if first!='CPU '+str(lib/workbuild.CPU):
        raise RuntimeError('unexpected loaded ARM module: '+first)
    if ref:
        status,count=lines[0].split()
        if status!=('recorded' if action in ('record','single','serial-attention','full-head') else 'matched') or int(count)<1:
            raise RuntimeError('missing reference comparison')
        return int(count)
    where,*placement=lines.pop(0).split()
    measured=list(map(int,placement))
    if where!='placement' or (cores and measured!=cores):
        raise RuntimeError(f'wrong worker placement: {measured} instead of {cores}')
    g.data['conditions'][label]['cpus']=measured
    rows={}
    for line in lines:
        dtype,k,m,top,size,us,speed=line.split()
        if action=='gqa':
            rows[f'{k} channels {m} positions window={top}']=dict(us=float(us))
        else:
            rows[f'{dtype} {k}x{m} top={top}']=dict(weight_bytes=int(size),us=float(us),GBs=float(speed))
    if len(rows)!={'gqa':5,'quad':8,'stream':13,'routed':4}[action]:
        raise RuntimeError('incomplete stream cases')
    return rows


def main(session,label,build,mode,control=None,profile=None):
    root=workbuild.BASE/'deps/work'/witness.identifier(build)
    with workguard.action(session,label,mode='qualify',arm=build,limit=180) as g:
        t=g.t
        t.start()
        t.update(action='Verifying CPU module and source hashes')
        g.data['build']=validate(root)
        src=run.LAB/'workops.c'
        ggml=workbuild.SOURCE/'ggml'
        exe=t.root/'workops'
        command=['clang','-std=gnu11','-O3','-Wall','-Wextra','-Werror','-fopenmp=libomp',
                 '-march=armv8.2-a+dotprod+fp16',f'-I{ggml}/include',f'-I{ggml}/src',str(src),
                 '-o',str(exe),'-L'+str(svc.SHIPPED/'bin'),'-l:'+workbuild.CPU,'-lggml-base','-ldl']
        subprocess.run(command,check=True,timeout=20)
        g.data.update(command=command,source=run.sha256(src),checker=run.sha256(exe))
        ref=t.root/'release.f32'
        if mode=='--head':
            t.update(action='Comparing the draft row slices against every original score')
            count=run_case(g,exe,svc.SHIPPED,'release','full-head',ref)
            if count!=2*248320 or run_case(g,exe,root,'candidate','short-head',ref)!=count:
                raise RuntimeError('incomplete proposal score comparison')
            g.data.update(matches=count,reference=run.sha256(ref),head=run.sha256(run.LAB/'work-head.h'))
            t.emit('check','Two full projections: retained scores bitwise equal, every excluded score −∞.',**{'pass':True})
            workguard.save(t.root.parent/(build+'-head.json'),dict(label=t.id,backend=g.data['build']['cpu'],
                           matches=count,header=g.data['head']))
            print(count,'proposal scores checked',flush=True)
            return
        t.update(action='Comparing every output bit of dense and routed products')
        deep=mode in ('--attention','--gqa','--quad','--routed')
        serial=deep or mode=='--columns'
        g.data.update(serial_columns=serial,attention=deep)
        if deep:
            record,check='serial-attention','verify-attention'
        else:
            record,check=('single','columns') if serial else ('record','check')
        count=run_case(g,exe,svc.SHIPPED,'release',record,ref)
        if count!=run_case(g,exe,root,'candidate',check,ref):
            raise RuntimeError('different output counts')
        g.data.update(matches=count,reference=run.sha256(ref))
        t.emit('check',f'{count:,} bitwise matches including tails, scaling, skipped and repeated experts.',**{'pass':True})
        print(count,'bitwise matches',flush=True)
        workguard.save(t.root.parent/(build+'-cpu-check.json'),dict(label=t.id,backend=g.data['build']['cpu'],matches=count))
        if not mode or mode in ('--columns','--attention'):
            return
        g.data['rounds']=[]
        cpu={'shipped':svc.SHIPPED,build:root}
        layouts={}
        action='stream'
        if mode=='--gqa':
            action='gqa'
        if mode in ('--quad','--routed'):
            action=mode[2:]
            if profile:
                replay(g,profile)
            prior=root.parent/witness.identifier(control)
            g.data['control']=validate(prior)
            receipt=json.loads((t.root.parent/(control+'-cpu-check.json')).read_text())
            if control==build or receipt['backend']!=g.data['control']['cpu']:
                raise ValueError('need the checked parent CPU implementation')
            cpu={control:prior,build:root}
        if mode=='--clusters':
            # The trace observed four Firestorms on one cluster and two on
            # the other. Change only the split of those six workers.
            layouts={'4+2':[2,3,4,5,8,9],'3+3':[2,3,4,6,8,9]}
            cpu={key:root for key in layouts}
        for i,order in enumerate([list(cpu),list(reversed(cpu)),list(cpu)]):
            pair={}
            for arm in order:
                name=f'{i+1}-{arm}'
                t.update(action='Six-thread streaming graph · '+name)
                pair[arm]=run_case(g,exe,cpu[arm],name,action,cores=layouts.get(arm))
            g.data['rounds'].append(pair)
        summary=g.data['medians']={}
        for op in g.data['rounds'][0][next(iter(cpu))]:
            summary[op]=[statistics.median(r[arm][op]['us'] for r in g.data['rounds']) for arm in cpu]
            a,b=summary[op]
            print(op,a,b,f'{(1-b/a)*100:+.1f}%')
            t.emit('check',f'{op}: {a:.2f} → {b:.2f} µs ({(1-b/a)*100:+.1f}% saved)',title='Streaming CPU graph')


if __name__=='__main__':
    if (len(sys.argv)==6 and sys.argv[4]=='--quad') or (len(sys.argv)==7 and sys.argv[4]=='--routed'):
        main(*sys.argv[1:])
    elif len(sys.argv) in (4,5) and sys.argv[4:] in ([],['--stream'],['--clusters'],['--columns'],['--attention'],['--gqa'],['--head']):
        main(*sys.argv[1:4],sys.argv[4] if len(sys.argv)==5 else None)
    else:
        sys.exit(__doc__)
