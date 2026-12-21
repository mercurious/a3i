#!/usr/bin/env python3
"""python3 workcycles.py SESSION LABEL [LABEL ...] — offline, no server or generated code.

Use a fresh worker's native speculative summary and the private governor.
Do not turn a proposal, a replay or the first sample into an extra token.
The generation interval is authoritative; the draft timer is a subset,
not a measure of all draft costs. Save counters only, never a prompt.
"""
import json
import re
import sys

import witness
import workguard

STATS = re.compile(r'statistics\s+draft-mtp: #calls\(b,g,a\) =\s*(\d+)\s+(\d+)\s+(\d+), '
                   r'#gen drafts =\s*(\d+), #acc drafts =\s*(\d+), #gen tokens =\s*(\d+), '
                   r'#acc tokens =\s*(\d+).*?, dur\(b,g,a\) = ([\d.]+), ([\d.]+), ([\d.]+) ms$')


def cycles(session,label):
    root=workguard.OUT/witness.identifier(session)/witness.identifier(label)
    data=json.loads((root/'result.json').read_text())
    if not data['overlay'].get('verifier') or data['state']!='passed':
        raise ValueError('expected a completed private verifier run')
    log=witness.directory(session)/label/'private-router.log'
    with log.open(errors='replace') as f:
        totals=[match.groups() for line in f if (match:=STATS.search(line.rstrip()))]
    rows=[]
    previous=[0]*10
    for r,fields in zip(data['requests'],totals,strict=True):
        current=[int(x) for x in fields[:7]]+[float(x) for x in fields[7:]]
        delta=[x-y for x,y in zip(current,previous)]
        previous=current
        begins,drafts,accepts,groups,good,proposed,accepted,begin_ms,draft_ms,accept_ms=delta
        obs=r['observed']
        t=obs['timings']
        n=t['predicted_n']
        if (min(delta)<0 or proposed!=t.get('draft_n',0) or accepted!=t.get('draft_n_accepted',0)
                or good>accepted or accepted>proposed or groups>drafts or draft_ms>t['predicted_ms']):
            raise ValueError('native and governor counts disagree: '+r['name'])
        # A cycle reported by the sampler need not correspond to exactly
        # one target forward pass. Count any unaccounted output explicitly.
        residual=n-1-accepts-accepted
        row=dict(request=r['name'],delivered=n,first_on_read=1,proposed=proposed,accepted=accepted,
                 rejected=proposed-accepted,begin_calls=begins,draft_calls=drafts,accept_calls=accepts,
                 proposed_groups=groups,accepted_groups=good,no_proposal_calls=drafts-groups,residual_tokens=residual,
                 draft_call_ms=draft_ms,begin_ms=begin_ms,accept_ms=accept_ms,
                 generation_ms=t['predicted_ms'],prompt_ms=t['prompt_ms'],queue_ms=obs['queue_ms'],
                 governor_wall_ms=obs['wall_ms'],outside_ms=obs['wall_ms']-t['prompt_ms']-t['predicted_ms'],
                 effective_ms=t['predicted_ms']/n,rate=n*1000/t['predicted_ms'])
        if not residual and accepts:
            row.update(tokens_per_cycle=(n-1)/accepts,ms_per_cycle=t['predicted_ms']/accepts,
                       draft_ms_per_cycle=draft_ms/accepts,required_25_ms=(n-1)*40/accepts,
                       required_30_ms=(n-1)*1000/(30*accepts))
        rows.append(row)
    workguard.save(root/'cycles.json',rows)
    print(label,'delivered',sum(r['delivered'] for r in rows),'accepted',sum(r['accepted'] for r in rows),
          'of',sum(r['proposed'] for r in rows),'residuals',[r['residual_tokens'] for r in rows])


if __name__=='__main__':
    if len(sys.argv)<3:
        sys.exit(__doc__)
    for label in sys.argv[2:]:
        cycles(sys.argv[1],label)
