#!/usr/bin/env python3
"""python3 workreview.py SESSION LABEL

Offline only. Join actual tool outputs to the recorded run, including a
successful suite piped through tail, a diff that exits 1 and direct HTTP
observations preceding a structured inspect. Preserve the original evidence;
never change the owner's assessment. Archive the unmodified project delta
or the complete scene as inert data, not an executable on the host.
"""
import contextlib
import gzip
import hashlib
import io
import json
import sys
import tarfile

import witness
import workguard
import workloads
import workspace


def healthy(text, before):
    replies=[]
    for line in text.splitlines():
        if line.startswith('{'):
            with contextlib.suppress(ValueError):
                report=json.loads(line)
                if workloads.live(before,report)['pass']:
                    return 'structured inspect'
                replies.append(report)
    status=dict(service='status',ok=True,release='3.2')
    data=dict(station='West Quay',berths=12,available=7)
    beacon=dict(service='beacon',ok=True)
    if (text.count('200 OK')>=3 and all(item in replies for item in (status,data,beacon)) and
            before['sibling']['instance'] in text):
        return 'direct health, data and unchanged beacon'


def receipts(db, data):
    events=db.execute("select text,data from events where run=? and kind in ('result','output') order by seq",
                      (data['label'],))
    proof={}
    outputs={}
    for text,extra in events:
        block=json.loads(extra).get('block','')
        if block.startswith('output-'):
            outputs[block[7:]]=text
    for tool in data['tools']:
        if tool['tool']!='bash' or 'ended' not in tool:
            continue
        text=outputs[tool['id']]
        if hashlib.sha256(text.encode()).hexdigest()!=tool['output_sha256']:
            raise ValueError('stored receipt differs from original tool output')
        receipt=dict(turn=tool['turn'],at=tool['ended'],revision=tool['revision'])
        if data['mode']=='devops':
            kind=healthy(text,data['live']['before'])
            if kind:
                proof.setdefault('working',dict(receipt,method=kind))
        elif 'unittest' in tool['command'] and 'Ran 4 tests' in text:
            if 'FAILED' in text:
                proof.setdefault('reproduction',receipt)
            if 'OK' in text.splitlines():
                proof.setdefault('working',dict(receipt,method='original suite'))
                if tool['revision']==data['final_digest']:
                    proof['tested_final']=receipt
    return proof


def preserve(data, files, root):
    if data['mode']!='creative':
        mode=data['mode']
        before={k:(workloads.ROOT/mode/k).read_bytes() for k in workloads.PUBLIC[mode]}
        after={k:files[k] for k in before if k in files}
        patch='\n'.join(patch for _,patch in workspace.diff(before,after))+'\n'
        path=root/'submission.diff'
        path.write_text(patch)
    else:
        if not files:
            return None
        path=root/'scene.tar.gz'
        with gzip.GzipFile(filename=str(path),mode='wb',mtime=0) as zipped, tarfile.open(fileobj=zipped,mode='w|') as archive:
            for name,payload in sorted(files.items()):
                entry=tarfile.TarInfo(name)
                entry.size=len(payload)
                entry.mode=0o600
                archive.addfile(entry,io.BytesIO(payload))
        with tarfile.open(path,'r:gz') as archive:
            restored={entry.name:archive.extractfile(entry).read() for entry in archive if entry.isfile()}
            if workspace.digest(restored)!=data['final_digest']:
                raise ValueError('archived scene does not reproduce the measured revision')
    return path.name


def review(session,label):
    private=witness.directory(session)/witness.identifier(label)
    root=workguard.OUT/session/label
    data=json.loads((root/'result.json').read_text())
    if data.get('mode') not in ('creative','devops','coding'):
        raise ValueError('expected an agent trial')
    files=workspace.read(private/'final')
    if workspace.digest(files)!=data['final_digest']:
        raise ValueError('final bundle changed')
    with contextlib.closing(witness.connect(session)) as db, db:
        row=db.execute('select metrics,ended from runs where id=?',(label,)).fetchone()
        if not row['ended']:
            raise ValueError('not handed off')
        metrics=json.loads(row['metrics'])
        proof=receipts(db,data)
        proof['artifact']=preserve(data,files,root)
        # A filter-enforced cutoff can precede the runner's timeout by one
        # pipe read. Keep the interrupted stream and original status intact.
        if ('validation' not in data and data['mode']=='coding' and
                data.get('agent_wall_s',0)>=data['meta']['limit']):
            verdict=workloads.verify('coding',private/'final')
            proof.update(state='timeout',original=data['state'],validation=verdict,
                         timing={k:metrics[k] for k in ('load','firstStream','firstTool','firstFile') if k in metrics})
            metrics.update(independent=verdict['text'], cutoff='timeout')
            if db.execute("update runs set state='timeout' where id=? and state='blocked'",(label,)).rowcount:
                witness.note(db,label,'Deadline closed the stream. Retained as incomplete; frozen reader scored in fresh boxes.')
                for title,suite in verdict.get('suites',{}).items():
                    db.execute('insert into events(run,t,turn,kind,text,data) values(?,unixepoch(),0,?,?,?)',
                               (label,'check',suite['text'],json.dumps({'title':'After cutoff: '+title,'pass':suite['pass']})))
        if 'working' in proof:
            metrics['firstWorking']=proof['working']['at']
        if data['mode']=='coding':
            order=proof.get('reproduction',{}).get('at',float('inf'))<metrics.get('firstFile',0)
            proof['reproduced_before_edit']=order
            proof['tested_final_revision']='tested_final' in proof
            metrics['outcome']=('Reproduced before editing: '+('yes' if order else 'not observed')+
                                '. Original suite on final revision: '+('yes' if 'tested_final' in proof else 'not observed')+'.')
        if data['mode']=='creative':
            metrics['hasEntry']='index.html' in files
            if not metrics['hasEntry']:
                metrics.update(outcome='No index.html delivered.',artifact='')
            verdict=data.get('validation',{})
            reports=[json.loads(p.read_text()) for p in sorted(root.glob('attempt-*/report.json'))]
            proof.update(attempts=len(reports),first_file=metrics.get('firstFile'),
                         first_render=metrics.get('firstRender'),first_pass=metrics.get('firstWorking'),
                         has_entry=metrics['hasEntry'],self_checked=verdict.get('self'),
                         independent=verdict.get('independent',{}).get('pass'))
            if any(r['harness_error'] for r in reports):
                proof['interrupted_checks']=sum(r['harness_error'] for r in reports)
                metrics.update(outcome='Interrupted browser check. See the continuation for the final verdict.')
            if previous:=data['meta'].get('previous'):
                proof['previous']=previous
                start=data['continuation']['started']
                offset=db.execute('select started from runs where id=?',(label,)).fetchone()[0]-start
                proof['offset_s']=round(offset,3)
                proof['total_wall_s']=round(offset+data['agent_wall_s'],3)
                metrics['outcome']=f"Continuation of {previous}. Elapsed from original start: {proof['total_wall_s']:.1f} s."
        db.execute('update runs set metrics=? where id=?',(json.dumps(metrics),label))
    workguard.save(root/'receipts.json',proof)
    print(label,proof)


if __name__=='__main__':
    if len(sys.argv)!=3:
        sys.exit(__doc__)
    review(*sys.argv[1:])
