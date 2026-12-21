#!/usr/bin/env python3
"""python3 workresults.py SESSION [--publish] — offline, no inference or submitted code execution.

One outcome per case, never a pooled contest. Compare fixed inputs by pair,
including failures. A claim needs three completed >=512-token code replies
per arm, identical model, settings and quality, >=5% shorter generation and
the separate desktop gates. Depth means observed occupied tokens, not capacity.
"""
from collections import defaultdict
import contextlib
import hashlib
import itertools
import json
import statistics
import sys

import witness
import workguard

EMPTY=hashlib.sha256(b'').hexdigest()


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
                arm=data['meta']['arm'],cpu_build=data.get('overlay',{}).get('verifier',{}).get(
                    'cpu_build',data['meta'].get('build')),history=data['meta'].get('history',False),
                agent_s=data.get('agent_wall_s'),awake_s=data.get('agent_awake_s'),
                times=timings,proof=proof,requests=len(rows),unfinished=len(data.get('calls',[]))-len(rows),
                tools=len(tools),observed_tool_union_s=round(seconds,3),
                nonzero_tools=sum(t.get('ok') is False for t in tools),longest_repeat=repetition(tools),
                after_working_s=(round(data['agent_wall_s']-timings['firstWorking'],3)
                                 if 'firstWorking' in timings else None),
                queue_ms=round(sum(r['observed'].get('queue_ms',0) for r in rows),3),
                proposed=sum(r['observed']['timings'].get('draft_n',0) for r in rows),
                accepted=sum(r['observed']['timings'].get('draft_n_accepted',0) for r in rows),
                reasoning_bytes=sum(r.get('thinking_bytes',0) for r in data.get('messages',[])),
                answer_bytes=sum(r.get('answer_bytes',0) for r in data.get('messages',[])),
                retried=data.get('event_counts',{}).get('auto_retry_start',0),
                compactions=data.get('event_counts',{}).get('compaction_start',0),
                **data.get('aggregate',{}),depth_bands=groups(rows),phases=phases(rows),
                watts=data.get('work_power',{}).get('Total System Power'),supply=data.get('power'),
                other_cores=data.get('other_cpu_cores'),peak_rss_gib=data.get('peak_rss_gib'),
                least_available_gib=data.get('min_available_gib'),peak_swap_mib=data.get('peak_swap_mib'),
                digest=data.get('final_digest'),browser_attempts=proof.get('attempts',len(data.get('browsers',[]))),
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
        has_source=[r['answer_sha256']!=EMPTY for r in code]
        complete=all(r.get('complete') for r in (a,b)) and all(has_source)
        yield dict(result,complete=complete,
                   code_source=has_source,code_finish=[r['finish'] for r in code],
                   code_thinking_bytes=[r['thinking_bytes'] for r in code],
                   verified=[r['state']=='passed' for r in (a,b)],
                   widget_tps=[r['server_rate'] for r in widget],
                   widget_ms_per_token=[r['cost_ms'] for r in widget],
                   code_tps=[r['rate'] for r in code],
                   code_prompt_s=[r['observed']['timings']['prompt_ms']/1000 for r in code],
                   code_ms_per_token=[r['cost_ms'] for r in code],
                   code_generated=[r['observed']['timings']['predicted_n'] for r in code],
                   code_proposed=[r['observed']['timings'].get('draft_n',0) for r in code],
                   code_accepted=[r['observed']['timings'].get('draft_n_accepted',0) for r in code],
                   code_equal=all(has_source) and code[0]['answer_sha256']==code[1]['answer_sha256'],
                   generation_s=[r['observed']['timings']['predicted_ms']/1000 for r in code],
                   fps=[r['aggregate']['worst'] for r in (a,b)],
                   desktop=[phases(r['requests']) for r in (a,b)],
                   saved_pct=100*(1-code[1]['cost_ms']/code[0]['cost_ms']) if complete else None)


def comparison(rows):
    groups=defaultdict(list)
    for r in rows:
        if 'arm' in r:
            groups[r['model'],r['arm']].append(r)
    for (key,arm),cases in groups.items():
        complete=[r for r in cases if r['complete']]
        incomplete=[]
        for r in cases:
            if r['complete']:
                continue
            reasons=[]
            for i in range(2):
                if 'code_finish' not in r:
                    reasons.append('Missing request or timing')
                    continue
                stop='token limit' if r['code_finish'][i]=='length' else r['code_finish'][i]
                material='source returned' if r['code_source'][i] else 'no source returned'
                reasons.append(f"{r['code_generated'][i]:,} generated · {stop} · {material} · "
                               f"{r['code_thinking_bytes'][i]:,} thinking bytes")
            incomplete.append(dict(labels=r['labels'],reasons=reasons))
        out=dict(model=key,arm=arm,anchor=cases[0]['labels'][0],attempts=len(cases),completed=len(complete),incomplete=incomplete,
                 correct=sum(all(r['verified']) for r in complete))
        if complete:
            for field in ('widget_tps','widget_ms_per_token','code_tps','code_ms_per_token','code_prompt_s','generation_s'):
                out[field]=[statistics.median(r[field][i] for r in complete) for i in (0,1)]
            a,b=out['code_ms_per_token']
            out.update(saved_pct=100*(1-b/a),saved_ms=a-b,remaining_25_ms=b-40,remaining_30_ms=b-1000/30,
                       both_orders={r['first']==r['labels'][0] for r in complete}=={True,False},
                       same_answers=all(r['code_equal'] for r in complete))
            out['speed_bar']=(len(complete)>=3 and len(complete)==out['correct']==len(cases) and out['both_orders']
                              and out['same_answers'] and out['saved_pct']>=5)
            out['labels']=[r['labels'] for r in complete]
            out['worst_fps']=[min((r['fps'][i] for r in complete if r['fps'][i] is not None),default=None)
                              for i in (0,1)]
            out['late_read_pct']=[max((late for r in complete for late in r['desktop'][i]['read']['late_pct']),
                                      default=None) for i in (0,1)]
            out['desktop_bar']=all(
                fps is not None and fps>=118 and not desktop['read']['missing_chrome']
                and not desktop['read']['missing_windows'] and not desktop['generation']['missing_windows']
                and max(desktop['read']['late_pct'],default=100)<=1.1
                for row in complete for fps,desktop in zip(row['fps'],row['desktop']))
        yield out


