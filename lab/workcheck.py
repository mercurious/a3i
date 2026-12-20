#!/usr/bin/env python3
"""python3 workcheck.py SESSION LABEL cancel|inputs|scenes|feedback

Bounded interlock drill, pinned model check or offline browser discrimination.
Stop the cancel drill via the console or CLI. Inputs and scenes must pass before
the corresponding trials; a failure is not a failed model assignment.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import parity
import run
import scene
import witness
import workbox
import workguard
import workloads
import workplan
import workspace


def cancel(g):
    t = g.t
    cmd = workbox.base('a3i-drill') + ['--', 'python3', '-I', '-c',
        'import socket,time;print(socket.gethostname(), socket.if_nameindex(),flush=True);time.sleep(90)']
    t.emit('command', 'Wait up to 90 s inside an empty network namespace. No inference.', title='Cancellation drill')
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, text=True) as proc:
        try:
            output = proc.stdout.readline().strip()
            t.emit('output', output)
            if 'a3i-drill' not in output or "'lo'" not in output:
                raise RuntimeError('missing drill handshake')
            t.update(action='Awaiting stop command', sandbox='Bubblewrap · loopback only')
            print('Drill armed', flush=True)
            while proc.poll() is None:
                g.check()
                try:
                    proc.wait(timeout=.15)
                except subprocess.TimeoutExpired:
                    continue
            raise RuntimeError('not cancelled in time')
        finally:
            start = time.monotonic()
            proc.terminate()
            status = proc.wait(timeout=3)
            g.data.update(box_status=status, drain_s=time.monotonic()-start)
            t.emit('stop', f'Private box reaped: {status}')


def inputs(g):
    t = g.t
    g.data['files'] = {}
    t.update(action='Recording machine and build identity')
    with g.blocking():
        g.data['machine'] = parity.machine()
        for key, name in workplan.MODELS.items():
            t.update(action=f'Checking every byte of {name}')
            g.data['files'][key] = workguard.files(t, key, verify=True)
            t.emit('check', json.dumps(g.data['files'][key], indent=1), title=name+' · SHA-256 matched', **{'pass': True})
            g.check()
    # Capture only public inputs. No state from the owner's Pi installation.
    source = workbox.LAB
    trials = ['workplan.py', 'workloads.py', 'scene.py', 'workbox.py']
    for root in ('workloads', 'scene', 'workbox'):
        trials += [str(p.relative_to(source)) for p in (source/root).rglob('*') if p.is_file() and '__pycache__' not in p.parts]
    g.data.update(fixtures={n:run.sha256(source / n) for n in sorted(trials)},
                  briefs={**workloads.BRIEFS, 'creative':workplan.CREATIVE.split('\n\n')[0]+'\n\n'+scene.INSTRUCTIONS},
                  limits=workplan.LIMIT, trials=workplan.TRIALS, sampler=workplan.SAMPLER, context=65536,
                  code=workplan.original('qwen4'), speedometer=workplan.speedometer('qwen4', int(time.time()*1000)))
    t.emit('check', 'Both signatures and sizes match parity.py. Three briefs, tools, limits, original-code task and frame gates frozen.',
           title='Inputs verified', **{'pass': True})
    t.note('Both model files verified. Shipped hybrid, no draft, 65,536. Primary: median ms per delivered token on three completed original-code replies of at least 512 tokens each. Require ≥5% saved, ≥118 FPS worst and ≤1.1% Chrome late reading.')


def scenes(g):
    t = g.t
    t.update(action='Checking blank, broken, moving and working scenes', sandbox='Bubblewrap · offline Chrome · software rendering')
    t.emit('command', 'Open calibration pages, drag the canvas, press R, compare to a second run at the same animation frames.')
    out = g.results / 'browser'
    with g.blocking():
        passed = scene.prove(out)
    proof = json.loads((out / 'proof.json').read_text())
    for name, report in proof['cases'].items():
        ids = [t.capture(out / name / file) for file in report['images']]
        t.emit('browser', report['text'], title=f'Calibration: {name}', images=ids, **{'pass':report['pass']})
    if not passed:
        raise RuntimeError('browser discrimination failed; creative tasks blocked')
    t.update(independent='Working 2D and WebGL accepted; blank, failed import and motion without camera input rejected.')
    t.note('Offline browser proven on five controls. Still images are inert; drag and reset use real input against a matched animation clock.')
    workguard.save(t.root.parent / 'browser.json', dict(label=t.id, checker=run.sha256(Path(scene.__file__)),
                                                       runtime=run.sha256(scene.FILES/'serve.py')))


def feedback(g):
    """The actual text tool in a box. A green check must go stale even for a harmless edit."""
    t = g.t
    work = t.root / 'work'
    work.mkdir()
    revisions = workspace.Revisions(g, work)
    t.update(action='Checking the command and stale-revision rejection', sandbox='Separate agent and browser namespaces')
    with tempfile.TemporaryDirectory(dir=os.environ['XDG_RUNTIME_DIR']) as tmp:
        sockets = Path(tmp)
        cmd = workbox.base('a3i-pi') + [
            '--ro-bind', str(sockets), '/run/pi-box', '--bind', str(work), '/work',
            '--ro-bind', str(workbox.LAB/'scene-check'), '/opt/lab/scene-check',
            '--ro-bind', str(scene.FILES/'calibration.js'), '/calibration.js',
            '--remount-ro', '/', '--', 'bash', '-ec']
        with revisions.server(sockets):
            for case, markup, expected in [
                ('blank', '', 'blank or insufficient'),
                ('broken import', '<script type=\"module\" src=\"missing.js\"></script>', 'HTTP 404 missing.js'),
                ('working', '<script type=\"module\" src=\"calibration.js\"></script>', 'PASS')]:
                g.check()
                t.emit('command', 'scene-check', title='Testing '+case+' control')
                html = '<canvas width=\"640\" height=\"360\"></canvas>'+markup
                script = 'cd /work; cp /calibration.js .; echo \"$1\" > index.html; exec /opt/lab/scene-check'
                with g.blocking():
                    p = subprocess.run([*cmd, script, 'check', html], stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, timeout=50)
                if p.returncode != (0 if case=='working' else 1) or expected not in p.stdout or revisions.error:
                    raise RuntimeError(f'{case}: {p.returncode}: {p.stdout} {p.stderr}')
                t.emit('output',p.stdout,title='Returned to shell · exit '+str(p.returncode))
        subprocess.run([*cmd, 'echo >> /work/index.html'], stdin=subprocess.DEVNULL, timeout=4, check=True)
    t.handoff()
    verdict = revisions.verify(revisions.final())
    g.data['stale_check'] = verdict
    if verdict['pass'] or verdict['self'] or not verdict['independent']['pass']:
        raise RuntimeError('expected a stale self-check and working independent render')
    t.update(outcome='Correctly rejected an untested edit, despite a clean render.')
    t.note('The model-facing command returned the actual import error and successful input measurements. A later newline invalidated the pass; the independently working revision was not credited.')
    workguard.save(t.root.parent / 'feedback.json', dict(label=t.id, tool=run.sha256(workbox.LAB/'scene-check')))


if __name__ == '__main__':
    actions = {'cancel': cancel, 'inputs': inputs, 'scenes': scenes, 'feedback': feedback}
    if len(sys.argv) != 4 or sys.argv[3] not in actions:
        sys.exit(__doc__)
    _, session, label, operation = sys.argv
    try:
        with workguard.action(session, label, hardware=operation != 'cancel',
                              mode='control' if operation=='cancel' else 'proof', arm=operation, limit=240) as guard:
            guard.t.start()
            actions[operation](guard)
    except witness.Stop as e:
        print(e)
        sys.exit(2)
