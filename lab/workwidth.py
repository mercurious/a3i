#!/usr/bin/env python3
"""python3 workwidth.py SESSION LABEL GREEDY_LABEL [--boundary | --locate|--rollback|--rollback3 WIDTH_LABEL]

Diagnostic on the qualified Qwen4 host worker's libraries, not an endpoint
or an application-speed result. Reuse b8.cpp's restore and every-position
logit comparison at the actual 65,536 capacity. Same first 16 greedy ids as
the private governor replay. No draft or GPU placement experiment. A pass
must fit the delivered-token target even before draft and rejection costs.
--locate: compare only first-token activations after the same checkpoint.
Require unobserved logits unchanged by observation and by a different suffix.
--rollback or --rollback3: after a three- or four-position verification,
require live, serialized and serial logits to agree on a new continuation
after every valid trim, and reject invalid trims.
--boundary: advance 32 genuine greedy positions, then check all logits while
the padded KV length first switches from the head to the split reduction.
"""
from collections import Counter
import gzip
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

import activity
import b7_profile
import b7_router as svc
import b8
import bench
import gate1
import progress
import run
import witness
import workbuild
import workguard
import workops

WIDTHS = (1,2,3,4,8,16)


def layout(path):
    # Read only nodes from the measured graphs, after the explicit marker.
    node = re.compile(r'node #\s*\d+ \(\s*(MUL_MAT(?:_ID)?)\): .*?\[\s*(\w+) [^\]]*\] use=\d+,c=1:')
    result={}
    width=None
    with path.open(errors='replace') as f:
        for line in f:
            if line.startswith('verify width '):
                width=int(line.split()[-1])
                result[width]=Counter()
            elif width and (m:=node.search(line)):
                result[width][m[2]+' '+m[1]]+=1
    return result


def drift(path):
    out={str(w):dict(compared=0,exact=0,unpaired=0,first={}) for w in (2,4)}
    with path.open(errors='replace') as f:
        for line in f:
            if line.startswith('unpaired '):
                out[line.split()[1]]['unpaired']+=1
            if not line.startswith('drift '):
                continue
            _,w,n,changed,d,rms,name=line.rstrip().split(maxsplit=6)
            row=out[w]
            row['compared']+=1
            row['exact']+=int(changed)==0
            for threshold in (0,.0001,.01,.1,1):
                if float(d)>threshold:
                    row['first'].setdefault(str(threshold),dict(node=name,n=int(n),changed=int(changed),
                                                               max_abs=float(d),rms=float(rms)))
    return out


