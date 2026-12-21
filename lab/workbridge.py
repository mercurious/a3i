"""pi-box's private loopback, restricted to one loaded worker on the lab governor.

The box sees only a per-trial Unix socket. Never tunnel arbitrary headers,
URLs, multimodal inputs or server options. Rebuild the outbound JSON and
retain Pi's actual outgoing settings, assistant history and server IDs.
"""
import contextlib
import hashlib
import http.client
import http.server
import json
import os
import socket
import subprocess
import threading
import time
import urllib.parse

import b7_router as svc
import bench
import console
import gate2
import progress
import run
import workplan

PI_BOX_PORT = 18738
IN_BOX = 'http://127.0.0.1:8088'
PATH = '/v1/chat/completions'


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def history(messages):
    if not isinstance(messages, list) or not messages:
        raise ValueError('missing conversation')
    out = []
    for m in messages:
        if not isinstance(m, dict) or m.get('role') not in ('user', 'assistant', 'system', 'tool'):
            raise ValueError('invalid chat message')
        content = m.get('content') or ''
        if isinstance(content, list):
            if not all(isinstance(p, dict) and p.get('type') == 'text' and isinstance(p.get('text'), str) for p in content):
                raise ValueError('only text is allowed')
            content = '\n'.join(part['text'] for part in content)
        if not isinstance(content, str):
            raise ValueError('only text is allowed')
        item = dict(role=m['role'], content=content)
        for key in ('tool_calls', 'tool_call_id', 'reasoning_content', 'name'):
            if key in m:
                item[key] = m[key]
        out.append(item)
    return out


def body_for(key, data, arm=None):
    if (not isinstance(data, dict) or data.get('model') != workplan.NAMES[key]
            or data.get('stream') is not True or not isinstance(data.get('tools', []), list)):
        raise ValueError('expected a streamed request to the selected model')
    out = dict(model=data['model'], messages=history(data.get('messages')), stream=True,
               stream_options=dict(include_usage=True), cache_prompt=True,
               max_tokens=workplan.AIR_MAX_TOKENS if key in workplan.AIR else 16384, **workplan.SAMPLER)
    if data.get('tools'):
        out['tools'] = data['tools']
    if key in workplan.AIR:
        # Arm A sends nothing about thinking, as Pi does for Gemma as installed; arm B turns it off.
        thinking = workplan.AIR_ARMS[arm]['thinking']
        options = data.get('chat_template_kwargs')
        if thinking is None and options is not None or thinking is not None and (
                not isinstance(options, dict) or options.get('enable_thinking') is not thinking):
            raise ValueError(f'Pi did not send arm {arm} thinking')
        if thinking is not None:
            out['chat_template_kwargs'] = dict(enable_thinking=thinking)
    if key == 'qwen4':
        options = data.get('chat_template_kwargs', {})
        if options.get('enable_thinking') is not False:
            raise ValueError('Pi did not request Qwen4 thinking off')
        out['chat_template_kwargs'] = dict(enable_thinking=False, preserve_thinking=True)
    return out


def props_path(name):
    return '/props?' + urllib.parse.urlencode(dict(model=name, autoload='false'))


def template(key):
    name = workplan.NAMES[key]
    props = run.http_json(svc.GOV + props_path(name), timeout=10)
    src = props['chat_template']
    if key == 'gemma' and not all(x in src for x in ('enable_thinking', '<|tool_call>', '<|tool_response>')):
        raise RuntimeError('unexpected Gemma chat template')
    if key == 'qwen4' and not all(x in src for x in ('enable_thinking', "'off'", '<tool_call>')):
        raise RuntimeError('unexpected Qwen4 chat template')
    if key == 'flint' and not all(x in src for x in ('reasoning_content', '<arg_key>', '<|observation|>')):
        raise RuntimeError('unexpected Flint chat template')
    probe = dict(model=name, messages=[dict(role='user', content='Read the supplied record.')])
    prompts = [run.http_json(svc.GOV + '/apply-template', {**probe, 'chat_template_kwargs': {'enable_thinking': v}},
                             timeout=10)['prompt'] for v in (False, True)]
    if key == 'qwen4' and not ('effort is set to off' in prompts[0] and prompts[0].rstrip().endswith('<think></think>')):
        raise RuntimeError('Qwen4 thinking is not off in the rendered prompt')
    if key == 'flint' and (prompts[0] != prompts[1] or 'enable_thinking' in src):
        raise RuntimeError('Flint thinking control changed; inspect rendered prompts')
    if key == 'gemma' and ('<|think|>' in prompts[0] or '<|think|>' not in prompts[1]):
        raise RuntimeError('Gemma thinking switch not in the rendered prompt')
    return dict(sha256=digest(src), switch=prompts[0]!=prompts[1], prompts=prompts,
                caps=props.get('chat_template_caps'), sampler=props.get('default_generation_settings', {}).get('params', {}).get('samplers'))


