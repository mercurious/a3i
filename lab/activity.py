"""Private single-slot llama-server activity for Plasma, without polling the model.

Follow only the new server's log. Hold one session bus name while it works;
closing the connection (including process death) clears the indication.
No request data, model identifier or command channel on the bus.
"""
import contextlib
import ctypes
import os
import re
import sys
import threading


PREFIX = b'io.github.mercurious.a3i.Lab.'
# b13019: router children prefix their lines with [port]. Match the server's
# own records, not arbitrary mentions of a phase in a prompt or diagnostic.
SLOT = re.compile(rb'\bslot +\w+: id +\d+ \| task -?\d+ \| (.*)')


def transition(phase, line):
    if b'srv ' in line:
        if b'load_model: loading model ' in line:
            return 'Loading'
        if (b': model loaded' in line or b': failed to load model' in line
                or b': all slots are idle' in line or b' exited with status ' in line):
            return None
    if b'slot ' in line and (match := SLOT.search(line)):
        event = match[1]
        if event.startswith((b'processing task,', b'new prompt,', b'prompt processing,')):
            return 'Reading'
        if event.startswith((b'init sampler,', b'n_gen =')):
            return 'Writing'
        if event.startswith(b'stop processing:'):
            return None
    return phase


@contextlib.contextmanager
def phase_bus():
    # sd-bus belongs to systemd, already required on the Plasma host.
    lib = ctypes.CDLL('libsystemd.so.0')
    bus = ctypes.c_void_p()
    lib.sd_bus_open_user.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
    lib.sd_bus_request_name.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint64]
    lib.sd_bus_release_name.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.sd_bus_flush_close_unref.argtypes = [ctypes.c_void_p]
    lib.sd_bus_flush_close_unref.restype = ctypes.c_void_p
    status = lib.sd_bus_open_user(ctypes.byref(bus))
    if status < 0:
        raise OSError(-status, os.strerror(-status))
    current = None

    def publish(phase):
        nonlocal current
        if phase == current:
            return
        if phase:
            status = lib.sd_bus_request_name(bus, PREFIX + phase.encode(), 0)
            if status < 0:
                raise OSError(-status, os.strerror(-status))
        if current:
            status = lib.sd_bus_release_name(bus, PREFIX + current.encode())
            if status < 0:
                raise OSError(-status, os.strerror(-status))
        current = phase

    try:
        yield publish
    finally:
        lib.sd_bus_flush_close_unref(bus)


@contextlib.contextmanager
def native():
    """Direct verification probes load and decode without a server."""
    with phase_bus() as publish:
        publish('Loading')
        yield publish


def _watch(source, publish, stop):
    phase = None
    tail = b''
    while not stop.is_set():
        data = source.read(65536)
        if not data:
            stop.wait(.1)  # the glyph steps at 10 Hz
            continue
        *lines, tail = (tail + data).split(b'\n')
        tail = tail[:512]
        for line in lines:
            new = transition(phase, line)
            if new != phase:
                publish(new)
                phase = new


@contextlib.contextmanager
def follow(log):
    """Enter after creating a fresh log, leave on normal exit or cancellation."""
    if sys.platform != 'linux' or not (os.environ.get('DBUS_SESSION_BUS_ADDRESS') or os.environ.get('KDE_FULL_SESSION')):
        yield
        return
    # Open synchronously: a missing log or session bus must not silently
    # turn a desktop run into an unobserved one. Propagate observer failures
    # on drain without masking a cancellation or interrupting a GPU submission.
    with open(log, 'rb') as source, phase_bus() as publish:
        stop = threading.Event()
        errors = []

        def watch():
            try:
                _watch(source, publish, stop)
            except OSError as error:
                errors.append(error)

        observer = threading.Thread(target=watch, daemon=True)
        observer.start()
        try:
            yield
        finally:
            stop.set()
            observer.join()
        if errors:
            raise errors[0]
