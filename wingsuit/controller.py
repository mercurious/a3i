"""Private child of the Qt strip. Only this GLib loop may commit an action."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import json
import os
from pathlib import Path
import signal
import sys
import threading
from time import monotonic

from gi.repository import GLib, GLibUnix

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / 'llamatalk'
# The transient widget launch has no installer shell environment. The private
# assets live outside both the swappable app and the router's model tree.
ASSETS = ROOT.parent / 'wingsuit-assets'
if ASSETS.is_dir():
    os.environ.setdefault('LLAMATALK_MODELS', str(ASSETS))
sys.path.insert(0, str(RUNTIME))
from llamatalk import local_speech, SpeechError
from audio import Audio
from desktop import Desktop
from model import Model, ModelError, unique
from pointer import Pointer
import policy
from turn import Destination, Turn, instruction, unobscured

UNVERIFIED = 'I couldn’t verify the change'
CHANGED = 'The screen changed — ask again'
FAULT = GLib.IO_HUP | GLib.IO_ERR | GLib.IO_NVAL


def later(ms, fn):
    def once():
        fn()
        return False
    GLib.timeout_add(ms, once)


def optional_window():
    try:
        return policy.snapshot()
    except Exception:
        # Guidance does not require accessibility. Never carry context without it.
        return None


def ask_guidance(frame, fresh, result):
    """A snapshot answer is not authority to point at a changed control."""
    if result['op'] == 'point':
        box, label = result['box'], result['label']
        if frame.crop(box) == fresh.crop(box):
            return f'Look for {label}', box
        return f'I saw {label}, but that area changed. Hold to ask again.', None
    if result['op'] == 'answer':
        return 'From the snapshot: ' + result['say'], None
    return result['say'], None


class Controller:
    def __init__(self, preview):
        self.loop = GLib.MainLoop()
        self.pool = ThreadPoolExecutor(2)
        self.access = ThreadPoolExecutor(1)
        self.turn = Turn()
        self.stop = threading.Event()
        self.end = threading.Event()
        self.session_end = threading.Event()
        self.model = Model(preview)
        self.desktop = self.audio = self.pointer = None
        self.geometry = self.strip = self.screens = None
        self.held = self.paint = self.previous = None
        self.control = False
        self.serial = 0
        self.outgoing = bytearray()
        self.incoming = bytearray()
        self.view = dict(phase='consent', mode='', heard='', message='Checking a3i…', step='',
                         box=None, proposal='', shortcuts={}, geometry=None, enabled=False,
                         control=False, cache='unavailable', serial=0)

    def show(self, **fields):
        if self.end.is_set():
            return
        self.view.update(fields)
        if not self.outgoing:
            GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT, 1, GLib.IO_OUT | FAULT, self.write)
        self.outgoing.extend(json.dumps(self.view).encode() + b'\n')
        if len(self.outgoing) > 131072:
            self.close()

    def write(self, fd, flags):
        try:
            del self.outgoing[:os.write(fd, self.outgoing)]
        except BlockingIOError:
            return True
        except OSError:
            self.close()
            return False
        return bool(self.outgoing)

    def read(self, fd, flags):
        try:
            data = os.read(fd, 8192)
            if not data or flags & FAULT:
                self.close()
                return False
            self.incoming.extend(data)
            while b'\n' in self.incoming and not self.end.is_set():
                line, _, self.incoming = self.incoming.partition(b'\n')
                self.command(json.loads(line, object_pairs_hook=unique))
            if len(self.incoming) > 16384:
                raise ValueError
        except Exception:
            self.close()
            return False
        return not self.end.is_set()

    def run(self):
        for fd in (0, 1):
            os.set_blocking(fd, False)
        GLibUnix.fd_add_full(GLib.PRIORITY_HIGH, 0, GLib.IO_IN | FAULT, self.read)
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLibUnix.signal_add(GLib.PRIORITY_HIGH, sig, self.close)
        self.show()
        self.work(lambda: self.model.pin(self.stop), lambda _: self.show(
            enabled=True, message='', cache=self.model.cache), startup=True)
        try:
            self.loop.run()
        finally:
            self.close()
            self.pool.shutdown(cancel_futures=True)
            self.access.shutdown(cancel_futures=True)

    def work(self, fn, then, *, access=False, startup=False):
        gen = self.turn.generation

        def deliver(future):
            if self.end.is_set() or not (startup or self.turn.live(gen)):
                return False
            try:
                then(future.result())
            except (ModelError, policy.AccessError) as exc:
                self.fail(str(exc))
            except Exception:
                self.fail('Unable to verify the active window' if access else 'Wingsuit couldn’t complete this step')
            return False

        pool = self.access if access else self.pool
        pool.submit(fn).add_done_callback(lambda future: GLib.idle_add(deliver, future))

    def invalidate(self, mode=None):
        gen = self.turn.invalidate(mode)
        self.stop.set()
        self.model.cancel()
        self.stop = threading.Event()
        self.held = self.paint = None
        self.transcript = self.context = self.window = None
        self.steps = []
        if self.desktop:
            self.desktop.cancel_capture()
        if self.audio:
            self.audio.cancel()
        self.view.update(box=None, proposal='', serial=0, step='', mode=mode or '')
        return gen

    def close(self):
        if not self.end.is_set():
            self.end.set()
            self.invalidate()
            self.session_end.set()
            if self.pointer:
                self.pointer.close()
            if self.desktop:
                self.desktop.close()
            if self.audio:
                self.audio.close()
            self.loop.quit()
        return False

    def fail(self, message='Stopped'):
        if self.view['phase'] == 'consent':
            self.show(message=message, cache=self.model.cache, enabled=False)
        elif self.view['phase'] == 'opening':
            self.loss(message)
        else:
            self.invalidate()
            self.show(phase='stopped', message=message, heard='')

    def loss(self, message):
        if self.end.is_set():
            return
        self.invalidate()
        self.control = False
        if self.pointer:
            self.pointer.close()
            self.pointer = None
        desktop, self.desktop = self.desktop, None
        if desktop:
            desktop.close()
        if self.audio:
            self.audio.close()
            self.audio = None
        self.session_end.set()
        self.geometry = self.previous = None
        self.model = Model(self.model.port == 18735)
        self.show(phase='consent', message=message, geometry=None, control=False,
                  shortcuts={}, heard='', enabled=False)
        model, stop = self.model, self.stop
        self.work(lambda: model.pin(stop), lambda _: self.show(enabled=True, cache=model.cache), startup=True)

    def command(self, obj):
        op = obj['op']
        if op == 'close':
            self.close()
        elif op == 'layout':
            screens = tuple(map(tuple, obj['screens']))
            strip = tuple(obj['strip'])
            for rect in (*screens, strip):
                if len(rect) != 4 or any(type(v) is not int for v in rect) or min(rect[2:]) <= 0:
                    raise ValueError
            if not screens or self.desktop and screens != self.screens:
                self.close()
                return
            if self.strip != strip and (self.turn.mode or self.view['box']):
                self.previous = None
                self.fail(CHANGED)
            self.strip, self.screens = strip, screens
        elif op == 'painted':
            if self.paint and obj['serial'] == self.serial:
                callback, self.paint = self.paint, None
                self.view['serial'] = 0
                callback()
        elif op in ('guide', 'control'):
            if self.view['phase'] == 'consent' and self.view['enabled'] and self.screens:
                self.start(op == 'control')
        elif op in ('cancel', 'stop'):
            if self.view['phase'] not in ('consent', 'opening'):
                self.fail()
        elif op == 'down' and obj['mode'] in ('ask', 'act'):
            self.down(obj['mode'], 'strip')
        elif op == 'up':
            self.up('strip')
        elif op == 'confirm':
            if self.view['phase'] == 'proposal':
                try:
                    dest, frame = self.turn.consume(obj['proposal'])
                except ValueError:
                    self.fail('Confirmation expired')
                    return
                self.show(phase='working', proposal='', box=None, message='Checking the target…')
                self.prepare(dest, frame)
        else:
            raise ValueError

    def start(self, control):
        if control and len(self.screens) != 1:
            self.show(message='Control needs one display. Choose Share display for guidance.')
            return
        self.control = control
        self.session_end = threading.Event()
        self.show(phase='opening', enabled=False, message='Checking model availability…')
        model, stop = self.model, self.stop
        self.work(lambda: model.admit(stop), lambda _: self.open_portal(), startup=True)

    def open_portal(self):
        self.show(message='Checking global shortcuts…')
        self.desktop = Desktop(self.ready, self.shortcut, self.bindings, self.loss)
        self.desktop.start(self.control, self.screens)

    def ready(self, geometry, mapping_id, eis_fd):
        self.geometry = tuple(geometry)
        if eis_fd is not None:
            try:
                self.pointer = Pointer(eis_fd, mapping_id, self.geometry,
                                       lambda: self.loss('Pointer disconnected'))
            except (ValueError, OSError):
                self.pointer = None
        self.show(geometry=self.geometry, message='Starting local speech…')
        end = self.session_end

        def started(speech):
            if not end.is_set():
                self.audio = Audio(speech)
                self.bindings(self.view['shortcuts'])
                self.show(phase='ready', message=self.hint())
            return False

        def serve():
            try:
                with local_speech(RUNTIME, cancel_event=end) as speech:
                    GLib.idle_add(started, speech)
                    end.wait()
            except (SpeechError, OSError):
                if not end.is_set():
                    GLib.idle_add(self.loss, 'Check speech models and ports 8091 and 8093')
        threading.Thread(target=serve).start()

    def hint(self):
        if self.control and not self.view['control']:
            return 'Guidance only — bind a global Stop shortcut for control'
        return 'Hold to ask about this display'

    def bindings(self, shortcuts):
        allowed = bool(self.control and shortcuts.get('stop'))
        if self.view['control'] and not allowed:
            self.fail('Global Stop unavailable')
        self.show(shortcuts=shortcuts, control=allowed)
        if self.view['phase'] == 'opening' and not self.geometry:
            self.show(message='Choose the display to share')
        if self.view['phase'] == 'ready' and not self.turn.mode:
            self.show(message=self.hint())

    def shortcut(self, key, pressed):
        if key == 'stop':
            if pressed and self.audio:
                self.fail()
        elif key in ('ask', 'act'):
            if pressed:
                self.down(key, key)
            else:
                self.up(key)

    def down(self, mode, source):
        if not self.audio or self.held or (mode == 'act' and not self.view['control']):
            return
        gen = self.invalidate(mode)
        self.held = source
        self.window = self.transcript = None
        self.window_ready = False
        self.steps = []
        self.show(phase='listening', heard='', message='Opening microphone')
        self.audio.down(lambda: self.turn.live(gen) and self.held and self.show(message='Listening'),
                        lambda msg: self.turn.live(gen) and self.fail(msg),
                        lambda text: self.turn.live(gen) and self.heard(text))
        later(30000, lambda: self.turn.live(gen) and self.held and self.fail('Hold timed out'))
        if mode == 'act':
            later(120000, lambda: gen == self.turn.generation and self.fail('Task timed out'))

    def up(self, source):
        if self.held != source:
            return
        self.held = None
        # Never let a queued correction take its first identity snapshot seconds
        # after release. A busy accessibility worker is not a focus guarantee.
        released = monotonic()
        def at_release():
            if monotonic() - released > 0.1:
                raise policy.AccessError('Focus check was delayed. Hold to act again.')
            return policy.snapshot() if mode == 'act' else optional_window()
        mode = self.turn.mode
        self.work(at_release, self.focused, access=True)
        self.audio.up()
        self.show(phase='working', message='Transcribing…')

    def focused(self, window):
        self.window = window
        self.window_ready = True
        self.begin()

    def heard(self, text):
        if not text.strip():
            self.fail('I didn’t catch that')
            return
        self.transcript = text.strip()
        self.show(heard=self.transcript, message='Checking the display…')
        self.begin()

    def begin(self):
        if not self.window_ready or not self.transcript:
            return
        if self.turn.mode == 'act' and (not self.window or policy.manual(self.transcript)):
            self.fail('Complete this request manually')
            return
        self.context = self.previous[1] if self.window and self.previous and self.previous[0] == self.window else None
        self.previous = None
        self.capture(self.decide)

    def capture(self, then):
        gen = self.turn.generation
        self.serial += 1
        serial = self.serial
        def painted():
            if self.turn.live(gen):
                self.desktop.capture(self.strip, lambda frame: self.turn.live(gen) and then(frame))
        self.paint = painted
        self.show(box=None, serial=serial)
        later(2500, lambda: self.paint and serial == self.serial and self.fail('Display not ready'))

    def decide(self, frame):
        model, stop, mode = self.model, self.stop, self.turn.mode
        args = (stop, frame.png, self.geometry, mode, self.transcript, tuple(self.steps), self.context)
        self.show(message='Looking at the display…')
        self.work(lambda: model.decide(*args), lambda result: self.decision(frame, result))

    def decision(self, frame, result):
        op, box, label, say = (result[k] for k in ('op', 'box', 'label', 'say'))
        if box and not unobscured(box, self.strip):
            self.fail('Move the strip and ask again')
            return
        if instruction(say) or instruction(label):
            self.fail('Choose this control manually')
            return
        if op == 'done':
            # Only report a transition already observed on a fresh post-action
            # frame and verified by accessibility. No new target to validate.
            self.finish(self.steps[-1] if self.steps else UNVERIFIED, speak=bool(self.steps))
            return
        if op != 'activate':
            def guide(fresh):
                if self.turn.mode == 'ask' and op in ('point', 'answer', 'clarify'):
                    text, marker = ask_guidance(frame, fresh, result)
                    if marker and self.window:
                        self.previous = (self.window, dict(label=label, question=self.transcript))
                    self.finish(text, marker, speak=bool(marker))
                elif not frame.same(fresh):
                    self.fail(CHANGED)
                elif op == 'point':
                    self.finish(f'Look for {label}', box, speak=True)
                else:
                    # A free-form answer can repeat commands seen on the display.
                    # Keep it on screen; only speak our own location/outcome phrases.
                    self.finish(say)
            self.capture(guide)
            return
        if self.turn.mode != 'act' or len(self.steps) >= 6 or policy.manual(label + ' ' + say):
            self.fail('Complete this step manually')
            return
        window, request = self.window, self.transcript
        self.show(step=f'Step {len(self.steps)+1} of 6 · {label}', message='Checking the control…')
        self.work(lambda: policy.resolve(window, label, request),
                  lambda target: self.target(frame, target, box, say), access=True)

    def target(self, frame, target, box, effect):
        dest = Destination(self.window, target, self.geometry, self.strip, self.model.id,
                           self.model.session, box, effect, self.transcript, len(self.steps) + 1)
        if target.kind in ('tab', 'expand'):
            self.prepare(dest, frame)
            return
        if target.kind == 'visual' and not (self.pointer and self.pointer.ready):
            self.fail('No matching pointer — choose this control manually')
            return
        if not policy.clear_effect(target, effect):
            self.fail('Unclear effect — choose this control manually')
            return
        def propose(fresh):
            if not frame.same(fresh):
                self.fail(CHANGED)
                return
            try:
                token = self.turn.propose(self.turn.generation, dest, frame)
            except ValueError:
                self.fail('Choose this control manually')
                return
            self.show(phase='proposal', proposal=token, box=box,
                      message=f'{self.window.app} — {effect}')
            later(30000, lambda: self.view['proposal'] == token and self.fail('Confirmation expired'))
        self.capture(propose)

    def prepare(self, dest, frame):
        model, stop = self.model, self.stop
        def checked(_):
            self.work(lambda: policy.resolve(dest.window, dest.target.name, dest.request), resolved, access=True)
        def resolved(target):
            if target != dest.target:
                self.fail('The control changed before the action — ask again')
                return
            self.capture(lambda fresh: self.dispatch(dest, frame, fresh))
        self.work(lambda: model.admit(stop), checked)

    def dispatch(self, dest, frame, fresh):
        gen = self.turn.generation
        try:
            current = replace(dest, geometry=self.geometry, strip=self.strip, model=self.model.id,
                              session=self.model.session, window=self.window)
            if current != dest or not self.view['control'] or not self.desktop:
                self.fail('The sharing session changed — ask again')
                return
            try:
                self.turn.authorize(gen, dest, frame, fresh)
            except ValueError as exc:
                self.fail(str(exc))
                return
            if dest.target.kind == 'visual':
                if not self.pointer or not policy.current(dest.window) or not self.turn.live(gen):
                    self.fail('The pointer or active window changed — ask again')
                    return
                self.pointer.click(dest.box)
            else:
                policy.dispatch(dest.window, dest.target)
        except policy.AccessError as exc:
            if self.turn.live(gen):
                self.fail(str(exc))
            return
        except Exception:
            if self.turn.live(gen):
                self.fail('I couldn’t complete the action')
            return
        self.show(message='Verifying the change…')
        later(350, lambda: self.turn.live(gen) and self.capture(lambda after: self.verify(dest, fresh, after)))

    def verify(self, dest, before, after):
        if before.same(after):
            self.finish(UNVERIFIED)
            return
        def checked(window):
            if window is None:
                self.finish(UNVERIFIED)
                return
            self.window = window
            verb = {'tab': 'Selected', 'expand': 'Expanded'}.get(dest.target.kind, 'Changed')
            self.steps.append(f'{verb} {dest.target.name}')
            if policy.ends_task(dest.target, dest.request) or len(self.steps) == 6:
                self.finish(self.steps[-1], speak=True)
            else:
                self.decide(after)
        self.work(lambda: policy.verified(dest.window, dest.target, dest.request), checked, access=True)

    def finish(self, text, box=None, speak=False):
        self.invalidate()
        self.show(phase='ready', message=text, box=box)
        if speak and len(text) <= 240 and not instruction(text):
            self.audio.speak(text, lambda: None)


if __name__ == '__main__':
    if sys.argv[1:] not in ([], ['--preview']):
        sys.exit(2)
    Controller('--preview' in sys.argv).run()