class Filter(http.server.BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def log_message(self, *args):
        pass

    def reply(self, status, body):
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def deny(self):
        self.reply(403, {'error': {'message':'outside selected model route'}})

    def allowed(self):
        return self.headers.get('Host') == '127.0.0.1:8088' and console.owner_socket(self.client_address[1], PI_BOX_PORT)

    def do_GET(self):
        b = self.server.bridge
        if not self.allowed() or self.path not in ('/models', props_path(b.name)):
            self.deny()
            return
        try:
            b.g.check()
            data = run.http_json(svc.GOV + self.path, timeout=8)
            if self.path == '/models':
                item, = [m for m in data['data'] if m['id'] == b.name and m['status']['value'] == 'loaded']
                data = {'data':[dict(id=item['id'], status=dict(value='loaded'), meta=dict(n_ctx=workplan.AIR_CTX if b.key in workplan.AIR else bench.CTX))]}
            else:
                data = {k:data[k] for k in ('chat_template', 'chat_template_caps') if k in data}
                if digest(data['chat_template']) != b.g.data['template']['sha256']:
                    raise ValueError('discovery template differs from selected worker')
            b.discovery.append(self.path)
            self.reply(200, data)
        except Exception as e:
            b.error = e
            self.reply(502, {'error':{'message':'private discovery failed'}})

    def do_POST(self):
        b = self.server.bridge
        if (not self.allowed() or self.path != PATH or self.headers.get_content_type() != 'application/json'
                or len(self.headers.get_all('Content-Length', [])) != 1 or self.headers.get('Transfer-Encoding')):
            self.deny()
            return
        try:
            size = int(self.headers['Content-Length'])
            if not 0 < size <= 2 << 20:
                raise ValueError('invalid request size')
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or data.get('model') != b.name:
                self.deny()
                return
            body = body_for(b.key, data, b.g.t.meta.get('arm'))
        except (TypeError, ValueError, AttributeError, RecursionError) as e:
            b.error = e
            self.reply(400, {'error':{'message':'invalid private request'}})
            return
        if not b.lock.acquire(blocking=False):
            self.reply(409, {'error':{'message':'one inference at a time'}})
            return
        try:
            b.forward(self, data, body)
        except Exception as e:
            if not b.closing:
                b.error = e
                if not b.streaming:
                    self.reply(502, {'error':{'message':'private inference failed'}})
        finally:
            b.lock.release()


class CallLimit(RuntimeError):
    """Pi exhausted the private request budget before handing back."""


class Bridge:
    def __init__(self, guard, key):
        self.g = guard
        self.key = key
        self.name = workplan.NAMES[key]
        self.lock = threading.Lock()
        self.error = self.upstream = None
        self.streaming = self.closing = False
        self.discovery = []
        self.calls = []
        self.g.data.update(discovery=self.discovery, calls=self.calls, bridge_port=PI_BOX_PORT)
        self.last_reasoning = ''

    def forward(self, handler, data, body):
        self.g.check()
        trial = self.g.t
        if '/models' not in self.discovery or props_path(self.name) not in self.discovery:
            raise RuntimeError('no cold model and template discovery')
        messages = body['messages']
        if not self.calls and trial.meta.get('previous'):
            old=self.g.prior_wire
            receipt=self.g.history[-1]
            if (len(messages)!=len(old)+2 or messages[:-2]!=old or messages[-1]['role']!='tool'
                    or messages[-2]['tool_calls'][-1]['id']!=receipt['toolCallId']
                    or messages[-1]['tool_call_id']!=receipt['toolCallId']
                    or receipt['content'][0]['text'] not in messages[-1]['content']):
                raise RuntimeError('interrupted Pi history did not replay exactly')
            self.g.claim.touch(exist_ok=False)
            self.g.data['continuation']['verified_messages']=len(messages)
            trial.emit('check',f'{len(messages)} original messages and interrupted tool receipt verified on the wire.',
                       title='Verified continuity',**{'pass':True})
        prior = [m for m in messages if m['role']=='assistant']
        replay = prior[-1].get('reasoning_content', '') if prior else ''
        tools = [x['function']['name'] for x in body.get('tools', [])]
        allowed = set(self.g.data['allowed_tools'])
        if not set(tools) <= allowed or (not self.calls and set(tools)!=allowed):
            raise RuntimeError('unexpected tools on private request')
        args = {k:data[k] for k in ('model','temperature','seed','stream','chat_template_kwargs','max_tokens') if k in data}
        call = dict(incoming=args, tools=tools, messages=len(messages),
                    sent={k:v for k,v in body.items() if k not in ('messages','tools')},
                    tool_results=sum(m['role']=='tool' for m in messages),
                    prior_replayed=(not self.last_reasoning or replay.strip()==self.last_reasoning.strip()),
                    reasoning_in_bytes=len(replay.encode()), request_sha256=digest(json.dumps(body)))
        if trial.meta.get('history'):
            call['command_counts']=sum(m['role']=='tool' and '[Pi command history:' in m['content'] for m in messages)
        if not call['prior_replayed']:
            raise ValueError('reasoning was not returned on the next turn')
        if len(self.calls)>=160:
            raise CallLimit('160-request limit reached')
        self.calls.append(call)
        with (trial.root / 'wire.jsonl').open('a') as f:
            f.write(json.dumps(data) + '\n')
        if len(self.calls)==1:
            trial.emit('wire', json.dumps(call['sent'],indent=1)+'\nTools: '+', '.join(tools), fold='Inspect private request settings')
            for msg in messages:
                if msg['role']=='system':
                    trial.emit('prompt', msg['content'], title='System prompt', fold='Read system prompt')
        progress.asked(body)
        self.streaming = False
        with contextlib.closing(http.client.HTTPConnection('127.0.0.1', gate2.GOVERNOR_PORT, timeout=300)) as conn:
            self.upstream = conn
            begin = time.monotonic()
            conn.request('POST', PATH, json.dumps(body).encode(), {'Content-Type':'application/json','X-A3i-Session':trial.id})
            response = conn.getresponse()
            if response.status != 200:
                raise RuntimeError(f'private governor HTTP {response.status}: {response.read(512)!r}')
            handler.send_response(200)
            handler.send_header('Content-Type', 'text/event-stream')
            handler.send_header('Cache-Control', 'no-store')
            handler.end_headers()
            self.streaming = True
            reasoning = []
            finish = None
            done = False
            for line in response:
                self.g.check()
                if line.strip() == b'data: [DONE]':
                    done = True
                    break
                if line.startswith(b'data: {'):
                    event = json.loads(line[6:])
                    for choice in event.get('choices', []):
                        delta = choice.get('delta') or {}
                        if delta.get('reasoning_content'):
                            reasoning.append(delta['reasoning_content'])
                        if choice.get('finish_reason'):
                            finish = choice['finish_reason']
                handler.wfile.write(line)
            response.read()
            end = time.monotonic()
            if not done or not finish:
                raise RuntimeError('incomplete private response')
            self.last_reasoning = ''.join(reasoning)
            call.update(reasoning_out_bytes=len(self.last_reasoning.encode()), finish=finish)
            row = self.g.record(begin, end, self.key, f'Pi {len(self.calls)}', finish=finish)
            call['governor_id'] = row['observed']['id']
            handler.wfile.write(b'data: [DONE]\n\n')
            self.upstream = None

    def close(self):
        self.closing = True
        sock = self.upstream and self.upstream.sock
        if sock:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)


