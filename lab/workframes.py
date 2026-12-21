#!/usr/bin/env python3
"""python3 workframes.py SESSION LABEL BUILD PROPOSALS VERIFIED_CODE_LABEL [--background]

One short diagnostic, never a performance arm. Same original-code request
capped at 512 output tokens with a scrolling Chrome and the §4.69 feedback
client. Collect read-only per-thread schedstat counters for compositor,
panel, gears and client, and check the prefix of the previous complete code.
The counter changes when the task runs. A bracket isn't a render deadline,
GPU execution time or proof that the scheduler caused a late presentation.
--background: nice +10 on the private router and its worker only; same
scheduler class, foreground, GPU budgets and governor. Compare the worst
eligible FPS window and late-reading percentage at comparable request time.
"""
import bisect
import contextlib
import gzip
from itertools import pairwise
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import threading
import time

import b7_cycle
import run
import waitstats
import witness
import workbench
import workguard
import workplan


def subjects(probe):
    pid,=subprocess.check_output(['pgrep','-u',str(os.getuid()),'-x','kwin_wayland'],text=True).split()
    panel,=(p for p in (Path('/proc')/pid/'task').iterdir() if (p/'comm').read_text().strip()=='eDP-1')
    # wlvsync's leader waits for EOF on stdin; its one child dispatches.
    dispatch,=(int(p.name) for p in (Path('/proc')/str(probe)/'task').iterdir() if int(p.name)!=probe)
    return dict(compositor=int(pid),panel=int(panel.name),dispatch=dispatch,gears=run.GEARS.proc.pid)


@contextlib.contextmanager
def sample(g,probe):
    ids=subjects(probe)
    info=g.data['schedule']=dict(names=list(ids),classes={name:[os.sched_getscheduler(pid),
        os.sched_getparam(pid).sched_priority] for name,pid in ids.items()},
        schedstats=Path('/proc/sys/kernel/sched_schedstats').read_text().strip(),first_cpu=0)
    marks=[]
    errors=[]
    done=threading.Event()
    ready=threading.Event()
    def read():
        try:
            # Only the lightweight sampler, never the renderer or any user thread.
            os.sched_setaffinity(0,{info['first_cpu']})
            with contextlib.ExitStack() as stack:
                fds=[stack.enter_context(open(f'/proc/{pid}/schedstat','rb',buffering=0)).fileno()
                     for pid in ids.values()]
                while not done.is_set():
                    row=[time.monotonic_ns()]
                    for fd in fds:
                        row.extend(map(int,os.pread(fd,192,0).split()))
                    if len(row)!=13:
                        raise ValueError('incomplete scheduler counters')
                    row.append(time.monotonic_ns())
                    marks.append(row)
                    ready.set()
                    if done.wait(.002):
                        break
                info['sampler_cpu_s']=time.thread_time()
        except Exception as e:
            errors.append(e)
    thread=threading.Thread(target=read)
    thread.start()
    try:
        if not ready.wait(2):
            raise RuntimeError('no scheduling counters')
        yield marks
        time.sleep(.1)  # let the sample after the last presentation arrive
    finally:
        done.set()
        thread.join()
        if errors:
            raise errors[0]
        with gzip.open(g.results/'scheduler.tsv.gz','xt',compresslevel=1) as f:
            for row in marks:
                f.write('\t'.join(map(str,row))+'\n')


def describe(values):
    v=sorted(values)
    return dict(median=round(statistics.median(v)/1e6,4),p95=round(v[int(.95*len(v))]/1e6,4),
                maximum=round(v[-1]/1e6,4),over_ms=sum(x>1_000_000 for x in v))


def summarize(g,marks,start,end):
    info=g.data['schedule']
    info.update(samples=len(marks),span_ms=(end[-1]-start[0])/1e6,
                spacing_ms=describe([b-a for a,b in pairwise(start)]),
                read_ms=describe([b-a for a,b in zip(start,end)]))
    row,=g.observed
    for phase in ('read','generation'):
        a,b=[round(t*1e9) for t in row[phase]['span']]
        lo=max(0,bisect.bisect_right(end,a)-1)
        hi=min(len(marks)-1,bisect.bisect_left(start,b))
        info[phase]={}
        for j,name in enumerate(info['names']):
            ix=3*j+1
            run_ns,delay,switches=[marks[hi][k]-marks[lo][k] for k in range(ix,ix+3)]
            info[phase][name]=dict(cpu_ms=run_ns/1e6,runqueue_ms=delay/1e6,scheduled=switches)


