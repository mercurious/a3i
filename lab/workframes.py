#!/usr/bin/env python3
"""python3 workframes.py SESSION LABEL BUILD PROPOSALS VERIFIED_CODE_LABEL [--background]
   python3 workframes.py --replay RESULT_DIRECTORY [KWIN_PER_OUTPUT_CSV]

One short diagnostic, never a performance arm. Same original-code request
capped at 512 output tokens with a scrolling Chrome and the §4.69 feedback
client. Collect read-only per-thread schedstat counters for compositor,
panel, gears and client, and check the prefix of the previous complete code.
The counter changes when the task runs. A bracket isn't a render deadline,
GPU execution time or proof that the scheduler caused a late presentation.
--background: nice +10 on the private router and its worker only; same
scheduler class, foreground, GPU budgets and governor. Compare the worst
eligible FPS window and late-reading percentage at comparable request time.
Replay is read-only. Supply only a matching capture from the same boot and
output (KWin's optional KWIN_LOG_PERFORMANCE_DATA). No nearest timestamps.
"""
import bisect
import contextlib
import csv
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


def _summarize(info,row,marks,start,end):
    info.update(samples=len(marks),span_ms=(end[-1]-start[0])/1e6,
                spacing_ms=describe([b-a for a,b in pairwise(start)]),
                read_ms=describe([b-a for a,b in zip(start,end)]))
    for phase in ('read','generation'):
        a,b=[round(t*1e9) for t in row[phase]['span']]
        lo=max(0,bisect.bisect_right(end,a)-1)
        hi=min(len(marks)-1,bisect.bisect_left(start,b))
        info[phase]={}
        for j,name in enumerate(info['names']):
            ix=3*j+1
            run_ns,delay,switches=[marks[hi][k]-marks[lo][k] for k in range(ix,ix+3)]
            info[phase][name]=dict(cpu_ms=run_ns/1e6,runqueue_ms=delay/1e6,scheduled=switches)


def _firmware(phase,samples):
    # Power already sampled gpu_stats and computed GpuStats.between for this
    # span. Its zero-message convention (off) isn't evidence of fresh data.
    a,b=phase['span']
    inside=[(t,r) for t,r in samples if a<=t<=b]
    result=dict(samples=len(inside),status='missing',gpu=None)
    if not inside:
        return result
    result['sample_span']=[inside[0][0],inside[-1][0]]
    result['max_age_ms']=round(max(max(0,t*1e9-r['updated_ns']) for t,r in inside)/1e6,3)
    if len(inside)<2:
        return dict(result,status='insufficient')
    if any(y[k]<x[k] for (_,x),(_,y) in pairwise(inside) for k in ('messages','updated_ns','on_ns','off_ns')):
        return dict(result,status='reset')
    for k in ('messages','on_ns','off_ns'):
        result[k]=inside[-1][1][k]-inside[0][1][k]
    # Timestamp taken just before each read. Separate quiet steps from
    # a first reading carried over from the previous phase.
    stale=sum(y['messages']==x['messages'] or y['updated_ns']<=t*1e9
              for (t,x),(_,y) in pairwise(inside))
    result['stale_steps']=stale
    if not result['messages'] or inside[-1][1]['updated_ns']<a*1e9:
        return dict(result,status='stale')
    if stale or inside[0][1]['updated_ns']<a*1e9:
        return dict(result,status='partial')
    gpu=phase['power'].get('gpu')
    if not gpu or not gpu['seconds']:
        return dict(result,status='insufficient')
    return dict(result,status='reported',gpu=gpu)


def _pageflips(path,frames):
    # KWin src/core/renderloop.cpp, notifyFrameCompleted. Newer versions
    # also have "scheduled wakeup". Zero render times mean no query result.
    wanted={at for at,_,_,flags in frames if flags&7==7}
    flips={}
    with path.open(newline='') as f:
        rows=csv.DictReader(f)
        fields=('target pageflip timestamp','pageflip timestamp','render start','render end',
                'safety margin','refresh duration','vrr','tearing')
        if not rows.fieldnames or not set(fields)<=set(rows.fieldnames):
            raise ValueError('expected KWin per-output performance CSV')
        for row in rows:
            at=int(row['pageflip timestamp'])
            if at not in wanted:
                continue
            if at in flips:
                raise ValueError('ambiguous KWin pageflip timestamp')
            flips[at]=None if int(row['vrr']) or int(row['tearing']) else {key:int(row[key]) for key in fields}
    return flips


