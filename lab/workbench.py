#!/usr/bin/env python3
"""python3 workbench.py SESSION LABEL qwen4|flint pair|greedy|profile|cache [--build NAME] [--pair ID]

One fresh private hybrid per arm. Pair = widget reproduction followed by
untouched original code (workplan.py), Chrome scrolling beside both. No
profiling in a pair. One first target sample is from prefill: retain the
widget's own t/s AND report total generation ms / all delivered tokens.
Greedy and profile use the same separate, short 65-token trajectory.
Cache: require identical IDs on a cold request, a warm request and after a
private save/eject/reload. A correctness test, not a generation benchmark.
"""
import argparse
import contextlib
import gzip
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

import b7_cycle
import b7_queue
import b7_router as svc
import gate1
import gate2
import progress
import run
import waitstats
import witness
import workbox
import workguard
import workplan


def verify_code(g, answer):
    """No extraction, rewriting, installation or host import, even on syntax errors."""
    folder = g.t.root/'answer'
    folder.mkdir()
    (folder/'schedule.py').write_text(answer)
    g.t.update(artifact=str(folder.relative_to(run.LAB.parent)))
    check = run.LAB/'workloads/checks/schedule.py'
    cmd = workbox.base('a3i-code') + ['--ro-bind', str(folder), '/work', '--ro-bind', str(check), '/check.py',
                                     '--remount-ro', '/', '--', 'python3', '-IBS', '/check.py']
    cases = {}
    for kind in ('own','independent'):
        g.check()
        g.t.update(action='Running '+kind+' code tests in a new offline box')
        with tempfile.TemporaryFile() as log:
            try:
                child = subprocess.run([*cmd,kind], stdin=subprocess.DEVNULL, stdout=log,
                                       stderr=subprocess.STDOUT, timeout=8)
                status = child.returncode
            except subprocess.TimeoutExpired:
                status = 'timeout'
            log.seek(0)
            output = log.read(65536).decode(errors='replace')
        (g.t.root/(kind+'.log')).write_text(output)
        if kind=='own':
            match = re.search(r'Ran (\d+) tests? in ',output)
            count = int(match[1]) if match else 0
            ok = status==0 and count>=8 and output.strip().endswith('OK')
        else:
            count = 137 if '137 independent cases passed' in output else 0
            ok = status==0 and count==137
        cases[kind] = {'pass':ok,'exit':status,'count':count,'log_sha256':sha(output)}
        g.t.emit('check',output[:7000],title=kind+' tests · exit '+str(status),**{'pass':ok})
    return cases


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def request(g, key, label, body):
    t = g.t
    t.turn += 1
    chat = 'messages' in body
    prompt = body['messages'][0]['content'] if chat else body['prompt']
    path = '/v1/chat/completions' if chat else '/completion'
    t.update(action=label+(' · sending cacheable prompt' if body.get('cache_prompt') else ' · sending uncached prompt'))
    t.emit('prompt',prompt,fold='Read the widget prompt' if label=='Speedometer' else '')
    payload = json.dumps(body, separators=(',',':'))
    progress.asked(body)
    before = gate1.pace_read()
    chunks, thinking = [], []
    with contextlib.closing(http.client.HTTPConnection('127.0.0.1',gate2.GOVERNOR_PORT,timeout=300)) as conn:
        with g.blocking():
            begin = time.monotonic()
            conn.request('POST',path,payload.encode(),{'Content-Type':'application/json','X-A3i-Session':t.id})
            resp = conn.getresponse()
            if resp.status != 200:
                raise RuntimeError(f'{path} {resp.status}: {resp.read(500)!r}')
            if chat:
                finish, done = None, False
                for line in resp:
                    if line.strip()==b'data: [DONE]':
                        done=True
                        break
                    if not line.startswith(b'data: {'):
                        continue
                    event = json.loads(line[6:])
                    if event.get('error'):
                        raise RuntimeError(str(event['error'])[:300])
                    for choice in event.get('choices', []):
                        if choice.get('finish_reason'):
                            finish=choice['finish_reason']
                        delta=choice.get('delta') or {}
                        for field,kind,parts in [('content','answer',chunks), ('reasoning_content','thinking',thinking)]:
                            if piece:=delta.get(field):
                                if not parts:
                                    t.mark('firstStream')
                                    t.update(action=label+' · '+('generating code' if kind=='answer' else 'thinking'))
                                parts.append(piece)
                                t.emit(kind,piece,block=kind)
                resp.read()
                if not done or not finish:
                    raise RuntimeError('incomplete answer')
            else:
                reply = json.loads(resp.read())
                finish=reply.get('stop_type')
                chunks.append(reply['content'])
            end = time.monotonic()
    after = gate1.pace_read()
    answer = ''.join(chunks)
    if not chat:
        t.emit('answer',answer)
    row=g.record(begin,end,key,label,path=path,request_sha256=sha(payload),answer_sha256=sha(answer),
                 thinking_bytes=len(''.join(thinking).encode()),finish=finish,
                 submits=after['submits']-before['submits'],light_graphs=after['light_graphs']-before['light_graphs'])
    timings = row['observed']['timings']
    if timings['cache_n'] and not body.get('cache_prompt'):
        raise RuntimeError('unexpected prompt reuse')
    if not chat:
        raw = reply['timings']
        if timings['predicted_n']!=body['n_predict'] or not all(
                math.isclose(timings[k],raw[k],rel_tol=1e-12)
                for k in ('cache_n','prompt_n','predicted_n','prompt_ms','predicted_ms','predicted_per_second')):
            raise RuntimeError('completion length or governor timing mismatch')
        row['server_rate'] = raw['predicted_per_second']
    print(label, 'input', timings['prompt_n'], 'out',timings['predicted_n'], 'ms/token',round(row['cost_ms'],3),
          'server t/s',round(timings['predicted_per_second'],3), 'end',round(end-begin,2),flush=True)
    if not chat and body.get('return_tokens'):
        row['tokens']=reply['tokens']
    return row, answer