def join(g,marks):
    info=g.data['schedule']
    frames=waitstats.feedback(g.results/'frames.gz')
    with gzip.open(g.results/'cycles.gz','rt') as lines:
        shown,_=b7_cycle.join(lines,frames)
    starts=[r[0] for r in marks]
    ends=[r[-1] for r in marks]
    summarize(g,marks,starts,ends)
    feedback=json.loads((g.results/'presentation.json').read_text())
    row,=g.observed
    joins={}
    in_flight={}
    def bracket(left_ns,right_ns):
        # Use whole samples outside both ends. Delay is observed at
        # switch-in; a bracket can include work from earlier frames.
        left=bisect.bisect_right(ends,left_ns)-1
        right=bisect.bisect_left(starts,right_ns)
        if left<0 or right>=len(marks):
            raise ValueError('presentation outside sampled period')
        return [marks[right][k]-marks[left][k] for k in (2,5,8,11)]

    def distributions(groups):
        return {k:dict(intervals=len(v),runqueue_ms={name:describe(list(times))
                for name,times in zip(info['names'],zip(*v))}) for k,v in groups.items()}

    for phase in ('read','generation'):
        a,b=[round(t*1e9) for t in row[phase]['span']]
        groups={'late':[],'on_time':[]}
        sent={'late':[],'on_time':[]}
        for x,y in pairwise(shown):
            if not a<=x['at']<y['at']<=b:
                continue
            group='late' if y['at']-x['at']>1.5*x['period'] else 'on_time'
            groups[group].append(bracket(x['at'],y['at']))
            # Unlike the gap, this window covers residence in the queue
            # before the earlier update was presented. Count only full spans.
            if a<=y['sent']<=x['at']+x['period'] and y['id']==x['id']+1:
                sent[group].append(bracket(y['sent'],y['at']))
        joins[phase]=distributions(groups)
        in_flight[phase]=distributions(sent)
        if not info[phase]['dispatch']['scheduled']:
            raise RuntimeError('no Wayland dispatch thread activity')
        expected=feedback[phase]['presentations']
        if len(groups['late'])!=expected['late'] or sum(map(len,groups.values()))!=expected['intervals']:
            raise RuntimeError('different presentation counts between joins')
        g.t.emit('check',json.dumps(joins[phase]['late'],indent=1),title='Scheduler brackets, late '+phase)
    info['presentation_join']=joins
    info['send_to_display']=in_flight
    print('late intervals',json.dumps({k:v['late'] for k,v in joins.items()}))


def weights(g):
    values={}
    for role,pid in [('controller',0),('router',g.router_pid),('worker',g.pid),('gears',run.GEARS.proc.pid)]:
        values[role]=os.getpriority(os.PRIO_PROCESS,pid)
    expected=values['controller']+(10 if g.t.meta['background'] else 0)
    threads=[]
    for entry in (Path('/proc')/str(g.pid)/'task').iterdir():
        try:
            threads.append(os.getpriority(os.PRIO_PROCESS,int(entry.name)))
        except ProcessLookupError:
            continue
    if (values['controller']!=0 or values['gears']!=0 or values['router']!=expected
            or values['worker']!=expected or min(threads)!=expected):
        raise ValueError(f'unexpected nice values: {values}, worker threads {threads}')
    return dict(values,threads=sorted(threads))


def main(session,label,build,proposals,reference,option=None):
    proposals=int(proposals)
    if proposals not in (2,3):
        raise ValueError('expected the verified Qwen4 worker')
    root=run.LAB.parent/'deps/work'/witness.identifier(build)
    arm=f'{build}-mtp{proposals}'
    background=option=='--background'
    with workguard.action(session,label,mode='desktop',key='qwen4',model=workplan.MODELS['qwen4'],
                          build=build,proposals=proposals,arm=arm,limit=210,background=background,
                          thinking='Private worker nice +10' if background else 'Private worker nice 0') as g:
        control=json.loads((g.results.parent/witness.identifier(reference)/'result.json').read_text())
        if control['state']!='passed' or control['meta']['arm']!=arm or control['code']!=workplan.original('qwen4'):
            raise ValueError('need a complete, independently tested answer on this worker')
        text=(g.t.root.parent/reference/'answer/schedule.py').read_text()
        if workbench.sha(text)!=control['requests'][1]['answer_sha256']:
            raise RuntimeError('reference changed')
        g.data.update(reference=reference,code=dict(control['code'],max_tokens=512))
        with g.worker('qwen4',root,scroll=True):
            g.t.start()
            g.data['nice_before']=weights(g)
            g.t.note(f"Same 512-token prefix. Private worker nice {g.data['nice_before']['worker']}, "
                     "controller and gears nice 0. No change to GPU pacing. Compositor deadline unavailable.")
            with workbench.presentations(g) as probe, sample(g,probe) as marks:
                row,answer=workbench.request(g,'qwen4','Desktop diagnostic',g.data['code'])
                g.t.handoff()
            g.data['nice_after']=weights(g)
            if not answer or not text.startswith(answer) or row['observed']['timings']['predicted_n']!=512:
                raise RuntimeError('not the first 512 tokens of the matched answer')
            join(g,marks)


if __name__=='__main__':
    if len(sys.argv) not in (6,7) or sys.argv[6:] not in ([],['--background']):
        sys.exit(__doc__)
    main(*sys.argv[1:])