def _before_refresh(pairs,marks,starts,ends):
    """Compare the same first refresh period, not the longer wait until a late flip.

    Only counters sampled wholly inside the period. Accounting may be delayed;
    a delta is not an exact running interval. A callback received by the client
    is positive evidence of compositor handling; late receipt proves no cause.
    """
    result=dict(intervals=len(pairs),intervening=0,sent_by_refresh=0,
                callback_by_refresh=0,callback_by_previous_flip=0,missing_callback=0,
                previous_feedback_after_refresh=0)
    spans=[]
    cpu=[]
    dispatch=[]
    busy=continuous=early_busy=0
    for x,y in pairs:
        at=x['at']
        period=x['period']
        due=at+period
        ack=y.get('callback_received')
        early=ack is not None and ack<=due
        result['intervening']+=y['id']!=x['id']+1
        result['sent_by_refresh']+=y['sent']<=due
        result['callback_by_refresh']+=early
        result['callback_by_previous_flip']+=ack is not None and ack<=at
        result['missing_callback']+=ack is None
        result['previous_feedback_after_refresh']+=x['received']>due
        lo=bisect.bisect_left(starts,at)
        hi=bisect.bisect_right(ends,due)-1
        if hi<=lo:
            continue
        left,right=marks[lo],marks[hi]
        spans.append(right[-1]-left[0])
        cpu.append(right[1]-left[1])
        dispatch.append(right[8]-left[8])
        if cpu[-1]*2>period:
            busy+=1
            continuous+=right[3]==left[3]
            early_busy+=early
    result['sampled']=len(spans)
    if spans:
        result.update(span_ms=describe(spans),compositor_cpu_ms=describe(cpu),
                      dispatch_wait_ms=describe(dispatch),over_half_period=busy,
                      over_half_no_switch=continuous,over_half_callback_by_refresh=early_busy)
    return result


