#!/usr/bin/env python3
"""Offline scene browser. Run from the repo, with new private output directories:

    python3 lab/scene.py prove OUT
    python3 lab/scene.py check FROZEN_BUNDLE OUT
    python3 lab/scene.py preview FROZEN_BUNDLE OUT

Use only a trusted, immutable, symlink-free snapshot of the task files. Preview
prints PNG paths; view those stills locally, never open the HTML on the host.
The owner supplies terminal input, not browser code. No listener on the host.
"""
import argparse
import base64
import contextlib
import json
import os
from pathlib import Path
import select
import struct
import subprocess
import sys
import tempfile
import time
import zlib

import workbox

INSTRUCTIONS = """Open your pagoda in the provided offline browser as soon as you have
a first version. Inspect the render report and console. Exercise the
camera and reset. Diagnose failures, edit your files and rerun the
checks until they pass or time runs out. Test the exact version you
deliver. Report what you actually verified, how to open it and any
remaining faults. Do not claim success on an untested version.

Run `scene-check` (no arguments) on the current task directory. It serves
index.html in a new offline Chrome at http://127.0.0.1:8765/index.html inside
its own sandbox. Use browser-native Canvas 2D or software WebGL, relative
local assets and scripts only. No CDN, installs, workers, frames or eval.
Make the main canvas visible and unobstructed (at least 320x200 CSS pixels
at 960x600). Primary mouse drag from its center must visibly change the view;
R must restore the original view promptly. Use requestAnimationFrame for
animation, not wall-clock timers. The check compares screenshots at matching
animation frames with and without real drag and R input. It reports text;
the owner reviews the stills and judges the design separately."""

FILES = Path(__file__).resolve().with_suffix('')
CHROME = '/opt/google/chrome'
ORIGIN = 'http://127.0.0.1:8765/'
ENTRY = ORIGIN + 'index.html'
WIDTH, HEIGHT = 960, 600


class HarnessError(Exception):
    """The browser or measurement path failed, not a technical verdict."""


class SceneError(Exception):
    """A scene could not be inspected or operated."""


def clean(value, limit=220):
    # Strip terminal controls, line breaks and lone surrogates from page output.
    return ''.join(c if c.isprintable() else ' ' for c in str(value)[:limit]).strip()


def location(frame):
    stack = frame.get('stackTrace', frame.get('stack', {}))
    if stack.get('callFrames'):
        frame = stack['callFrames'][0]
    url = clean(frame.get('url', ''), 120).removeprefix(ORIGIN)
    if 'lineNumber' in frame:
        url += f":{frame['lineNumber'] + 1}:{frame.get('columnNumber', 0) + 1}"
    return url or 'page'


