#!/usr/bin/env python3
"""One private case. python3 atwork.py SESSION LABEL qwen4|flint witness|devops|coding|creative [--build NAME]

Read DOSSIER §14 first. Require the observed check for each model, and the
browser controls for creative. A timed-out or stopped label is not reusable.
Pi emits JSONL; never scrape terminal text, run submitted files on the host,
feed one model another's work or let the model decide the independent verdict.
"""
import argparse
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import subprocess
import sys
import tempfile
import time

import b7_router as svc
import run
import scene
import witness
import workbox
import workbridge
import workguard
import workloads
import workplan
import workruntime
import workspace

LAB = workbox.LAB
PI = Path.home() / '.pi/agent'
THINKING = {'qwen4':'Thinking off', 'flint':'Template controlled · no off switch'}
SCENE_SYSTEM = (' The workspace starts empty. You have 30 minutes including browser checks. '
                'Use write to create your scene, then scene-check directly after the files are written. '
                'It handles serving, opening and exercising the page outside your box. You have no shell '
                'or browser installation to locate. After verifying your final version, give your report.')
SCENE_WITNESS = ('Call scene-check exactly once on the current files. Do not read or edit them. '
                 'Reply with only the missing JavaScript filename reported by the browser.')


def setup(g, key, mode, brief, work, sockets):
    """Adapt pi-box without copying a host catalog, history, settings or login."""
    model = 'llama.cpp/' + workplan.MODELS[key]
    setup = g.t.root / 'setup'
    setup.mkdir()
    version = (PI/'install/current-version').read_text().strip()
    if not re.fullmatch(r'\d+\.\d+\.\d+',version):
        raise ValueError('invalid managed Pi version')
    release = PI / 'install/releases' / version
    config = dict(enabledModels=[model], compaction=workplan.COMPACTION, shellPath='/opt/lab/pi-bash',
                  retry=dict(enabled=False,provider=dict(maxRetries=0)), httpIdleTimeoutMs=300000)
    compat = dict(supportsReasoningEffort=False, requiresThinkingAsText=False, supportsStore=False,
                  maxTokensField='max_tokens', supportsUsageInStreaming=True)
    if key=='qwen4':
        compat.update(thinkingFormat='qwen-chat-template')
    entry = dict(id=workplan.MODELS[key], reasoning=key=='qwen4', compat=compat, contextWindow=65536,
                 maxTokens=16384, input=['text'], samplingParams=workplan.SAMPLER)
    # A literal local marker, never a credential. No headers cross the filter.
    provider = dict(baseUrl=workbridge.IN_BOX+'/v1', api='openai-completions', apiKey='local', models=[entry])
    workguard.save(setup/'settings.json',config)
    workguard.save(setup/'models.json',{'providers':{'llama.cpp':provider}})
    focused = g.t.meta.get('focused', False)
    system = workplan.SYSTEM + (SCENE_SYSTEM if focused and mode=='creative' else '')
    (setup/'system').write_text(system)
    (setup/'brief').write_text(brief)
    g.data.update(pi=version, agent=config, compatibility=entry, provider=model, thinking=THINKING[key],
                  sampler=workplan.SAMPLER, shell_timeout_s=90, workspace_limit=workspace.MAX_BUNDLE,
                  system_sha256=workbridge.digest(system), brief_sha256=workbridge.digest(brief), launcher=run.sha256(LAB/'pi-box'))
    allowed = workplan.TOOLS.split(',')
    argv = workbox.base('a3i-pi', runtime=workruntime.mounts() if focused else None)
    if focused:
        allowed = ['read','edit','write','scene-check']
        argv += ['--ro-bind',str(LAB/'scene-check.ts'),'/opt/lab/scene-check.ts']
        g.data.update(runtime=run.sha256(LAB/'workruntime.py'),extension=run.sha256(LAB/'scene-check.ts'))
    g.data['allowed_tools'] = allowed
    for source, target in [(PI/'bin','/opt/pi/bin'),(PI/'install/current-version','/opt/pi/install/current-version'),
                           (release,'/opt/pi/install/releases/'+version), (setup,'/run/setup'),(sockets,'/run/pi-box')]:
        argv += ['--ro-bind',str(source),target]
    for name in ['pi-box','pi-bash','boundaries.py']+(['scene-check'] if mode=='creative' or focused else []):
        argv += ['--ro-bind',str(LAB/name),'/opt/lab/'+name]
    if mode=='devops':
        argv += ['--ro-bind',str(workloads.ROOT/'devops/ctl.py'),'/run/ctl.py']
    for name,value in dict(PI_BOX_MODEL=model, PI_CODING_AGENT_DIR='/home/lab/.pi/agent', PI_TASK_TOOLS=','.join(allowed),
                           LLAMA_BASE_URL=workbridge.IN_BOX, PI_SKIP_VERSION_CHECK='1',
                           NODE_OPTIONS='--max-old-space-size=512',PATH='/opt/lab:/usr/bin').items():
        argv += ['--setenv',name,value]
    argv += ['--bind',str(work),'/work','--remount-ro','/','--','/opt/lab/pi-box',mode]
    return argv


