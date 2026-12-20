"""One opt-in Wayland session. Only the GLib main loop delivers callbacks."""

import io
import math
import os
import secrets
import struct
import threading
import time

import gi
from PIL import Image

gi.require_version('Gst', '1.0')
gi.require_version('GstApp', '1.0')
gi.require_version('GstVideo', '1.0')
from gi.repository import Gio, GLib, Gst, GstApp, GstVideo


class Frame:
    """Keep native RGB for revalidation, not the lossy model-size projection."""

    def __init__(self, image, geometry, strip):
        self.geometry = tuple(geometry)
        self.strip = tuple(strip)
        self.image = image
        image.info.clear()
        w, h = self.geometry[2:]
        # Allow rounding to integer logical coordinates, not rotation or stretching.
        if min(w, h) <= 0 or abs(image.width * h - image.height * w) > max(
                image.width + image.height, w + h):
            raise ValueError('Display aspect ratio changed')
        x, y, sw, sh = self.strip
        if not (0 <= x <= x + sw <= w and 0 <= y <= y + sh <= h):
            raise ValueError('Strip outside display')
        if sw and sh:
            image.paste((0, 0, 0), self._pixels(x, y, x + sw, y + sh))
        preview = image
        if max(image.size) > 1280:
            factor = 1280 / max(image.size)
            preview = image.resize(tuple(max(1, round(n * factor)) for n in image.size),
                                   Image.Resampling.BILINEAR)
        out = io.BytesIO()
        preview.save(out, 'PNG', compress_level=1)
        self.png = out.getvalue()

    def _pixels(self, left, top, right, bottom):
        w, h = self.geometry[2:]
        pw, ph = self.image.size
        return (math.floor(left * pw / w), math.floor(top * ph / h),
                math.ceil(right * pw / w), math.ceil(bottom * ph / h))

    def crop(self, box, margin=32):
        left, top, right, bottom = box
        w, h = self.geometry[2:]
        if not (0 <= left < right <= w and 0 <= top < bottom <= h):
            raise ValueError('Invalid target')
        bounds = self._pixels(max(0, left - margin), max(0, top - margin),
                              min(w, right + margin), min(h, bottom + margin))
        header = struct.pack('!14i', *self.geometry, *self.strip, *self.image.size, *bounds)
        return header + self.image.crop(bounds).tobytes()

    def same(self, other):
        return (self.geometry == other.geometry and self.strip == other.strip
                and self.image == other.image)


def frame_from_png(data, geometry, strip):
    with Image.open(io.BytesIO(data), formats=['PNG']) as source:
        return Frame(source.convert('RGB'), geometry, strip)


def _frame(sample, geometry, strip):
    info = GstVideo.VideoInfo.new_from_caps(sample.get_caps())
    buffer = sample.get_buffer()
    if (not info or info.par_n != info.par_d or info.views != 1
            or info.interlace_mode != GstVideo.VideoInterlaceMode.PROGRESSIVE
            or buffer.get_meta(GstVideo.video_crop_meta_api_get_type())
            or buffer.get_meta(GstVideo.video_affine_transformation_meta_api_get_type())
            or buffer.get_flags() & (Gst.BufferFlags.CORRUPTED | Gst.BufferFlags.GAP)):
        raise ValueError('Unsupported display format')
    layout = GstVideo.buffer_get_video_meta(buffer) or info
    width, height = info.width, info.height
    offset, stride = layout.offset[0], layout.stride[0]
    size = stride * (height - 1) + width * 3
    if ((layout.width, layout.height) != (width, height) or stride < width * 3
            or offset + size > buffer.get_size()):
        raise ValueError('Invalid display buffer')
    pixels = buffer.extract_dup(offset, size)
    image = Image.frombytes('RGB', (width, height), pixels, 'raw', 'RGB', stride)
    return Frame(image, geometry, strip)