def pair(g,key,ident):
    t=g.t
    path=t.root.parent/(key+'-pair-'+witness.identifier(ident)+'.json')
    if not path.exists():
        workguard.save(path,dict(timestamp_ms=int(time.time()*1000),first=t.id))
    g.data['pair']=json.loads(path.read_text())
    g.data['pair']['id']=ident
    body=workplan.speedometer(key,g.data['pair']['timestamp_ms'])
    g.data['widget']=body
    p,_=request(g,key,'Speedometer',body)
    timings=p['observed']['timings']
    t.emit('check',f"{timings['prompt_n']} uncached in, 128 out · timings.predicted_per_second = "
           f"{timings['predicted_per_second']:.2f} tok/s (first sample excluded)", title='Widget reproduction, private governor')
    g.check()
    body=workplan.original(key)
    g.data['code']=body
    row,answer=request(g,key,'Original code',body)
    t.handoff()
    validation=verify_code(g,answer)
    sufficient=row['observed']['timings']['predicted_n']>=512 and row['finish']=='stop'
    passed=all(v['pass'] for v in validation.values()) and sufficient
    g.data.update(validation=validation, complete=sufficient, verdict='passed' if passed else 'failed')
    t.update(independent=f"Own tests: {validation['own']['count']} · independent cases: {validation['independent']['count']}",
             outcome=f"Code: {row['rate']:.2f} tok/s · {row['cost_ms']:.2f} ms/token. Widget: {timings['predicted_per_second']:.2f} tok/s.")
    if passed:
        t.mark('verified')
    t.emit('check',f'Complete reply ≥512 tokens: {sufficient}; program and tests passed: {passed}.',**{'pass':passed})