def text_of(content):
    if isinstance(content,str):
        return content
    return '\n'.join(p['text'] for p in content if p.get('type')=='text')


class Events:
    def __init__(self,g,key,mode,files):
        self.g,self.t,self.key,self.mode,self.files = g,g.t,key,mode,files
        self.started = self.settled = False
        self.by_id = {}
        self.tools = []
        self.messages = []
        self.answer = ''
        self.counts = {}
        self.live = {}
        self.g.data.update(tools=self.tools, messages=self.messages, event_counts=self.counts, live=self.live)

    def recv(self,line):
        t = self.t
        if line.startswith(b'ISOLATED '):
            report = json.loads(line[9:])
            if (report['model']!=workplan.MODELS[self.key] or report['network']==os.readlink('/proc/self/ns/net')
                    or report['pids']==os.readlink('/proc/self/ns/pid')):
                raise RuntimeError('box identity mismatch')
            self.g.data['isolation'] = report
            policy = 'file tools + isolated browser' if t.meta.get('focused') else 'model-only bridge'
            t.update(sandbox=f"Bubblewrap · {report['network']} · {policy}",action='Discovering the private worker in Pi')
            t.emit('check',json.dumps(report,indent=1),fold='Inspect namespace and route probes',title='Isolation verified',**{'pass':True})
            return
        if line.startswith((b'BEFORE ',b'AFTER ')):
            label,raw=line.split(b' ',1)
            obs=json.loads(raw)
            self.live[label.decode().lower()]=obs
            t.emit('output',json.dumps(obs,indent=1),title='Live service '+label.decode().lower(),fold='Inspect both HTTP services')
            return
        if line==b'BOX READY':
            if 'isolation' not in self.g.data or self.started:
                raise RuntimeError('missing or repeated sandbox handshake')
            t.start()
            self.started=True
            t.update(action='Starting Pi '+self.g.data['pi'],next='Independent check after handoff')
            print(time.strftime('%T'),t.id,'Pi ready',flush=True)
            return
        if not self.started:
            raise RuntimeError('unexpected output before Pi')
        e=json.loads(line)
        kind=e['type']
        self.counts[kind]=self.counts.get(kind,0)+1
        if kind=='turn_start':
            t.turn+=1
            t.update(action=f'Turn {t.turn} · preparing request')
        elif kind=='message_start' and e['message']['role']=='user':
            t.emit('prompt',text_of(e['message']['content']))
        elif kind=='message_update':
            part=e['assistantMessageEvent']
            event=part['type']
            self.counts[event]=self.counts.get(event,0)+1
            name,_,phase=event.rpartition('_')
            if name not in ('toolcall','text','thinking'):
                return
            channel={'toolcall':'draft','text':'answer','thinking':'thinking'}[name]
            block=f"{name}-{part['contentIndex']}"
            if phase=='start':
                t.update(action=f"Turn {t.turn} · "+{'toolcall':'drafting '+part.get('toolName','tool arguments'),
                       'text':'writing','thinking':'thinking'}[name])
            if phase=='delta' and part.get('delta'):
                t.mark('firstStream')
                t.emit(channel,part['delta'],block=block)
        elif kind=='message_end' and e['message']['role']=='assistant':
            msg=e['message']
            if msg.get('model')!=workplan.MODELS[self.key] or msg.get('provider')!='llama.cpp':
                raise RuntimeError('Pi reported an unexpected provider or model')
            self.answer=text_of(msg['content'])
            record=dict(turn=t.turn,at=t.elapsed(),stop=msg['stopReason'],usage=msg.get('usage'),
                        answer_bytes=len(self.answer.encode()),thinking_bytes=0)
            self.messages.append(record)
            for i,p in enumerate(msg['content']):
                name=p['type']
                if name=='thinking':
                    record['thinking_bytes']+=len(p['thinking'].encode())
                    t.emit('thinking',p['thinking'],block=f'thinking-{i}',replace=True)
                if name=='text':
                    t.emit('answer',p['text'],block=f'text-{i}',replace=True)
            if msg.get('errorMessage'):
                t.emit('error',msg['errorMessage'])
                raise RuntimeError('Pi error: '+msg['errorMessage'][:512])
        elif kind=='tool_execution_start':
            t.mark('firstTool')
            args=e['args']; name=e['toolName']
            if name not in self.g.data['allowed_tools']:
                raise RuntimeError('unexpected Pi tool')
            info=dict(tool=name,turn=t.turn,at=t.elapsed(),id=e['toolCallId'])
            self.by_id[info['id']]=info
            self.tools.append(info)
            if name=='bash':
                info['command']=args['command']
                text=args['command']
            else:
                text=json.dumps(args,indent=1,ensure_ascii=False)
                info['path']=args.get('path')
            t.emit('command',text,title='Executing '+name,fold='Inspect arguments' if len(text)>900 else '')
            t.update(action=f'Turn {t.turn} · executing {name}')
            print(time.strftime('%T'),t.id,'tool',name,'at',t.elapsed(),flush=True)
        elif kind.startswith('tool_execution_'):
            info=self.by_id[e['toolCallId']]
            complete=kind=='tool_execution_end'
            result=e['result' if complete else 'partialResult']
            output=text_of(result.get('content',[]))
            label=info['tool']+' output'
            if complete:
                passed=not e['isError']
                info.update(ok=passed,ended=t.elapsed(),ms=e.get('durationMs'),output_bytes=len(output.encode()),
                            output_sha256=workbridge.digest(output))
                if info['tool']=='bash':
                    code=re.search(r'command exited with (?:code |status )?(\d+)',output,re.I)
                    info['exit']=0 if passed else int(code[1]) if code else None
                    label+=' · exit '+str(info['exit'] if info['exit'] is not None else 'unknown')
                else:
                    label+=' · '+('done' if passed else 'error')
                state=self.files.observe()
                info['revision']=workspace.digest(state)
                if self.mode=='coding' and info['tool']=='bash' and 'unittest' in info['command']:
                    if 'Ran 4 tests' in output and 'FAILED' in output:
                        info['reproduced']=True
                    if 'Ran 4 tests' in output and 'OK' in output.splitlines():
                        t.mark('firstWorking')
                        info['suite_passed']=True
                if self.mode=='devops' and info['tool']=='bash' and passed:
                    for line in output.splitlines():
                        if line.startswith('{') and '\"sibling\"' in line:
                            with contextlib.suppress(ValueError):
                                if workloads.live(self.live['before'],json.loads(line))['pass']:
                                    t.mark('firstWorking')
                                    info['healthy']=True
                t.update(action=f"Turn {t.turn} · {label}")
            t.emit('result' if complete else 'output',output,title=label,block='output-'+info['id'],replace=True,
                   **({'pass':passed} if complete else {}))
        elif kind=='agent_settled':
            self.settled=not e['aborted']
            t.mark('settled')
            t.update(action='Pi settled; checking the delivered revision')
        elif 'retry' in kind or 'compaction' in kind or kind=='thinking_level_changed':
            t.emit('retry' if 'retry' in kind else 'compaction',json.dumps(e,ensure_ascii=False)[:60000],title=kind)