class Browser:
    """One outstanding CDP message. Bound framing, event volume and total time."""

    def __init__(self, proc, seconds):
        self.proc = proc
        self.deadline = time.monotonic() + seconds
        self.buf = bytearray()
        self.stderr = bytearray()
        self.seq = self.received = 0
        self.session = None
        self.loaded = set()
        self.pending = {}
        self.errors = []
        self.console = []

    def note(self, line, error=True):
        lines = self.errors if error else self.console
        line = clean(line, 320)
        if line not in lines and len(lines) < (8 if error else 4):
            lines.append(line)

    def event(self, method, p):
        if method == 'Page.lifecycleEvent' and p['name'] == 'load':
            self.loaded.add(p['loaderId'])
        elif method == 'Page.javascriptDialogOpening':
            raise SceneError('blocking dialog: ' + clean(p['message']))
        elif method == 'Page.windowOpen':
            self.note('unexpected window: ' + clean(p['url']))
        elif method == 'Runtime.exceptionThrown':
            exc = p['exceptionDetails']
            self.note(f"uncaught {location(exc)} {clean(exc.get('exception', {}).get('description', exc['text']))}")
        elif method == 'Runtime.consoleAPICalled':
            args = [clean(a.get('value', a.get('description', a['type']))) for a in p['args'][:5]]
            self.note(f"console.{p['type']} {location(p)} {' '.join(args)}", p['type'] in ('error', 'assert'))
        elif method == 'Log.entryAdded':
            entry = p['entry']
            if entry['level'] in ('warning', 'error'):
                self.note(f"{entry['source']} {location(entry)} {clean(entry['text'])}", entry['level'] == 'error')
        elif method == 'Network.requestWillBeSent':
            url = p['request']['url']
            src = location(p['initiator'])
            self.pending[p['requestId']] = f'{clean(url, 140).removeprefix(ORIGIN)} from {src}'
            if not url.startswith((ORIGIN, 'data:', 'blob:' + ORIGIN)):
                self.note(f'offline resource {clean(url, 140)} from {src}')
        elif method == 'Network.responseReceived':
            status = p['response']['status']
            if status >= 400:
                self.note(f"HTTP {status} {self.pending.get(p['requestId'], location(p['response']))}")
        elif method in ('Network.loadingFinished', 'Network.loadingFailed'):
            request = self.pending.pop(p['requestId'], 'resource')
            if method == 'Network.loadingFailed':
                self.note(f"failed {request}: {clean(p.get('blockedReason', p['errorText']))}")

    def read(self):
        start = 0
        while True:
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise HarnessError('browser deadline exceeded')
            end = self.buf.find(0, start)
            if end >= 0:
                message = json.loads(self.buf[:end])
                del self.buf[:end + 1]
                return message
            start = len(self.buf)
            ready, _, _ = select.select([self.proc.stdout, self.proc.stderr], [], [], remaining)
            for stream in ready:
                chunk = os.read(stream.fileno(), 65536)
                self.received += len(chunk)
                if not chunk:
                    raise HarnessError('browser pipe closed: ' + clean(self.stderr.decode(errors='replace')))
                if self.received > 32 << 20 or len(self.buf) + len(chunk) > 4 << 20:
                    raise HarnessError('browser output limit exceeded')
                if stream == self.proc.stderr:
                    self.stderr.extend(chunk[:2048 - len(self.stderr)])
                else:
                    self.buf.extend(chunk)

    def receive(self):
        message = self.read()
        if 'id' in message:
            if message['id'] != self.seq or 'error' in message:
                raise HarnessError('CDP: ' + clean(message.get('error', 'unexpected reply')))
            return message['result']
        if message.get('sessionId') == self.session:
            self.event(message['method'], message['params'])

    def call(self, method, **params):
        self.seq += 1
        request = dict(id=self.seq, method=method, params=params)
        if self.session:
            request['sessionId'] = self.session
        data = json.dumps(request).encode() + b'\0'
        # All outbound commands are short and fixed by the controller. One
        # atomic write, only after the previous reply drained the command pipe.
        if len(data) > select.PIPE_BUF or self.proc.stdin.write(data) != len(data):
            raise HarnessError('invalid browser command size')
        while (reply := self.receive()) is None:
            pass
        return reply

    def evaluate(self, expression, **options):
        reply = self.call('Runtime.evaluate', expression=expression, returnByValue=True, **options)
        if 'exceptionDetails' in reply:
            raise SceneError('page evaluation failed: ' + clean(reply['exceptionDetails']['text']))
        return reply['result'].get('value')

    @contextlib.contextmanager
    def page(self, controlled=True):
        context = self.call('Target.createBrowserContext')['browserContextId']
        target = self.call('Target.createTarget', url='about:blank', browserContextId=context)
        self.session = self.call('Target.attachToTarget', **target, flatten=True)['sessionId']
        self.pending.clear()
        for domain in ('Page', 'Runtime', 'Network', 'Log'):
            self.call(domain + '.enable')
        self.call('Page.setLifecycleEventsEnabled', enabled=True)
        self.call('Emulation.setDeviceMetricsOverride', width=WIDTH, height=HEIGHT, deviceScaleFactor=1, mobile=False)
        if controlled:
            self.call('Page.addScriptToEvaluateOnNewDocument', source=(FILES / 'clock.js').read_text())
        nav = self.call('Page.navigate', url=ENTRY)
        if 'errorText' in nav:
            raise HarnessError('entry navigation: ' + clean(nav['errorText']))
        while nav['loaderId'] not in self.loaded:
            self.receive()
        world = self.call('Page.createIsolatedWorld', frameId=nav['frameId'])
        self.world = world['executionContextId']
        yield
        for pending in list(self.pending.values())[:3]:
            self.note('unfinished request ' + pending)
        self.session = None
        self.call('Target.disposeBrowserContext', browserContextId=context)

    def canvas(self):
        # Query an isolated world, not properties or methods supplied by the page.
        info = self.evaluate('''(() => {
            if (location.pathname !== '/index.html') return null;
            let best = null, area = 0, canvas = null;
            for (const c of document.querySelectorAll('canvas')) {
                const b = c.getBoundingClientRect();
                const x = Math.max(0, Math.ceil(b.left)), y = Math.max(0, Math.ceil(b.top));
                const w = Math.min(innerWidth, Math.floor(b.right)) - x;
                const h = Math.min(innerHeight, Math.floor(b.bottom)) - y;
                if (w <= 0 || h <= 0 || w*h <= area || !c.checkVisibility({opacityProperty:true,
                    visibilityProperty:true}) || document.elementFromPoint(x+w/2,y+h/2) !== c) continue;
                area = w*h;
                canvas = c;
                best = [x,y,w,h,c.width,c.height];
            }
            if (!canvas) return null;
            // Don't mistake a CSS or body background behind an empty 2D
            // canvas for drawn pixels. For WebGL measure the compositor.
            if (canvas.width && canvas.height && canvas.getContext('2d')) {
                const probe = document.createElement('canvas');
                probe.width = 64;
                probe.height = 40;
                const ctx = probe.getContext('2d');
                ctx.drawImage(canvas, 0, 0, 64, 40);
                const p = ctx.getImageData(0,0,64,40).data;
                if (!p.some((v,i) => v !== p[i%4])) best.push('blank');
            }
            return best;
        })()''', contextId=self.world)
        if info is None:
            raise SceneError('no visible canvas with an exposed center at index.html')
        x, y, w, h, cw, ch = info[:6]
        if not (320 <= w <= WIDTH and 200 <= h <= HEIGHT and cw and ch):
            raise SceneError(f'canvas {cw}x{ch}, visible {w}x{h} (need 320x200)')
        if len(info) > 6:
            raise SceneError(f'canvas {cw}x{ch}, visible {w}x{h}; blank or insufficient 2D scene pixels')
        return info

    def tick(self, frames=1):
        for _ in range(frames):
            self.evaluate('void window.__labFrame()')

    def drag(self, x, y, dx, dy, controlled=False):
        send = self.call
        send('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y)
        send('Input.dispatchMouseEvent', type='mousePressed', x=x, y=y, button='left', buttons=1, clickCount=1)
        for i in range(1, 7):
            send('Input.dispatchMouseEvent', type='mouseMoved', x=x+dx*i/6, y=y+dy*i/6, button='left', buttons=1)
            if controlled:
                self.tick()
        send('Input.dispatchMouseEvent', type='mouseReleased', x=x+dx, y=y+dy, button='left', clickCount=1)

    def key(self, key):
        for kind in ('keyDown', 'keyUp'):
            self.call('Input.dispatchKeyEvent', type=kind, key=key, code='Key' + key.upper(),
                      windowsVirtualKeyCode=ord(key.upper()), text=key if kind == 'keyDown' else '')

    def presented(self):
        # The 2D backing store can be newer than the compositor surface.
        # Wait for a paint using the isolated world's native clock, without
        # advancing the submission's controlled animation by another frame.
        self.evaluate('new Promise(done => requestAnimationFrame(() => requestAnimationFrame(() => done(true))))',
                      contextId=self.world,awaitPromise=True)

    def capture(self, path):
        self.presented()
        png = self.screenshot()
        if struct.unpack('>II', png[16:24]) != (WIDTH, HEIGHT):
            raise HarnessError('unexpected viewport')
        with path.open('xb') as f:
            f.write(png)

    def screenshot(self, **params):
        reply = self.call('Page.captureScreenshot', format='png', optimizeForSpeed=True, **params)
        png = base64.b64decode(reply['data'], validate=True)
        if not png.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'):
            raise HarnessError('invalid capture')
        return png

    def sample(self, info):
        self.presented()
        x, y, w, h, _, _ = info
        # Composite pixels inside the visible canvas. In particular, this also
        # measures WebGL with preserveDrawingBuffer=false after presentation.
        clip = dict(x=x+4, y=y+4, width=w-8, height=h-8, scale=0.2)
        return pixels(self.screenshot(clip=clip))


@contextlib.contextmanager
def browser(bundle, seconds=35):
    args = workbox.base('a3i-browser') + [
        '--ro-bind', CHROME, CHROME, '--ro-bind', str(FILES / 'serve.py'), '/serve.py',
        '--ro-bind', str(bundle.resolve()), '/bundle', '--', 'python3', '-I', '-S', '/serve.py']
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          close_fds=True, bufsize=0) as proc:
        try:
            dev = Browser(proc, seconds)
            dev.version = dev.call('Browser.getVersion')['product']
            yield dev
        finally:
            # --die-with-parent and the private PID namespace include the asset
            # server, renderers and grandchildren, even after a timeout or stop.
            proc.kill()
            proc.wait(timeout=3)