def streams(session, trials):
    """Pi may never send message_end on a timeout. Count all emitted bytes
    using the same replacement semantics as the UI. Do not read the text out
    of SQLite or extrapolate token rates for an interrupted model request."""
    if not (witness.directory(session)/'trials.db').exists():
        return
    with contextlib.closing(witness.connect(session)) as db:
        for t in trials:
            run=t['label']
            row=db.execute('select metrics from runs where id=? and ended is not null',(run,)).fetchone()
            if not row:
                continue
            metrics=json.loads(row[0])
            t['last_observed_context']=metrics.get('context')
            blocks=defaultdict(int)
            for kind,turn,block,replace,n in db.execute("""
                    select kind,turn,json_extract(data,'$.block'),json_extract(data,'$.replace'),
                           length(cast(text as blob)) from events
                    where run=? and kind in ('thinking','answer','draft') order by seq""",(run,)):
                key=(kind,turn,block)
                if replace:
                    blocks[key]=0
                blocks[key]+=n
            t['stream_bytes']={k:sum(n for (kind,_,_),n in blocks.items() if kind==k)
                               for k in ('thinking','answer','draft')}


def continuations(trials):
    """Keep both original run records. For a resumed tool call, also show
    the full assignment clock (including the interruption), not a new trial."""
    by_id={r['label']:r for r in trials}
    for r in trials:
        proof=r['proof']
        if 'previous' not in proof:
            continue
        first=by_id[proof['previous']]
        if (first['state']!='blocked' or first['mode']!=r['mode'] or first['model']!=r['model']
                or first['arm']!=r['arm']):
            raise ValueError('unrelated continuation: '+r['label'])
        seconds=first['generation_s']+r['generation_s']
        tokens=first['tokens']+r['tokens']
        times={'firstFile':first['proof']['first_file'],'firstRender':first['proof']['first_render']}
        for name in ('firstWorking','settled','verified'):
            if name in r['times']:
                times[name]=round(proof['offset_s']+r['times'][name],3)
        r['assignment']=dict(previous=first['label'],times=times,wall_s=proof['total_wall_s'],
            generation_s=seconds,tokens=tokens,rate=tokens/seconds if seconds else None,
            cost=seconds*1000/tokens if tokens else None,reused=first['reused']+r['reused'],
            worst=min((x for x in (first['worst'],r['worst']) if x is not None),default=None),
            attempts=first['browser_attempts']+r['browser_attempts'],
            interrupted=first['proof'].get('interrupted_checks',0))


def publish(session, summary):
    """Attach review fields to finished runs only. Never touch the stream or the owner's assessment."""
    updates=defaultdict(dict)
    for r in summary['trials']:
        updates[r['label']]['review']={k:r[k] for k in ('requests','tools','observed_tool_union_s','queue_ms',
            'stream_bytes','last_observed_context','unfinished','browser_attempts','independent',
            'nonzero_tools','longest_repeat','cpu_build','depth_bands')}
        if 'assignment' in r:
            updates[r['label']]['review']['assignment']=r['assignment']
    for r in summary['medians']:
        updates[r['anchor']]['comparison']=r
        for partial in r['incomplete']:
            for label,reason in zip(partial['labels'],partial['reasons']):
                updates[label]['partial']=reason
    with contextlib.closing(witness.connect(session)) as db,db:
        db.execute('begin immediate')
        for label,update in updates.items():
            row=db.execute('select metrics from runs where id=? and ended is not null',(label,)).fetchone()
            if not row:
                raise ValueError('no completed trial: '+label)
            metrics=json.loads(row[0])
            metrics.update(update)
            db.execute('update runs set metrics=? where id=?',(json.dumps(metrics,allow_nan=False),label))


def main(session):
    root=workguard.OUT/witness.identifier(session)
    runs=[json.loads(p.read_text()) for p in sorted(root.glob('*/result.json'))]
    trials=[case(r) for r in runs if r['meta']['mode'] in ('devops','coding','creative')]
    streams(session,trials)
    continuations(trials)
    paired=list(pairs(runs))
    summary=dict(trials=trials,pairs=paired,medians=list(comparison(paired)))
    workguard.save(root/'summary.json',summary)
    if sys.argv[2:]:
        publish(session,summary)
    for row in trials:
        print(row['label'],row['state'],row['agent_s'],row.get('rate'),row.get('worst'),row.get('depth'))
    for row in summary['medians']:
        print(row)


if __name__=='__main__':
    if len(sys.argv) not in (2,3) or sys.argv[2:] not in ([],['--publish']):
        sys.exit(__doc__)
    main(sys.argv[1])