def drive(g, argv, events, bridge):
    t=g.t
    t.update(action='Checking Pi and the namespace boundaries')
    start=time.monotonic()
    last_scan=start
    volume=0
    with (t.root/'pi.jsonl').open('xb') as log, (t.root/'pi.stderr').open('xb') as err, \
            subprocess.Popen(argv,env={'PATH':'/usr/bin'},stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                             stderr=err,close_fds=True) as proc, selectors.DefaultSelector() as selector:
        try:
            selector.register(proc.stdout,selectors.EVENT_READ)
            buf=bytearray()
            while True:
                g.check()
                now=time.monotonic()
                if not events.started and now-start>45:
                    raise RuntimeError('sandbox or Pi discovery timed out')
                if now-last_scan>.4:
                    events.files.observe()
                    last_scan=now
                if not selector.select(.2):
                    continue
                data=os.read(proc.stdout.fileno(),65536)
                # The filter can notice the deadline inside select() and close
                # the stream first. Its stop takes precedence over Pi's EOF.
                g.check()
                if bridge.error or events.files.error:
                    raise bridge.error or events.files.error
                if not data:
                    break
                volume+=len(data)
                if volume>128<<20 or len(buf)>4<<20:
                    raise witness.Stop('Pi output limit')
                log.write(data)
                buf.extend(data)
                while (i:=buf.find(b'\n'))>=0:
                    line=bytes(buf[:i]).rstrip(b'\r')
                    del buf[:i+1]
                    if line:
                        events.recv(line)
            code=proc.wait(timeout=5)
            g.data.update(exit=code,settled=events.settled)
            if bridge.error or events.files.error:
                raise bridge.error or events.files.error
            if code!=0 or buf or not events.settled or not events.messages:
                raise RuntimeError(f'Pi did not settle cleanly (exit {code}); inspect private pi.stderr and event log')
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()