def greedy(g,key,reference):
    # Identical prompt and trajectory checks for the profile and untraced binaries.
    body=dict(model=workplan.MODELS[key],prompt=workplan.CODE,n_predict=65,ignore_eos=True,
              return_tokens=True,cache_prompt=False,**workplan.SAMPLER)
    g.data['greedy']=body
    row,_=request(g,key,'Greedy control',body)
    g.t.handoff()
    if len(row['tokens'])!=65:
        raise RuntimeError('missing greedy token IDs')
    tokens=run.http_json(svc.GOV+'/tokenize',dict(model=body['model'],content=body['prompt'],
                         add_special=True,parse_special=True),timeout=10)['tokens']
    if len(tokens)!=row['observed']['timings']['prompt_n']:
        raise RuntimeError('fixed replay tokenization mismatch')
    g.data['prefix_ids']=tokens
    if reference:
        ref=json.loads((g.results.parent/witness.identifier(reference)/'result.json').read_text())
        expected,=ref['requests']
        if (ref['state']!='passed' or ref['meta']['arm']!='shipped'
                or ref['greedy']!=body or ref['files']!=g.data['files']):
            raise ValueError('prompt or model differs from control')
        diff=next((i for i,p in enumerate(zip(row['tokens'],expected['tokens'],strict=True)) if p[0]!=p[1]),None)
        g.data['agreement']=dict(reference=reference,first_difference=diff)
        if diff is not None:
            raise RuntimeError(f'first greedy mismatch: {diff}')
        g.t.emit('check','65/65 identical greedy token IDs',**{'pass':True})
        if g.t.meta['mode']=='qualify' and 'overlay' in g.data:
            workguard.save(g.t.root.parent/(g.t.meta['arm']+'-'+key+'-greedy.json'),
                           dict(label=g.t.id,backend=g.data['overlay']['cpu'],matches=65,
                                target=g.data['overlay'].get('verifier',{}).get('sha256'),
                                policy=g.data['overlay'].get('policy',{}).get('sha256')))


def continuity(g,key,root,reference):
    control=json.loads((g.results.parent/witness.identifier(reference)/'result.json').read_text())
    if (control['state']!='passed' or control['meta']['arm']!='shipped' or control['meta']['key']!=key
            or control['meta']['mode']!='qualify' or len(control['requests'][0]['tokens'])!=65):
        raise ValueError('need the shipped greedy control for the same model')
    body=dict(control['greedy'],cache_prompt=True)
    g.data['reference']=reference
    with tempfile.TemporaryDirectory(dir=g.t.root) as directory, g.worker(key,root,slot_dir=Path(directory)):
        if control['files']!=g.data['files']:
            raise ValueError('different model files')
        g.t.start()
        for label in ('Cold','Live','Restored'):
            if label=='Restored':
                g.save_reload(key)
            r,_=request(g,key,label,body)
            obs=r['observed']
            timings=obs['timings']
            same=r['tokens']==control['requests'][0]['tokens']
            reuse=timings['cache_n']
            ok=(same and (label=='Cold')==(reuse==0) and obs['reused']==reuse
                and reuse+timings['prompt_n']==control['requests'][0]['observed']['input']
                and (label!='Restored' or obs['source']=='disk'))
            text=f"{label}: {obs['source']}, {reuse} reused, {timings['prompt_n']} read, identical IDs: {same}"
            print(text,flush=True)
            g.t.emit('check',text,title='Private slot continuity',**{'pass':ok})
            if not ok:
                g.data['verdict']='failed'
        g.data['cache_events']=g.requests()['events']
        g.t.handoff()
        if 'verdict' not in g.data:
            g.t.mark('verified')
            g.t.update(outcome='Cold, live and disk return matched all 65 control IDs.')