class _Stream:
    """Keep state changes, waiting for samples and PNG compression off the UI loop."""

    def __init__(self, fd, node, serial, geometry, ready, loss):
        self.geometry = geometry
        self.loss = loss
        self.condition = threading.Condition()
        self.pending = None
        self.closed = False
        threading.Thread(target=self._run, args=(fd, node, serial, ready), daemon=True).start()

    def capture(self, strip, callback):
        # Even the newest appsink buffer may predate the removal of the outline.
        cutoff = self.pipeline.get_current_running_time()
        with self.condition:
            self.pending = (cutoff, tuple(strip), callback)
            self.condition.notify()

    def cancel_capture(self):
        with self.condition:
            self.pending = None
            self.condition.notify()

    def close(self):
        with self.condition:
            self.closed = True
            self.pending = None
            self.condition.notify()

    def _message(self, bus, message):
        if self.closed:
            return
        if message.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS, Gst.MessageType.CLOCK_LOST):
            self.loss('Display stream ended')
        elif message.type == Gst.MessageType.TAG:
            found, orientation = message.parse_tag().get_string(Gst.TAG_IMAGE_ORIENTATION)
            if found and orientation != 'rotate-0':
                self.loss('Unsupported display orientation')

    def _run(self, fd, node, serial, ready):
        pipeline = bus = None
        try:
            Gst.init(None)
            pipeline = Gst.parse_launch(
                'pipewiresrc name=source ! videoconvert ! '
                'video/x-raw,format=RGB ! appsink name=latest max-buffers=1 drop=true '
                'sync=false enable-last-sample=false wait-on-eos=false')
            source = pipeline.get_by_name('source')
            source.set_property('fd', fd)
            if serial is not None:
                source.set_property('target-object', str(serial))
            else:
                source.set_property('path', str(node))
            sink = pipeline.get_by_name('latest')
            if not isinstance(sink, GstApp.AppSink):
                raise ValueError('Missing appsink')
            bus = pipeline.get_bus()
            bus.add_signal_watch()
            bus.connect('message', self._message)
            if self.closed:
                return
            pipeline.set_state(Gst.State.PLAYING)
            _, state, _ = pipeline.get_state(5 * Gst.SECOND)
            if state != Gst.State.PLAYING:
                raise ValueError('Stream did not start')
            self.pipeline = pipeline
            GLib.idle_add(ready)
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.closed or self.pending is not None)
                    if self.closed:
                        return
                    request = self.pending
                self._pull(sink, request)
                with self.condition:
                    self.condition.wait_for(lambda: self.pending is not request)
                del request
        except (GLib.Error, ValueError, TypeError, OSError, RuntimeError, OverflowError):
            GLib.idle_add(self.loss, 'Could not read the shared display')
        finally:
            if bus is not None:
                bus.remove_signal_watch()
            if pipeline is not None:
                pipeline.set_state(Gst.State.NULL)
            os.close(fd)

    def _pull(self, sink, request):
        cutoff, strip, _ = request
        deadline = time.monotonic() + 3
        while self.pending is request and time.monotonic() < deadline:
            sample = sink.try_pull_sample(100 * Gst.MSECOND)
            if not sample:
                continue
            pts = sample.get_buffer().pts
            if pts == Gst.CLOCK_TIME_NONE:
                continue
            stamp = sample.get_segment().to_running_time(Gst.Format.TIME, pts)
            if cutoff < stamp <= self.pipeline.get_current_running_time() < Gst.CLOCK_TIME_NONE:
                frame = _frame(sample, self.geometry, strip)
                GLib.idle_add(self._deliver, request, frame)
                return
        GLib.idle_add(self._deliver, request, None)

    def _deliver(self, request, frame):
        with self.condition:
            if self.pending is not request:
                return
            self.pending = None
            self.condition.notify()
        if frame is None:
            self.loss('No fresh display frame')
        else:
            request[2](frame)


PORTAL = 'org.freedesktop.portal.Desktop'
ROOT = '/org/freedesktop/portal/desktop'
CAST = 'org.freedesktop.portal.ScreenCast'
REMOTE = 'org.freedesktop.portal.RemoteDesktop'
KEYS = 'org.freedesktop.portal.GlobalShortcuts'
REGISTRY = 'org.freedesktop.host.portal.Registry'
APP_ID = 'io.github.mercurious.a3i.Wingsuit'
SESSION = 'org.freedesktop.portal.Session'
REQUEST = 'org.freedesktop.portal.Request'
SAVER = 'org.freedesktop.ScreenSaver'
LOGIN = 'org.freedesktop.login1'
TRIGGERS = {'ask': ('Hold to ask', 'LOGO+ALT+space'),
            'act': ('Hold to act', 'LOGO+ALT+a'),
            'stop': ('Stop Wingsuit', 'LOGO+ALT+Escape')}
