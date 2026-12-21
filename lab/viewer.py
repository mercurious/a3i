#!/usr/bin/env python3
"""python3 viewer.py SESSION [--port 18739]

An owner-driven viewer, not a server for submissions. Send a rendered PNG and
receive bounded pointer/keyboard events; no bundle bytes or CDP address ever
reach the owner's browser. One offline Chrome, only on demand, idle teardown.
"""
import argparse
import contextlib
import http.server
import json
import math
from pathlib import Path
import secrets
import tempfile
import time

import bench
import console
import run
import scene
import witness
import workguard
import workspace


def entries(session):
    root = workguard.OUT / session
    with contextlib.closing(witness.connect(session)) as db:
        cases = list(witness.rows(db))
    out = {}
    for r in cases:
        if r['meta']['mode']!='creative' and r['meta'].get('arm')!='feedback':
            continue
        record = root / r['id'] / 'result.json'
        if not r['ended'] or not record.is_file():
            continue
        data = json.loads(record.read_text())
        if 'final_digest' in data and (witness.directory(session)/r['id']/'final/index.html').is_file():
            out[r['id']] = data['final_digest']
    return out


def send(dev, event):
    kind = event['kind']
    if kind=='key':
        key = event['key']
        if len(key)!=1 or not 'a'<=key<='z':
            raise ValueError('only letters accepted')
        dev.key(key)
        return
    x,y = event['x'],event['y']
    if not (0<=x<scene.WIDTH and 0<=y<scene.HEIGHT):
        raise ValueError('pointer outside viewport')
    if kind=='wheel':
        dy = event['dy']
        if not math.isfinite(dy) or abs(dy)>500:
            raise ValueError('invalid zoom')
        dev.call('Input.dispatchMouseEvent',type='mouseWheel',x=x,y=y,deltaX=0,deltaY=dy)
        return
    action = {'down':'mousePressed','up':'mouseReleased','move':'mouseMoved'}[kind]
    dev.call('Input.dispatchMouseEvent',type=action,x=x,y=y,button='left',
             buttons=0 if kind=='up' else 1,clickCount=1 if kind!='move' else 0)


class Player:
    def __init__(self,session):
        self.session = session
        self.checked = 0
        self.stack = contextlib.ExitStack()
        self.token = None
        self.reason = 'Select an artifact to begin.'

    def stop(self,reason):
        self.token = None
        self.reason = reason
        # Even a stalled renderer is reaped by scene.browser's outer finally.
        with contextlib.suppress(scene.HarnessError, scene.SceneError, OSError):
            self.stack.close()

    def available(self):
        with contextlib.closing(witness.connect(self.session)) as db:
            if witness.status(db)['active']:
                raise witness.Stop('Preview paused while the laboratory is running.')
        if run.http_json(bench.INSTALLED+'/a3i/requests?since=18446744073709551615',timeout=2)['active']:
            raise witness.Stop('Preview stopped for installed inference.')

    def start(self,run):
        if self.token:
            raise ValueError('Another preview is open. Close it first.')
        self.available()
        wanted = entries(self.session)[run]
        # Snapshot again, even though the agent has gone. Reject subsequent
        # changes and never mount an untrusted directory into the renderer.
        files = workspace.read(witness.directory(self.session)/run/'final')
        if workspace.digest(files)!=wanted or 'index.html' not in files:
            raise ValueError('Missing or changed frozen artifact.')
        tmp = self.stack.enter_context(tempfile.TemporaryDirectory(prefix='a3i-view-'))
        bundle = Path(tmp)/'bundle'
        workspace.freeze(files,bundle)
        self.dev = self.stack.enter_context(scene.browser(bundle, seconds=10))
        self.stack.enter_context(self.dev.page(controlled=False))
        self.token = secrets.token_hex(16)
        self.deadline = time.monotonic()+180
        self.last = time.monotonic()
        return {'id':self.token,'digest':wanted}

    def frame(self,events):
        if not isinstance(events,list) or len(events)>32:
            raise ValueError('expected at most 32 inputs per frame')
        self.last = time.monotonic()
        self.dev.received = 0  # scene's byte cap now applies per input/frame.
        self.dev.deadline = min(self.deadline,self.last+5)
        for event in events:
            send(self.dev,event)
        return self.dev.screenshot()

    def expire(self):
        if not self.token:
            return
        now = time.monotonic()
        if now-self.last>6 or now>self.deadline:
            self.stop('Preview expired. Start again to reopen the frozen scene.')
        elif now-self.checked>.5:
            self.checked=now
            try:
                self.available()
            except (OSError,ValueError,witness.Stop) as e:
                self.stop(str(e))


class Server(http.server.HTTPServer):
    # --die-with-parent follows the launching Linux thread. Keep that thread
    # alive across /start and all subsequent frames, not just one HTTP request.
    def service_actions(self):
        self.player.expire()


class Handler(console.Handler):
    timeout = 2

    def do_GET(self):
        route = self.path.partition('?')[0]
        # The static viewer can be opened by a link from the lab's other port.
        # All data, including the list, requires the normal same-origin checks.
        linked = (route=='/' and self.headers.get('Sec-Fetch-Mode')=='navigate'
                  and self.headers.get('Host')==f'127.0.0.1:{self.server.server_port}'
                  and console.owner_socket(self.client_address[1],self.server.server_port))
        if not linked and not self.allowed():
            return
        if route=='/':
            self.reply(Path(__file__).with_name('viewer.html').read_bytes(),'text/html; charset=utf-8')
        elif route=='/list':
            self.reply(entries(self.server.work))
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.allowed():
            return
        if (self.headers.get('X-A3i-Preview')!='input' or self.headers.get('Content-Type')!='application/json'
                or self.headers.get('Origin')!=f'http://127.0.0.1:{self.server.server_port}'):
            self.send_error(403)
            return
        p = self.server.player
        data = None
        try:
            n = int(self.headers.get('Content-Length',0))
            if not 0<n<=8192:
                raise ValueError('bad input length')
            data = json.loads(self.rfile.read(n))
            if not isinstance(data,dict):
                raise ValueError('expected JSON object')
            if self.path=='/start':
                result = p.start(witness.identifier(data['run']))
            elif not p.token or data.get('id')!=p.token:
                result = {'error':p.reason if not p.token else 'Another preview is open.'}
            elif self.path=='/frame':
                result = p.frame(data['events'])
            elif self.path=='/close':
                p.stop('Preview closed.')
                result = {'closed':True}
            else:
                raise ValueError('unknown input')
            self.reply(result,'image/png' if isinstance(result,bytes) else 'application/json')
        except (OSError,ValueError,KeyError,TypeError,OverflowError,scene.HarnessError,scene.SceneError,witness.Stop) as e:
            if not p.token or (isinstance(data,dict) and data.get('id')==p.token):
                p.stop('Preview closed.')
            self.reply({'error':scene.clean(e)},code=409)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session')
    parser.add_argument('--port',type=int,default=18739)
    args=parser.parse_args()
    with Server(('127.0.0.1',args.port),Handler) as server:
        server.work=witness.identifier(args.session)
        server.player=Player(server.work)
        print(f'viewer.py: http://127.0.0.1:{args.port}/',flush=True)
        try:
            server.serve_forever(poll_interval=.75)
        finally:
            server.player.stop('Viewer stopped.')


if __name__=='__main__':
    main()