def target(g, lib, exe, inputs, n, expected, phase):
    g.check()
    debug=phase=='layout'
    t=g.t
    log=g.results/(phase+'.log')
    raw=g.results/(phase+'.txt')
    env=dict(os.environ, **b7_profile.PACE, LD_LIBRARY_PATH=str(lib),GGML_OP_OFFLOAD_MIN_BATCH='512',
             GGML_VK_PACE_CTL=str(gate1.CTL))
    if g.data['balanced']:
        env.update(OMP_PROC_BIND='close', OMP_PLACES=','.join('{%d}'%i for i in workguard.placement()))
    if debug:
        env['GGML_SCHED_DEBUG']='2'
    gate1.CTL.unlink(missing_ok=True)
    args=[str(exe),str(lib),str(run.MODELS['qwen4']),'host',phase,str(n),str(bench.CTX),str(g.data['split'])]
    detail=g.data[phase]=dict(args=args,rounds=[])
    t.update(action='Loading pinned host weights · '+phase)
    progress.server(log)
    with log.open('x') as err,raw.open('x') as out,activity.native() as publish,subprocess.Popen(args,env=env,stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,stderr=err,text=True) as proc:
        try:
            with g.blocking():
                proc.stdin.write(' '.join(map(str,inputs))+'\n')
                proc.stdin.flush()
                line=proc.stdout.readline()
                out.write(line)
                if not line.startswith('ready 248320 '):
                    raise RuntimeError('no Qwen4 checkpoint; see '+log.name)
                publish('Writing')
                _,_,size,first=line.split()
                detail.update(first=int(first),checkpoint_bytes=int(size),libs=run.mapped(proc.pid,svc.LIBS))
                if int(first)!=expected[0] or detail['libs'].get(str(lib/workbuild.CPU))!=g.data['build']['cpu']:
                    raise RuntimeError('wrong first token or CPU backend')
                if ('queue global priority LOW' not in log.read_text(errors='replace')
                        or any(detail['libs'].get(path)!=value for path,value in g.data['expected_libs'].items())):
                    raise RuntimeError('LOW missing or driver or libraries differ from the private worker')
                gate1.pace_set(bench.BUDGET_US,0,gate1.PACE_HEAVY_GRAPHS)
                start=gate1.pace_read()
                agenda=[(w,4) for w in WIDTHS]
                if not debug:
                    agenda.extend((w,6) for w in (2,3,4))
                if phase.startswith('rollback'):
                    t.update(action='Checking a different continuation after every allowed trim')
                    for trim in range(4 if phase=='rollback3' else 3):
                        live=proc.stdout.readline()
                        serial=proc.stdout.readline()
                        out.write(live+serial)
                        kind,count,size,best=live.split()
                        other,index,expected_id,same,peak=serial.split()
                        if (kind!='matched' or other!='serial' or count!=index or int(index)!=trim or int(size)!=248320):
                            raise RuntimeError('invalid live and serialized comparison')
                        detail['rounds'].append(dict(trim=trim,live=int(best),serial=int(expected_id),
                                                     exact=bool(int(same)),max_abs=float(peak),matched=int(size)))
                    bounds=proc.stdout.readline()
                    out.write(bounds)
                    if bounds!='bounds live restored single-use wide\n':
                        raise RuntimeError('missing rollback bounds')
                    detail['bounds']=bounds.strip()
                if phase=='locate':
                    t.update(action='Comparing first-token activations and changing only future positions')
                    for w in (1,2,4):
                        line=proc.stdout.readline()
                        out.write(line)
                        tag,width,first,checked,causal=line.split()
                        if tag!='first' or int(width)!=w:
                            raise RuntimeError('missing activation check')
                        detail['rounds'].append(dict(width=w,first=int(first),observer=bool(int(checked)),causal=bool(int(causal))))
                if phase=='boundary':
                    agenda=[(1,4),(2,6),(3,6),(4,6)]
                repetitions={'layout':1,'time':3,'boundary':1}
                for i in range(repetitions.get(phase,0)):
                    for width,threads in (agenda if i!=1 else reversed(agenda)):
                        g.check()
                        count=width if debug else (16//width)*width
                        t.update(action=f'{phase} · {width} positions · {6 if width==1 else threads} threads · round {i+1}')
                        r=b8.read_pass(proc,out,width,count,debug,threads)
                        r.update(threads=6 if width==1 else threads,round=i+1)
                        detail['rounds'].append(r)
                        if not debug:
                            if [x['ref'] for x in r['logits']]!=expected[1:1+count] or (width==1 and r['changed']):
                                raise RuntimeError('serial reference differs from private governor trajectory')
                            ms=statistics.mean(r['pass_us'])/1000
                            t.emit('check',f"{ms:.2f} ms/pass · {r['changed']}/{count} greedy winners changed",
                                   title=f'{width} positions · {r["threads"]} threads')
                detail['submits']=gate1.pace_read()['submits']-start['submits']
                if detail['submits']:
                    raise RuntimeError('unexpected paced submissions during verification')
                g.cpu+=run.cpu_seconds(proc.pid)
                proc.stdin.close()
                if proc.wait(timeout=30)!=0:
                    raise RuntimeError('native target failed')
        finally:
            if proc.poll() is None:
                if gate1.CTL.exists():
                    gate1.pace_set(0,0,0)
                proc.terminate()
                proc.wait(timeout=20)
    if debug:
        detail['products']=layout(log)
        if (set(detail['products'])!=set(WIDTHS) or any(set(v)!={'CPU MUL_MAT','CPU MUL_MAT_ID'} or
                v['CPU MUL_MAT_ID']!=120 for v in detail['products'].values())):
            raise RuntimeError('unexpected products or placement; do not time')
    if phase=='locate':
        detail['drift']=drift(log)
    with log.open('rb') as src,gzip.open(log.with_suffix('.log.gz'),'xb') as dst:
        shutil.copyfileobj(src,dst)
    log.unlink()
    workguard.safety(t,g.data)


def main(session,label,greedy,action=None,control=None):
    with workguard.action(session,label,mode='profile',key='qwen4',arm=action or 'widths',limit=240) as g:
        t=g.t
        t.start()
        proof=json.loads((g.results.parent/witness.identifier(greedy)/'result.json').read_text())
        if (proof['state']!='passed' or proof['meta']['mode']!='qualify' or proof['meta']['key']!='qwen4'
                or proof['agreement']['first_difference'] is not None or proof['files']!=workguard.files(t,'qwen4')):
            raise ValueError('expected the checked Qwen4 replay')
        root=workbuild.BASE/'deps/work'/witness.identifier(proof['meta']['build'])
        g.data['balanced']=proof['meta']['balanced']
        lib=root/'bin'
        exe=t.root/'verification'
        headers=workbuild.SOURCE
        src=run.LAB/'b8.cpp'
        cmd=['clang++','-O3','-std=c++17','-Wall','-Wextra','-Werror',f'-I{headers}/include',
             f'-I{headers}/ggml/include',str(src),'-o',str(exe),f'-L{lib}','-lllama','-lggml','-lggml-base']
        subprocess.run(cmd,check=True,timeout=20)
        expected=proof['requests'][0]['tokens']
        prefix=proof['prefix_ids']
        split,=proof['requests'][0]['observed']['checkpoints']
        if split!=len(prefix)-4:
            raise ValueError('expected the private server’s four-token checkpoint tail')
        g.data['split']=split
        if action=='boundary':
            prefix=prefix+expected[:32]
            expected=expected[32:]
            if len(prefix)!=254:
                raise ValueError('need the fixed 222-token replay plus 32 serial positions')
        inputs=prefix+expected[:16]
        worker,=proof['services']['workers']
        g.data['expected_libs']={k:v for k,v in worker['mapped'].items()
            if k.rsplit('/',1)[-1].startswith(('libvulkan_asahi','libggml-','libllama.so','libomp'))}
        g.data.update(greedy=greedy,tokens=inputs,build=workops.validate(root),source=run.sha256(src),
                      exe=run.sha256(exe),compile=cmd,context=bench.CTX,files=proof['files'])
        if proof['overlay']['cpu']!=g.data['build']['cpu']:
            raise RuntimeError('backend differs from greedy check')
        t.emit('note','Fixed token replay on the qualified libraries. No sampling or draft. All logits and synchronization included. No model endpoint.')
        g.data['observer']=run.sha256(run.LAB/'workdrift.h')
        if action=='boundary':
            target(g,lib,exe,inputs,len(prefix),expected,action)
            exact=True
            for r in g.data[action]['rounds']:
                row=r['logits']
                r['peak']=max(x['max_abs'] for x in row)
                r['first_diff']=next((i for i,x in enumerate(row) if x['max_abs']!=0),None)
                exact &= r['peak']==0
                print(r['width'],r['changed'],r['first_diff'],r['peak'])
            if exact:
                workguard.save(t.root.parent/(proof['meta']['arm']+'-boundary.json'),
                               dict(label=t.id,backend=g.data['build']['cpu'],greedy=greedy))
            else:
                g.data['verdict']='failed'
            t.update(outcome='Cache boundary: '+('all logits identical' if exact else 'different logits'))
            return
        if action:
            prior=json.loads((g.results.parent/witness.identifier(control)/'result.json').read_text())
            if (prior['state']!='passed' or prior['greedy']!=greedy or prior['tokens']!=inputs
                    or prior['build']['cpu']!=g.data['build']['cpu']):
                raise ValueError('the activation comparison needs the same checked trajectory')
            g.data['control']=control
            if action.startswith('rollback'):
                widths=(2,3,4) if action=='rollback3' else (2,3)
                if any(prior['max_abs'][f'{w}x6'] for w in widths):
                    raise ValueError('cannot qualify rollback while narrow verification changes logits')
                target(g,lib,exe,inputs,len(prefix),expected,action)
                for row in g.data[action]['rounds']:
                    t.emit('check',json.dumps(row),title=f"Discard {row['trim']} positions",
                           **{'pass':row['exact']})
                    if not row['exact']:
                        raise RuntimeError('rollback differs from serial computation')
                workguard.save(t.root.parent/(proof['meta']['arm']+'-'+action+'.json'),
                               dict(label=t.id,backend=g.data['build']['cpu'],greedy=greedy,widths=control))
                return
            target(g,lib,exe,inputs,len(prefix),expected,'locate')
            observed=g.data['locate']
            for row in observed['rounds']:
                w=row['width']
                before=next(r for r in prior['time']['rounds'] if r['width']==w and r['threads']==6)
                if not row['observer'] or row['first']!=before['logits'][0]['best']:
                    raise RuntimeError('observer or replay changed output')
                if w>1:
                    report=observed['drift'][str(w)]
                    print(w,report,'causal',row['causal'])
                    t.emit('check',json.dumps(report,indent=1),title=f'{w} positions · first-token differences')
                    if not row['causal'] or not report['compared']:
                        raise RuntimeError('changed output from a different suffix or no observations')
            return
        target(g,lib,exe,inputs,len(prefix),expected,'layout')
        with gate1.desktop(None):
            start=time.monotonic()
            target(g,lib,exe,inputs,len(prefix),expected,'time')
            g.data['gears']=run.GEARS.within(start,time.monotonic())
        times={}
        for r in g.data['time']['rounds']:
            key=f"{r['width']}x{r['threads']}"
            times.setdefault(key,[]).append(statistics.mean(r['pass_us'])/1000)
        medians={k:statistics.median(v) for k,v in times.items()}
        g.data['medians_ms']=medians
        g.data['break_even']={k:v/medians['1x6'] for k,v in medians.items()}
        g.data['generating_25_budget_ms']={k:40*int(k.split('x')[0])-v for k,v in medians.items()}
        g.data['max_abs']={k:max(x['max_abs'] for r in g.data['time']['rounds']
                              if k==f"{r['width']}x{r['threads']}" for x in r['logits']) for k in times}
        t.update(outcome='Verification only · ms/pass before draft, replay or sampling: '+
                 ', '.join(f'{key}: {value:.2f}' for key,value in medians.items()))
        print('ms/pass',medians,'break-even tokens before draft',g.data['break_even'])


if __name__=='__main__':
    if len(sys.argv)==4:
        main(*sys.argv[1:])
    elif len(sys.argv)==5 and sys.argv[4]=='--boundary':
        main(*sys.argv[1:4],'boundary')
    elif len(sys.argv)==6 and sys.argv[4] in ('--locate','--rollback','--rollback3'):
        main(*sys.argv[1:4],sys.argv[4][2:],sys.argv[5])
    else:
        sys.exit(__doc__)