V = GLib.Variant


class Desktop:
    def __init__(self, on_ready, on_shortcut, on_bindings, on_loss):
        self.on_ready = on_ready
        self.on_shortcut = on_shortcut
        self.on_bindings = on_bindings
        self.on_loss = on_loss
        self.session = None

    def start(self, control, screens):
        self.close()
        if not screens or (control and len(screens) != 1):
            self.on_loss('Control needs one connected display. Try Share display.')
            return
        self.session = _Session(self, control, [tuple(s) for s in screens])

    def capture(self, strip, callback):
        self.session.stream.capture(strip, callback)

    def cancel_capture(self):
        if self.session and self.session.stream:
            self.session.stream.cancel_capture()

    def close(self):
        if self.session:
            self.session.close()
            self.session = None


class _Session:
    # Registry.Register is allowed only before the first portal call on a
    # connection. A new sharing session can reuse Gio's existing connection.
    registered = None

    def __init__(self, client, control, screens):
        self.client = client
        self.control = control
        self.screens = screens
        self.interface = REMOTE if control else CAST
        self.cancel = Gio.Cancellable()
        self.watches = []
        self.signals = []
        self.connections = []
        self.owners = {}
        self.request = self.keys = self.display = self.stream = None
        self.bindings = {}
        self.pressed = set()
        for kind in (Gio.BusType.SESSION, Gio.BusType.SYSTEM):
            Gio.bus_get(kind, self.cancel, self._connected, kind)

    def _loss(self, message):
        if not self.cancel.is_cancelled():
            self.close()
            self.client.on_loss(message)

    def close(self):
        if self.cancel.is_cancelled():
            return
        self.cancel.cancel()
        if self.stream:
            self.stream.close()
        for watch in self.watches:
            Gio.bus_unwatch_name(watch)
        for bus, sub in self.signals:
            bus.signal_unsubscribe(sub)
        for bus, handler in self.connections:
            bus.disconnect(handler)
        if self.request:
            self._dismiss(self.request, REQUEST)
        for session in (self.keys, self.display):
            if session:
                self._dismiss(session, SESSION)

    def _dismiss(self, path, interface):
        if not self.bus.is_closed():
            self.bus.call(self.owners[PORTAL], path, interface, 'Close', None, None,
                          Gio.DBusCallFlags.NONE, 2000, None, None)

    def _connected(self, source, result, kind):
        if self.cancel.is_cancelled():
            return
        try:
            bus = Gio.bus_get_finish(result)
        except GLib.Error:
            self._loss('Desktop bus unavailable')
            return
        bus.set_exit_on_close(False)
        handler = bus.connect('closed', lambda *_: self._loss('Desktop bus disconnected'))
        self.connections.append((bus, handler))
        if kind == Gio.BusType.SESSION:
            self.bus = bus
            self.sender = bus.get_unique_name()[1:].replace('.', '_')
            names = (PORTAL, SAVER)
        else:
            names = (LOGIN,)
        for name in names:
            watch = Gio.bus_watch_name_on_connection(
                bus, name, Gio.BusNameWatcherFlags.AUTO_START, self._appeared,
                lambda *_: self._loss('Desktop service unavailable'))
            self.watches.append(watch)

    def _listen(self, bus, name, interface, member, path, handler):
        def signal(connection, sender, obj, iface, event, params, *_):
            if not self.cancel.is_cancelled() and sender == self.owners[name]:
                handler(obj, event, params.unpack())
        sub = bus.signal_subscribe(self.owners[name], interface, member, path, None,
                                   Gio.DBusSignalFlags.NONE, signal)
        self.signals.append((bus, sub))

    def _appeared(self, bus, name, owner):
        if self.cancel.is_cancelled():
            return
        self.owners[name] = owner
        if name == LOGIN:
            self._listen(bus, name, LOGIN + '.Manager', 'PrepareForSleep', '/org/freedesktop/login1',
                         lambda path, event, args: self._loss('Computer suspending') if args[0] else None)
        elif name == SAVER:
            self._listen(bus, name, SAVER, 'ActiveChanged', None,
                         lambda path, event, args: self._loss('Screen locked') if args[0] else None)
        else:
            self._listen(bus, name, SESSION, 'Closed', None, self._closed)
            self._listen(bus, name, REQUEST, 'Response', None, self._response)
            self._listen(bus, name, KEYS, None, ROOT, self._shortcut)
        if len(self.owners) == 3:
            self.bus.call(self.owners[SAVER], '/ScreenSaver', SAVER, 'GetActive', None,
                          GLib.VariantType.new('(b)'), Gio.DBusCallFlags.NONE, 3000,
                          self.cancel, self._unlocked)

    def _unlocked(self, bus, result):
        if self.cancel.is_cancelled():
            return
        try:
            locked, = bus.call_finish(result).unpack()
        except GLib.Error:
            self._loss('Could not check screen lock')
            return
        if locked:
            self._loss('Screen locked')
            return
        self.identity = (self.bus.get_unique_name(), self.owners[PORTAL])
        if self.identity == _Session.registered:
            self._create(KEYS)
            return
        # The controller runs under Python, not necessarily in an app scope.
        # Register on the same connection that will own the shortcut session.
        self.bus.call(self.owners[PORTAL], ROOT, REGISTRY, 'Register',
                      V('(sa{sv})', (APP_ID, {})), GLib.VariantType.new('()'),
                      Gio.DBusCallFlags.NONE, 3000, self.cancel, self._registered)

    def _registered(self, bus, result):
        if self.cancel.is_cancelled():
            return
        try:
            bus.call_finish(result)
        except GLib.Error:
            if self.control:
                self._loss('Plasma could not identify Wingsuit. Reinstall Wingsuit or choose Share display.')
            else:
                self._create(CAST)
            return
        _Session.registered = self.identity
        self._create(KEYS)

    def _closed(self, path, event, args):
        if path in (self.keys, self.display):
            self._loss('Sharing session closed')

    def _request(self, interface, method, signature, args, options, done):
        # Responses can race the method return. Subscribe once before CreateSession,
        # then require both the predicted request path and its matching method reply.
        token = 'w' + secrets.token_hex(16)
        options['handle_token'] = V('s', token)
        self.request = f'{ROOT}/request/{self.sender}/{token}'
        self.done = done
        self.key_request = interface == KEYS
        self.method = method
        self.accepted = False
        self.response = None
        self.bus.call(self.owners[PORTAL], ROOT, interface, method,
                      V('(' + signature + 'a{sv})', (*args, options)), GLib.VariantType.new('(o)'),
                      Gio.DBusCallFlags.NONE, 10000, self.cancel, self._reply)

    def _reply(self, bus, result):
        if self.cancel.is_cancelled():
            return
        try:
            path, = bus.call_finish(result).unpack()
        except GLib.Error:
            self._dismiss(self.request, REQUEST)
            self._denied()
            return
        if path != self.request:
            self._dismiss(path, REQUEST)
            self._loss('Unexpected portal request')
            return
        self.accepted = True
        self._complete()

    def _response(self, path, event, args):
        if path == self.request:
            self.response = args
            self._complete()

    def _complete(self):
        if self.accepted and self.response is not None:
            self.request = None
            code, results = self.response
            if code:
                self._denied()
            else:
                self.done(results)

    def _denied(self):
        self.request = None
        if self.key_request:
            self._dismiss(self.keys, SESSION)
            self.keys = None
            if self.control:
                self._loss('Plasma did not grant global shortcuts. Control needs Stop. Try Share display.')
            else:
                self._bound({})
        elif self.control:
            reason = {'CreateSession': 'Remote desktop unavailable.',
                      'SelectDevices': 'Pointer access unavailable.',
                      'SelectSources': 'Display selection unavailable.',
                      'Start': 'Screen control was cancelled or denied.'}
            self._loss(reason[self.method] + ' Try Share display.')
        else:
            self._loss('Display sharing unavailable')

    def _create(self, interface):
        token = 's' + secrets.token_hex(16)
        expected = f'{ROOT}/session/{self.sender}/{token}'
        if interface == KEYS:
            self.keys = expected
        else:
            self.display = expected

        def created(results):
            if results.get('session_handle') != expected:
                self._loss('Unexpected portal session')
            elif interface == KEYS:
                shortcuts = [(key, {'description': V('s', text), 'preferred_trigger': V('s', trigger)})
                             for key, (text, trigger) in TRIGGERS.items()]
                self._request(KEYS, 'BindShortcuts', 'oa(sa{sv})s', (expected, shortcuts, ''),
                              {}, self._bound)
            elif interface == REMOTE:
                self._request(REMOTE, 'SelectDevices', 'o', (expected,),
                              {'types': V('u', 2), 'persist_mode': V('u', 0)}, self._select)
            else:
                self._select(results)

        self._request(interface, 'CreateSession', '', (), {'session_handle_token': V('s', token)},
                      created)

    def _bound(self, results):
        self._bindings(results.get('shortcuts', ()))
        if self.control and 'stop' not in self.bindings:
            self._loss('Control requires a global Stop shortcut. Try Share display.')
        elif not self.cancel.is_cancelled():
            self._create(self.interface)

    def _bindings(self, shortcuts):
        bindings = {}
        for key, props in shortcuts:
            text = props.get('trigger_description', '').strip()
            if key in TRIGGERS and text:
                bindings[key] = text
        if self.pressed or ('stop' in self.bindings and 'stop' not in bindings):
            self.pressed.clear()
            self.client.on_shortcut('stop', True)
        self.bindings = bindings
        if not self.cancel.is_cancelled():
            self.client.on_bindings(dict(bindings))

    def _shortcut(self, path, event, args):
        if not self.keys or not args or args[0] != self.keys:
            return
        if event == 'ShortcutsChanged':
            self._bindings(args[1])
            return
        if event not in ('Activated', 'Deactivated') or args[1] not in self.bindings:
            return
        key = args[1]
        pressed = event == 'Activated'
        if pressed == (key in self.pressed) and not (pressed and key == 'stop'):
            return
        if pressed:
            self.pressed.add(key)
        else:
            self.pressed.remove(key)
        self.client.on_shortcut(key, pressed)

    def _select(self, results):
        self._request(CAST, 'SelectSources', 'o', (self.display,),
                      {'types': V('u', 1), 'multiple': V('b', False), 'cursor_mode': V('u', 1)},
                      self._start)

    def _start(self, results):
        self._request(self.interface, 'Start', 'os', (self.display, ''), {}, self._started)

    def _started(self, results):
        streams = results.get('streams', ())
        if len(streams) != 1 or (self.control and results.get('devices') != 2):
            self._loss('Select one display and only the requested devices')
            return
        self.node, props = streams[0]
        self.geometry = tuple(props.get('position', ())) + tuple(props.get('size', ()))
        if props.get('source_type') != 1 or self.screens.count(self.geometry) != 1:
            self._loss('Could not match the selected display')
            return
        self.mapping = props.get('mapping_id')
        self.serial = props.get('pipewire-serial')
        self._fd(CAST, 'OpenPipeWireRemote', self._opened)

    def _fd(self, interface, method, done):
        def received(bus, result):
            if self.cancel.is_cancelled():
                return
            try:
                reply, fds = bus.call_with_unix_fd_list_finish(result)
                index, = reply.unpack()
                if fds is None or not 0 <= index < fds.get_length():
                    raise ValueError('Invalid descriptor')
                fd = fds.get(index)
            except (GLib.Error, ValueError):
                if interface == REMOTE:
                    done(None)
                else:
                    self._loss('Display stream unavailable')
                return
            done(fd)

        self.bus.call_with_unix_fd_list(self.owners[PORTAL], ROOT, interface, method,
                                        V('(oa{sv})', (self.display, {})), GLib.VariantType.new('(h)'),
                                        Gio.DBusCallFlags.NONE, 5000, None, self.cancel, received)

    def _opened(self, fd):
        self.stream = _Stream(fd, self.node, self.serial, self.geometry, self._playing, self._loss)

    def _playing(self):
        if self.cancel.is_cancelled():
            return
        if self.control and self.mapping:
            self._fd(REMOTE, 'ConnectToEIS', self._ready)
        else:
            self._ready(None)

    def _ready(self, fd):
        self.client.on_ready(self.geometry, self.mapping, fd)