def evaluate(events,bundle,nonce):
    t,g=events.t,events.g
    if events.mode=='witness':
        tools=events.tools
        answer=events.answer.strip().strip('`').strip().rstrip('.')
        checks={'answer reflects unseen file':answer==nonce, 'normal finish':events.messages[-1]['stop']=='stop',
                'history':len(g.data['calls'])==2 and g.data['calls'][-1]['tool_results']==1
                    and g.data['calls'][-1]['prior_replayed'],
                'no Qwen4 thinking':events.key!='qwen4' or not any(m['thinking_bytes'] for m in events.messages)}
        if t.meta.get('focused'):
            attempts=events.files.attempts
            checks.update(browser_call=len(tools)==1 and tools[0]['tool']=='scene-check',
                          expected_failure=len(attempts)==1 and not attempts[0]['pass']
                          and 'HTTP 404 '+nonce in attempts[0]['text'] and 'index.html:' in attempts[0]['text'])
        else:
            checks['one real bash']=len(tools)==1 and tools[0].get('command')=='cat nonce.txt' and tools[0].get('ok')
            checks['tool streamed']=bool(events.counts.get('toolcall_delta'))
        return {'pass':all(checks.values()),'text':json.dumps(checks,indent=1),'checks':checks}
    if events.mode=='creative':
        return events.files.verify(bundle)
    result=workloads.verify(events.mode,bundle)
    if events.mode=='devops':
        live=workloads.live(events.live.get('before'),events.live.get('after'))
        result['pass'] &= live['pass']
        result['live']=live
        result['text']+='\n'+live['text']
        if 'observations' in result:
            t.emit('check',json.dumps(result['observations'],indent=1),title='Independent restart',
                   fold='Inspect fresh health, data and beacon responses',**{'pass':result['pass']})
    else:
        for name,suite in result.get('suites',{}).items():
            t.emit('check',suite['text'],title=name+' tests',**{'pass':suite['pass']})
    return result