def _intervals(directory,row,info,marks,kwin=None):
    frames=waitstats.feedback(directory/'frames.gz')
    with gzip.open(directory/'cycles.gz','rt') as lines:
        shown,_=b7_cycle.join(lines,frames)
    flips=_pageflips(kwin,frames) if kwin else None
    starts=[r[0] for r in marks]
    ends=[r[-1] for r in marks]
    _summarize(info,row,marks,starts,ends)
    feedback=json.loads((directory/'presentation.json').read_text())
    timing={}
    joins={}
    in_flight={}
    info['before_refresh']={}
    def bracket(left_ns,right_ns):
        # Use whole samples outside both ends. Delay is observed at
        # switch-in; a bracket can include work from earlier frames.
        left=bisect.bisect_right(ends,left_ns)-1
        right=bisect.bisect_left(starts,right_ns)
        if left<0 or right>=len(marks):
            raise ValueError('presentation outside sampled period')
        return [marks[right][k]-marks[left][k] for k in (2,5,8,11)]

    def distributions(groups):
        return {k:dict(intervals=len(v),runqueue_ms={name:describe(times)
                for name,times in zip(info['names'],zip(*v))}) for k,v in groups.items()}

    for phase in ('read','generation'):
        # Exactly the same full intervals as workbench.presentations.
        bounds=feedback[phase]
        a,b=[int(t*1e6)*1000 for t in row[phase]['span']]
        if (a,b)!=(bounds['start_us']*1000,bounds['end_us']*1000):
            raise ValueError('different phase bounds')
        groups={'late':[],'on_time':[]}
        pairs={'late':[],'on_time':[]}
        matched={'late':[],'on_time':[]}
        sent={'late':[],'on_time':[]}
        for x,y in pairwise(shown):
            if not a<=x['at']<y['at']<=b:
                continue
            group='late' if y['at']-x['at']>1.5*x['period'] else 'on_time'
            groups[group].append(bracket(x['at'],y['at']))
            pairs[group].append((x,y))
            # Both endpoints on this output, fixed refresh only. KWin's
            # reported span belongs to the later pageflip, not to the client.
            if flips and flips.get(x['at']) and flips.get(y['at']):
                flip=flips[y['at']]
                start,end=flip['render start'],flip['render end']
                target=flip['target pageflip timestamp']
                if (flips[x['at']]['refresh duration']==x['period']==flip['refresh duration']==y['period']
                        and a<=start<end<=y['at'] and target>0):
                    matched[group].append((end-start,end-target,y['at']-target,flip['safety margin'],
                                           groups[group][-1]))
            # Unlike the gap, this window covers residence in the queue
            # before the earlier update was presented. Count only full spans.
            if a<=y['sent']<=x['at']+x['period'] and y['id']==x['id']+1:
                sent[group].append(bracket(y['sent'],y['at']))
        joins[phase]=distributions(groups)
        info['before_refresh'][phase]={key:_before_refresh(items,marks,starts,ends)
                                      for key,items in pairs.items()}
        in_flight[phase]=distributions(sent)
        if flips is not None:
            timing[phase]={}
            for key,items in matched.items():
                entry=timing[phase][key]=dict(matched=len(items),intervals=len(groups[key]))
                if items:
                    render,end_delta,flip_delta,margin,delays=zip(*items)
                    entry.update(render_ms=b7_cycle.distribution(render),
                                 render_end_minus_target_ms=b7_cycle.distribution(end_delta),
                                 pageflip_minus_target_ms=b7_cycle.distribution(flip_delta),
                                 safety_margin_ms=b7_cycle.distribution(margin),
                                 runqueue_ms=distributions({key:delays})[key]['runqueue_ms'])
        if not info[phase]['dispatch']['scheduled']:
            raise RuntimeError('no Wayland dispatch thread activity')
        expected=feedback[phase]['presentations']
        if len(groups['late'])!=expected['late'] or sum(map(len,groups.values()))!=expected['intervals']:
            raise RuntimeError('different presentation counts between joins')
    info['presentation_join']=joins
    info['send_to_display']=in_flight
    return timing or None


def join(g,marks):
    info=g.data['schedule']
    row,=g.observed
    _intervals(g.results,row,info,marks)
    joins=info['presentation_join']
    firmware=g.data['gpu_stats']={}
    for phase in ('read','generation'):
        firmware[phase]=_firmware(row[phase],run.POWER.gpu_samples)
        g.t.emit('check',json.dumps(joins[phase]['late'],indent=1),title='Scheduler brackets, late '+phase)
    print('late intervals',json.dumps({k:v['late'] for k,v in joins.items()}))


def _replay(directory,kwin=None):
    data=json.loads((directory/'result.json').read_text())
    if data['state']!='passed' or data['meta']['mode']!='desktop':
        raise ValueError('expected a completed desktop diagnostic')
    row,=data['requests']
    info=data['schedule']
    with gzip.open(directory/'scheduler.tsv.gz','rt') as f:
        marks=[list(map(int,line.split())) for line in f]
    if len(marks)!=info['samples'] or info['names']!=['compositor','panel','dispatch','gears']:
        raise ValueError('scheduler sample count or thread order differs')
    if any(len(r)!=14 or r[0]>r[-1] for r in marks) or any(a[-1]>b[0] for a,b in pairwise(marks)):
        raise ValueError('invalid scheduler samples')
    timing=_intervals(directory,row,info,marks,kwin)
    return dict(arm=data['meta']['arm'],gpu_stats=data.get('gpu_stats'),
                presentation_join=info['presentation_join'],send_to_display=info['send_to_display'],
                before_refresh=info['before_refresh'],kwin=timing,compositor_deadline=None)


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
    if sys.argv[1:2]==['--replay']:
        if len(sys.argv) not in (3,4):
            sys.exit(__doc__)
        print(json.dumps(_replay(*map(Path,sys.argv[2:])),indent=2))
        sys.exit()
    if len(sys.argv) not in (6,7) or sys.argv[6:] not in ([],['--background']):
        sys.exit(__doc__)
    main(*sys.argv[1:])