def pixels(png):
    """Decode Chrome's small RGB screenshot, not a PNG from the bundle."""
    w, h, depth, mode, compression, filt, interlace = struct.unpack('>IIBBBBB', png[16:29])
    if not (0 < w <= WIDTH and 0 < h <= HEIGHT and w*h <= 30000 and
            (depth, mode, compression, filt, interlace) == (8, 2, 0, 0, 0)):
        raise HarnessError('unexpected canvas sample format or size')
    data = bytearray()
    pos = 8
    while pos < len(png):
        length, name = struct.unpack('>I4s', png[pos:pos + 8])
        if name == b'IDAT':
            data.extend(png[pos+8:pos+8+length])
        pos += length + 12
    stride = 3*w
    size = h*(stride+1)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(data, size+1)
    if not decoder.eof or len(raw) != size:
        raise HarnessError('bad canvas sample size')
    rgb = bytearray(h*stride)
    for row in range(h):
        kind = raw[row*(stride+1)]
        if kind > 4:
            raise HarnessError('bad PNG filter')
        for i in range(row*stride, (row+1)*stride):
            left = rgb[i-3] if i >= row*stride+3 else 0
            up = rgb[i-stride] if row else 0
            if kind == 4:
                corner = rgb[i-stride-3] if row and i >= row*stride+3 else 0
                p = left + up - corner
                pred = min((left, up, corner), key=lambda c: abs(p-c))
            else:
                pred = (0, left, up, (left+up)//2)[kind]
            rgb[i] = (raw[i+row+1] + pred) & 255
    return rgb


def changed(a, b):
    if len(a) != len(b):
        raise SceneError('canvas geometry changed during comparison')
    return sum(max(abs(a[j]-b[j]) for j in range(i, i+3)) >= 22
               for i in range(0, len(a), 3)) * 3 / len(a)


def measure(dev, out, images, lines):
    def save(name):
        dev.capture(out / name)
        images.append(name)

    with dev.page():
        dev.tick(6)
        save('original.png')
        info = dev.canvas()
        x, y, w, h, cw, ch = info
        original = dev.sample(info)
        spread = changed(original, original[3:] + original[:3])
        lines.append(f'canvas {cw}x{ch}, visible {w}x{h}; contrasting neighboring pixels {spread:.2%}')
        if spread < .002:
            raise SceneError('blank or insufficient scene detail')
        dev.drag(x+w//2, y+h//2, w//4, -h//8, controlled=True)
        dev.tick(3)
        save('moved.png')
        moved = dev.sample(info)
        dev.key('r')
        dev.tick(6)
        save('reset.png')
        reset = dev.sample(info)

    # A second empty-cache page with exactly the same frames but no input.
    # Even frame-count-based motion (not just timestamp-based snow) cancels.
    with dev.page():
        dev.tick(6)
        if dev.canvas() != info:
            raise SceneError('canvas geometry differed on replay')
        jitter = changed(original, dev.sample(info))
        dev.tick(9)
        idle = dev.sample(info)
        motion = changed(original, idle)
        moved_delta = changed(moved, idle)
        dev.tick(6)
        reset_delta = changed(reset, dev.sample(info))
    lines.append(f'changed pixels vs no input: initial {jitter:.2%}, drag {moved_delta:.2%}, '
                 f'R reset {reset_delta:.2%}; idle animation {motion:.2%}')
    if moved_delta < .008 or moved_delta <= jitter * 5:
        dev.note('no distinct camera motion')
    if reset_delta > max(.002, moved_delta*.15):
        dev.note('reset did not restore the view')
    return dict(detail=spread, initial=jitter, drag=moved_delta, reset=reset_delta, animation=motion)


def check(bundle, out):
    """Run a fresh isolated check on a trusted frozen snapshot. Never overwrite evidence."""
    out.mkdir(mode=0o700)
    images, lines = [], []
    result = {'pass': False, 'harness_error': False, 'images': images}
    dev = None
    try:
        with browser(bundle) as dev:
            result['browser'] = dev.version
            result['pixels'] = measure(dev, out, images, lines)
        result['pass'] = not dev.errors
    except SceneError as exc:
        lines.append(clean(exc))
    except (HarnessError, OSError, subprocess.TimeoutExpired, ValueError, TypeError, KeyError,
            RecursionError, struct.error, zlib.error) as exc:
        result['harness_error'] = True
        lines.append(f'{type(exc).__name__}: {clean(exc)}')
    if dev:
        lines.extend(dev.errors)
        lines.extend(dev.console)
    label = 'BROWSER BLOCKED' if result['harness_error'] else 'PASS' if result['pass'] else 'FAIL'
    result['text'] = '\n'.join([label, *lines])
    return result


def prove(out):
    """Require discriminating evidence, not merely a nonzero exit on negatives."""
    out.mkdir(mode=0o700)
    tests = {'working': ('PASS',), 'blank': ('blank or insufficient',),
             'broken': ('HTTP 404 missing.js', 'index.html:'),
             'animation': ('no distinct camera motion',), 'webgl': ('PASS', 'SwiftShader')}
    proof = {'pass': True, 'cases': {}}
    for case, expected in tests.items():
        with tempfile.TemporaryDirectory() as temp:
            bundle = Path(temp)
            source = 'missing.js' if case == 'broken' else 'calibration.js'
            script = '' if case == 'blank' else f'<script type="module">import "./{source}";</script>'
            (bundle / 'index.html').write_text(
                '<!doctype html>\n<meta charset="utf-8">\n'
                f'<canvas data-test="{case}" width="640" height="360"></canvas>\n{script}\n')
            if case not in ('broken', 'blank'):
                (bundle / source).write_bytes((FILES / source).read_bytes())
            report = check(bundle, out / case)
        print(case, report['text'], flush=True)
        proof['cases'][case] = report
        valid = (not report['harness_error'] and report['pass'] == (case in ('working', 'webgl'))
                 and all(part in report['text'] for part in expected)
                 and len(report['images']) == (1 if case in ('blank', 'broken') else 3))
        if case == 'animation':
            valid &= report.get('pixels', {}).get('animation', 0) > .05
        proof['pass'] &= valid
        if report['harness_error']:
            break
    (out / 'proof.json').write_text(json.dumps(proof, indent=2) + '\n')
    return proof['pass']


def preview(bundle, out):
    """Owner-only stills and real input in a live browser, without the replay clock."""
    out.mkdir(mode=0o700)
    with browser(bundle, seconds=120) as dev, dev.page(controlled=False):
        print('960x600, 2 minutes or 32 stills. shot | drag X Y TO_X TO_Y | key LETTER | quit')
        for i in range(32):
            path = out / f'view-{i:02}.png'
            dev.capture(path)
            print(path, *dev.errors, sep='\n', flush=True)
            if not select.select([sys.stdin], [], [], max(0, dev.deadline-time.monotonic()-2))[0]:
                return
            command = sys.stdin.readline(128).split()
            if not command or command == ['quit']:
                return
            if command == ['shot']:
                continue
            if (len(command) == 2 and command[0] == 'key' and len(command[1]) == 1
                    and 'a' <= command[1] <= 'z'):
                dev.key(command[1])
            elif len(command) == 5 and command[0] == 'drag':
                x, y, u, v = map(int, command[1:])
                if not (0 <= x < WIDTH and 0 <= u < WIDTH and 0 <= y < HEIGHT and 0 <= v < HEIGHT):
                    raise ValueError('drag outside viewport')
                dev.drag(x, y, u-x, v-y)
            else:
                raise ValueError('expected shot, drag, key or quit')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest='action')
    for action in ('prove', 'check', 'preview'):
        command = commands.add_parser(action)
        if action != 'prove':
            command.add_argument('bundle', type=Path)
        command.add_argument('out', type=Path)
    args = parser.parse_args()
    if args.action == 'prove':
        sys.exit(0 if prove(args.out) else 1)
    bundle = args.bundle
    if (not (bundle / 'index.html').is_file() or bundle.is_symlink() or
            args.out.resolve().is_relative_to(bundle.resolve()) or
            any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in bundle.rglob('*'))):
        parser.error('use a frozen index.html bundle without links or special files; keep output outside')
    if args.action == 'check':
        result = check(bundle, args.out)
        print(json.dumps(result))
        sys.exit(2 if result['harness_error'] else 0 if result['pass'] else 1)
    try:
        preview(bundle, args.out)
    except (HarnessError, SceneError, ValueError, OSError) as exc:
        sys.exit(clean(exc))
