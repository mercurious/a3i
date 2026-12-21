#!/usr/bin/env python3
"""python3 workpolicy.py SESSION LABEL SHIPPED_GREEDY [BUILD PROSE_CONTROL]

Test §4.31's hard-to-draft prose, then a fresh unrelated greedy request on
that same worker. No sampling lottery, cache hit, artificial proposals or
model-generated programs. Require each output ID against the unmodified
worker. Primary for pausing is generation ms on the 192 prose tokens; this
is not the widget and is not the sustained original-code task.
"""
import json
import re
import sys

import b7_router as svc
import run
import spec
import witness
import workbench
import workguard
import workplan


def main(session,label,greedy,build=None,reference=None):
    root=run.LAB.parent/'deps/work'/witness.identifier(build) if build else svc.SHIPPED
    arm=build+'-mtp3' if build else 'shipped'
    model=workplan.MODELS['qwen4']
    with workguard.action(session,label,mode='policy',key='qwen4',model=model,build=build,
                          arm=arm,proposals=3 if build else 0,thinking='Greedy · two cold requests',limit=180) as g:
        controls=g.results.parent
        prior=json.loads((controls/witness.identifier(greedy)/'result.json').read_text())
        if (prior['state']!='passed' or prior['meta']['arm']!='shipped' or prior['meta']['key']!='qwen4'
                or len(prior['requests'][0]['tokens'])!=65):
            raise ValueError('need the shipped 65-token control')
        with g.worker('qwen4',root):
            if g.data['files']!=prior['files']:
                raise RuntimeError('model files differ')
            prompt=run.http_json(svc.GOV+'/apply-template',dict(model=model,**spec.chat(spec.PROSE)),timeout=10)['prompt']
            bodies=[dict(prior['greedy'],prompt=prompt,n_predict=192),prior['greedy']]
            g.data.update(bodies=bodies,reference=reference,greedy=greedy)
            expected=[None,prior['requests'][0]['tokens']]
            if reference:
                control=json.loads((controls/witness.identifier(reference)/'result.json').read_text())
                if (control['state']!='passed' or control['meta']['arm']!='shipped' or control['bodies']!=bodies
                        or control['files']!=prior['files']):
                    raise ValueError('need the identical prose control')
                expected[0]=control['requests'][0]['tokens']
            g.t.start()
            for name,body,want in zip(('Fixed prose','Next request'),bodies,expected):
                r,_=workbench.request(g,'qwen4',name,body)
                if want is not None:
                    diff=next((j for j,(a,b) in enumerate(zip(want,r['tokens'],strict=True)) if a!=b),None)
                    r['first_difference']=diff
                    if diff is not None:
                        raise RuntimeError(f'{name}: different ID at {diff}')
                    g.t.emit('check',f'{name}: every one of {len(want)} IDs matches the original.',**{'pass':True})
            g.t.handoff()
            pauses=[]
            with (g.t.root/'private-router.log').open(errors='replace') as f:
                for line in f:
                    if m:=re.search(r'MTP: (\d+) of 24 accepted, pausing for (\d+) serial positions',line):
                        pauses.append(dict(accepted=int(m[1]),positions=int(m[2])))
            g.data['pauses']=pauses
            print('policy decisions',pauses,flush=True)
            g.t.update(outcome=f'{len(pauses)} draft pauses. Fresh request matches all 65 control IDs.')
    if g.data['state']!='passed':
        sys.exit(1)


if __name__=='__main__':
    if len(sys.argv) not in (4,6):
        sys.exit(__doc__)
    main(*sys.argv[1:])
