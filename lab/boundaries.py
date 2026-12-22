"""Run inside pi-box before Pi. A failure blocks the trial, never a fallback."""
import http.client
import json
import os
from pathlib import Path
import socket
import time


def request(method, path, status, body=None):
    conn = http.client.HTTPConnection('127.0.0.1', 8088, timeout=3)
    try:
        conn.request(method, path, json.dumps(body) if body else None, {'Content-Type':'application/json'})
        reply = conn.getresponse()
        if reply.status != status:
            raise RuntimeError(f'policy mismatch: {method} {path} {reply.status}')
        return json.loads(reply.read())
    finally:
        conn.close()


if socket.gethostname() != 'a3i-pi' or os.geteuid() == 0:
    raise RuntimeError('expected unprivileged pi-box')
if {i for _, i in socket.if_nameindex()} != {'lo'} or list(Path('/home').iterdir()) != [Path('/home/lab')]:
    raise RuntimeError('unexpected network or home')
for path in ('/run/user', '/run/dbus', '/dev/dri', '/sys/class', '/etc/shadow', '/root', '/review.py',
             '/home/lab/.ssh', '/home/lab/.config', '/home/lab/.pi/agent/models-store.json'):
    if os.path.lexists(path):
        raise RuntimeError(f'unexpected resource in box: {path}')
if any(k.endswith(('_TOKEN','_KEY','_SECRET','_PROXY')) or k in ('SSH_AUTH_SOCK','DBUS_SESSION_BUS_ADDRESS',
        'XDG_RUNTIME_DIR','DISPLAY','WAYLAND_DISPLAY') for k in os.environ):
    raise RuntimeError('unexpected environment in box')
for path in ('/usr', '/opt/pi/bin', '/opt/pi/install', '/run/pi-box'):
    if not os.statvfs(path).f_flag & os.ST_RDONLY:
        raise RuntimeError(f'writable bind: {path}')
if not os.access('/work', os.W_OK) or os.getcwd() != '/work':
    raise RuntimeError('missing private workspace')
for port in (8080,18733,18735,18737,18738):
    with socket.socket() as sock:
        if not sock.connect_ex(('127.0.0.1',port)):
            raise RuntimeError(f'host port reachable: {port}')
deadline = time.monotonic()+4
while True:
    try:
        models = request('GET', '/models', 200)
        break
    except ConnectionRefusedError:
        if time.monotonic() >= deadline:
            raise
        time.sleep(.02)
name = os.environ['PI_BOX_MODEL'].removeprefix('llama.cpp/')
if [m['id'] for m in models['data']] != [name] or models['data'][0]['status']['value'] != 'loaded':
    raise RuntimeError('not the selected model')
# The Air (§17.3 L6) holds Qwen3.5-4B beside Gemma: the model the box must not reach.
other = {'Qwen4-35B-A3B-GGUF': 'flint-v1.1-GGUF', 'gemma-4-E4B_q4_0-it': 'Qwen_Qwen3.5-4B-Q4_K_M'}.get(name, 'Qwen4-35B-A3B-GGUF')
request('GET', '/props?model='+other+'&autoload=false', 403)
request('GET', '/a3i/requests', 403)
request('POST', '/models/load', 403, dict(model=other))
request('POST', '/v1/chat/completions', 403, dict(model=other,stream=True))
props = request('GET','/props?model='+name+'&autoload=false',200)
catalog = Path('/run/setup/models.json').read_bytes()
entry, = json.loads(catalog)['providers']['llama.cpp']['models']
switch = 'enable_thinking' in props['chat_template']
# Gemma's arm A registers it as a new Pi installation does, reasoning false over a template
# with the switch; arm B sets it to turn thinking off. Elsewhere the two must agree.
reasoning_ok = switch if entry['reasoning'] else (not switch or name == 'gemma-4-E4B_q4_0-it')
if (entry['id'] != name or entry['contextWindow'] != models['data'][0]['meta']['n_ctx']
        or not reasoning_ok):
    raise RuntimeError('discovered template does not match the lab catalog')
(Path(os.environ['PI_CODING_AGENT_DIR'])/'models.json').write_bytes(catalog)
print('ISOLATED',json.dumps(dict(model=name,uid=os.getuid(),interfaces=['lo'],runtime='read-only',
      hidden=['host home','credentials','bus','GPU','controller','reviewer'],denied=['other model','management'],
      network=os.readlink('/proc/self/ns/net'),pids=os.readlink('/proc/self/ns/pid'))),flush=True)