@contextlib.contextmanager
def serve(g, key, sockets):
    """Same socat loopback as pi-box, but the outside endpoint is the filter, never 8088."""
    g.data['template'] = template(key)
    b = Bridge(g, key)
    path = sockets / 'gov.sock'
    with http.server.ThreadingHTTPServer(('127.0.0.1', PI_BOX_PORT), Filter) as server:
        server.bridge = b
        thread = threading.Thread(target=server.serve_forever, kwargs=dict(poll_interval=.1), daemon=True)
        thread.start()
        env = {'PATH':'/usr/bin', 'PI_BOX_PORT':str(PI_BOX_PORT)}
        cmd = ['socat',f'UNIX-LISTEN:{path},mode=0600,fork,max-children=6', 'TCP:127.0.0.1:'+env['PI_BOX_PORT']]
        with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, env=env, start_new_session=True) as bridge:
            try:
                deadline = time.monotonic()+4
                while not path.is_socket():
                    if bridge.poll() is not None or time.monotonic()>=deadline:
                        raise RuntimeError('private gateway unavailable')
                    time.sleep(.02)
                yield b
            finally:
                b.close()
                if bridge.poll() is None:
                    os.killpg(bridge.pid, 15)
                bridge.wait(timeout=3)
                server.shutdown()
                thread.join(timeout=3)
                if not b.lock.acquire(timeout=5):
                    raise RuntimeError('private gateway did not drain')