def trial(g,key,mode,root):
    t=g.t
    nonce=''
    work=t.root/'work'
    work.mkdir(mode=0o700)
    focused=t.meta['focused']
    if mode=='witness' and focused:
        nonce='missing-'+secrets.token_hex(4)+'.js'
        (work/'index.html').write_text(f'<canvas width="640" height="360"></canvas>\n<script type="module" src="{nonce}"></script>')
        brief=SCENE_WITNESS
    elif mode=='witness':
        word='quay-'+secrets.token_hex(3)
        a,b=secrets.randbelow(40)+10,secrets.randbelow(40)+10
        (work/'nonce.txt').write_text(f'{word} {a} {b}\n')
        nonce=f'{word} {a+b}'
        brief=workplan.WITNESS
    else:
        ready=json.loads((t.root.parent/(key+'-witness.json')).read_text())
        if not ready['pass']:
            raise RuntimeError('prove executable tools before timing')
        if mode=='creative':
            proof=json.loads((t.root.parent/'browser.json').read_text())
            feedback=json.loads((t.root.parent/'feedback.json').read_text())
            if proof['checker']!=run.sha256(Path(scene.__file__)) or feedback['tool']!=run.sha256(LAB/'scene-check'):
                raise RuntimeError('verify this browser and command before timing')
            if focused:
                wire=json.loads((t.root.parent/(key+'-scene-wire.json')).read_text())
                if wire['extension']!=run.sha256(LAB/'scene-check.ts') or wire['runtime']!=run.sha256(LAB/'workruntime.py'):
                    raise RuntimeError('prove the current focused runtime and browser tool first')
            brief=workplan.CREATIVE.split('\n\n')[0]+'\n\n'+scene.INSTRUCTIONS
        else:
            workloads.seed(mode,work)
            brief=workloads.BRIEFS[mode]
    revisions=workspace.Revisions(g,work)
    events=Events(g,key,mode,revisions)
    g.data['mode']=mode
    with g.worker(key,root) as pid:
        t.note(f"{t.id}: {key}, {mode}, {THINKING[key]}. Fresh box, no prior conversation or saved slot. Time starts when Pi gets its brief.")
        with tempfile.TemporaryDirectory(dir=os.environ['XDG_RUNTIME_DIR'],prefix='a3i-pi-') as tmp:
            sockets=Path(tmp)
            argv=setup(g,key,mode,brief,work,sockets)
            with workbridge.serve(g,key,sockets) as bridge, \
                    revisions.server(sockets) if mode=='creative' or focused else contextlib.nullcontext():
                try:
                    drive(g,argv,events,bridge)
                except witness.Limit:
                    g.data['verdict']='timeout'
                    t.emit('stop','Time limit reached. Retaining partial work for independent inspection.')
                finally:
                    t.handoff()
                    bundle=revisions.final()
                    g.data.update(agent_wall_s=t.metrics['wall'],agent_awake_s=t.metrics['awake_s'])
            g.check()
            result=evaluate(events,bundle,nonce)
            g.data['validation']=result
            if result['pass'] and not g.data.get('verdict'):
                t.mark('verified')
            elif not g.data.get('verdict'):
                g.data['verdict']='failed'
            if mode!='creative':
                t.update(independent=result['text'])
            t.emit('check',result['text'],title='Independent verification',**{'pass':result['pass']})
            g.data.update(timing={k:v for k,v in t.metrics.items() if k in ('load','firstStream','firstTool','firstFile','firstRender','firstWorking','settled','verified')})
            if mode=='witness' and result['pass'] and not g.data.get('verdict'):
                if focused:
                    workguard.save(t.root.parent/(key+'-scene-wire.json'),
                                   dict(label=t.id,extension=g.data['extension'],runtime=g.data['runtime']))
                else:
                    workguard.save(t.root.parent/(key+'-witness.json'),dict(result,label=t.id))
            t.update(action='Draining private clients')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session')
    parser.add_argument('label')
    parser.add_argument('key',choices=workplan.MODELS)
    parser.add_argument('mode',choices=workplan.LIMIT)
    parser.add_argument('--build')
    parser.add_argument('--balanced',action='store_true')
    parser.add_argument('--focused',action='store_true',help='creative revisit: runtime only, direct Pi scene-check')
    args=parser.parse_args()
    if args.balanced and not args.build:
        parser.error('the shipped control must be unmodified')
    if args.focused and (args.mode not in ('creative','witness') or not args.build):
        parser.error('focused is only for the candidate creative revisit and its tool check')
    root=LAB.parent/'deps/work'/witness.identifier(args.build) if args.build else svc.SHIPPED
    with workguard.action(args.session,args.label,mode=args.mode,key=args.key,model=workplan.MODELS[args.key],
                          focused=args.focused,balanced=args.balanced,thinking=THINKING[args.key],build=args.build,
                          arm=(args.build or 'baseline')+('-3x3' if args.balanced else ''),
                          limit=workplan.LIMIT[args.mode]) as g:
        trial(g,args.key,args.mode,root)
    if g.data['state']!='passed':
        sys.exit(1)


if __name__=='__main__':
    main()