@contextlib.contextmanager
def presentations(g):
    """Diagnostic only, never active in a timed pair. No inferred KWin deadline."""
    paths = [g.results/name for name in ('cycles','frames')]
    probe = b7_cycle.PROBE
    g.data['presentation_probe'] = run.sha256(probe)
    with paths[1].open('xb') as out, (g.results/'frames.log').open('xb') as err, \
            subprocess.Popen([probe,paths[0]],stdin=subprocess.PIPE,stdout=out,stderr=err) as p:
        try:
            deadline=time.monotonic()+8
            while not paths[1].stat().st_size:
                g.check()
                if p.poll() is not None or time.monotonic()>=deadline:
                    raise RuntimeError('no Wayland presentation feedback')
                time.sleep(.05)
            yield p.pid
            # Cover the last sample, not just the end of the preceding frame.
            time.sleep(.15)
        finally:
            try:
                p.communicate(timeout=4)
            finally:
                if p.poll() is None:
                    p.kill()
                for path in paths:
                    b7_queue.archive(path)
    if p.returncode:
        raise RuntimeError('presentation probe failed')
    frames = waitstats.feedback(g.results/'frames.gz')
    with gzip.open(g.results/'cycles.gz','rt') as log:
        shown,report=b7_cycle.join(log,frames)
    row,=g.observed
    for key in ('read','generation'):
        begin,end=(int(t*1e6) for t in row[key]['span'])
        if not frames[0][0]<=begin*1000<end*1000<=frames[-1][0]:
            report[key]=None
            continue
        intervals=waitstats.intervals(frames,begin,end)
        if not intervals:
            report[key]=None
            continue
        bounds=dict(start_us=begin,end_us=end,presentations=waitstats.cadence(intervals))
        report[key]=dict(bounds,stages=b7_cycle.phase(shown,bounds))
    report['compositor_deadline']=None
    workguard.save(g.results/'presentation.json',report)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session')
    parser.add_argument('label')
    parser.add_argument('key',choices=workplan.MODELS)
    parser.add_argument('mode',choices=['pair','greedy','profile','cache'])
    parser.add_argument('--build')
    parser.add_argument('--balanced',action='store_true')
    parser.add_argument('--proposals',type=int,choices=(2,3),default=0,help='checked Qwen4 verification pool')
    parser.add_argument('--pair')
    parser.add_argument('--reference')
    a=parser.parse_args()
    if (a.mode=='pair')!=bool(a.pair) or (a.mode=='profile' and not a.build):
        parser.error('name the pair only for a matched run, and the trace build for profiling')
    if a.proposals and (not a.build or a.balanced or a.key!='qwen4'):
        parser.error('the checked Qwen4 verifier requires its own private build')
    if a.balanced and not a.build:
        parser.error('the shipped control must be unmodified')
    if (a.mode=='cache' or (a.build and a.mode in ('greedy','profile'))) and not a.reference:
        parser.error('compare with the shipped greedy IDs first')
    root=run.LAB.parent/'deps/work'/witness.identifier(a.build) if a.build else svc.SHIPPED
    name={'profile':'profile','greedy':'qualify','pair':'code','cache':'cache'}[a.mode]
    arm=(a.build or 'shipped')+('-3x3' if a.balanced else f'-mtp{a.proposals}' if a.proposals else '')
    draft=f'{a.proposals} embedded proposals' if a.proposals else 'no draft'
    with workguard.action(a.session,a.label,mode=name,key=a.key,model=workplan.MODELS[a.key],build=a.build,
                          arm=arm,balanced=a.balanced,proposals=a.proposals,limit=480,thinking='Fixed replay · '+draft) as g:
        if a.mode=='cache':
            continuity(g,a.key,root,a.reference)
        else:
            if a.mode=='profile':
                if a.proposals:
                    os.environ['A3I_WORK_TALLY']=str(g.t.root/'passes.bin')
                else:
                    os.environ['A3I_WORK_TRACE']=str(g.t.root/'decode.bin')
            with g.worker(a.key,root,scroll=a.mode=='pair'), \
                    presentations(g) if a.mode=='profile' else contextlib.nullcontext():
                g.t.start()
                if a.mode=='pair':
                    pair(g,a.key,a.pair)
                else:
                    greedy(g,a.key,a.reference)
    if g.data['state']!='passed':
        sys.exit(1)


if __name__=='__main__':
    main()
