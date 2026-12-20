#!/usr/bin/env python3
"""python3 workops.py SESSION LABEL BUILD [--stream]

Compare single-column ARM results against the actual release module, including
noncontiguous activations, unaligned tails, routed and skipped ids and scales.
Require byte equality before any kernel timings. A streaming microbenchmark
measures payload rate, never a full model speed or the desktop gate.
"""
import json
import os
import statistics
import subprocess
import sys

import b7_router as svc
import run
import witness
import workbuild
import workguard


def validate(root):
    manifest=json.loads((root/'build.json').read_text())
    for kind,folder in [('patch',run.LAB/'perop'),('headers',run.LAB)]:
        if not all(run.sha256(folder/f)==digest for f,digest in manifest[kind].items()):
            raise RuntimeError(f'changed {kind} for {root.name}')
    if (manifest['cpu']!=run.sha256(root/'bin'/workbuild.CPU) or
            manifest['shipped_cpu']!=run.sha256(svc.SHIPPED/'bin'/workbuild.CPU)):
        raise RuntimeError('wrong CPU image')
    return manifest


def run_case(g,exe,root,label,action,ref=None):
    g.check()
    lib=root/'bin'
    cmd=[exe,action]+([ref] if ref else [])
    log=g.results/(label+'.log')
    with log.open('x') as f, g.blocking():
        p=subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,timeout=45,
                         env=dict(os.environ,LD_LIBRARY_PATH=str(lib)))
    if p.returncode:
        raise RuntimeError(f'{action} exited {p.returncode}: {log}')
    first,*lines=log.read_text().splitlines()
    if first!='CPU '+str(lib/workbuild.CPU):
        raise RuntimeError('unexpected loaded ARM module: '+first)
    if ref:
        status,count=lines[0].split()
        if status!=('recorded' if action=='record' else 'matched') or int(count)<1:
            raise RuntimeError('missing reference comparison')
        return int(count)
    rows={}
    for line in lines:
        dtype,k,m,top,size,us,speed=line.split()
        rows[f'{dtype} {k}x{m} top={top}']=dict(weight_bytes=int(size),us=float(us),GBs=float(speed))
    if len(rows)!=12:
        raise RuntimeError('incomplete stream cases')
    return rows


def main(session,label,build,stream):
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
        t.update(action='Comparing every output bit of dense and routed products')
        count=run_case(g,exe,svc.SHIPPED,'release','record',ref)
        if count!=run_case(g,exe,root,'candidate','check',ref):
            raise RuntimeError('different output counts')
        g.data.update(matches=count,reference=run.sha256(ref))
        t.emit('check',f'{count:,} bitwise matches including tails, scaling, skipped and repeated experts.',**{'pass':True})
        print(count,'bitwise matches',flush=True)
        workguard.save(t.root.parent/(build+'-cpu-check.json'),dict(label=t.id,backend=g.data['build']['cpu'],matches=count))
        if not stream:
            return
        g.data['rounds']=[]
        cpu={'shipped':svc.SHIPPED,build:root}
        for i,order in enumerate([list(cpu),list(reversed(cpu)),list(cpu)]):
            pair={}
            for arm in order:
                name=f'{i+1}-{arm}'
                t.update(action='Six-thread streaming graph · '+name)
                pair[arm]=run_case(g,exe,cpu[arm],name,'stream')
            g.data['rounds'].append(pair)
        summary=g.data['medians']={}
        for op in g.data['rounds'][0]['shipped']:
            summary[op]=[statistics.median(r[arm][op]['us'] for r in g.data['rounds']) for arm in cpu]
            a,b=summary[op]
            print(op,a,b,f'{(1-b/a)*100:+.1f}%')
            t.emit('check',f'{op}: {a:.2f} → {b:.2f} µs ({(1-b/a)*100:+.1f}% saved)',title='Streaming CPU graph')


if __name__=='__main__':
    if len(sys.argv) not in (4,5) or sys.argv[4:] not in ([],['--stream']):
        sys.exit(__doc__)
    main(*sys.argv[1:4],bool(sys.argv[4:]))
