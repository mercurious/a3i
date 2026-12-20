"""Single-display libei sender. All operations run on the controller's GLib loop."""

import ctypes as C
import os

from gi.repository import GLib, GLibUnix


# libei 1.6, src/libei.h. Only the events allowed in a single immutable binding.
_CONNECT = 1
_SEAT_ADDED = 3
_DEVICE_ADDED = 5
_DEVICE_RESUMED = 8
_SYNC = 91
_VIRTUAL = 1
_ABSOLUTE = 1 << 1
_BUTTON = 1 << 5
_BTN_LEFT = 0x110
_ERRORS = GLib.IO_ERR | GLib.IO_HUP | GLib.IO_NVAL


def _sender_api():
    lib = C.CDLL('libei.so.1')
    ptr = C.c_void_p

    def bind(name, result, *args):
        fn = getattr(lib, 'ei_' + name)
        fn.restype = result
        fn.argtypes = args

    bind('new_sender', ptr, ptr)
    bind('configure_name', None, ptr, C.c_char_p)
    bind('setup_backend_fd', C.c_int, ptr, C.c_int)
    bind('get_fd', C.c_int, ptr)
    bind('dispatch', None, ptr)
    bind('get_event', ptr, ptr)
    bind('now', C.c_uint64, ptr)
    bind('unref', ptr, ptr)
    bind('event_unref', ptr, ptr)
    bind('event_get_type', C.c_int, ptr)
    bind('event_get_seat', ptr, ptr)
    bind('event_get_device', ptr, ptr)
    bind('seat_has_capability', C.c_bool, ptr, C.c_int)
    bind('seat_bind_capabilities', None, ptr)  # variadic, NULL-terminated
    bind('device_ref', ptr, ptr)
    bind('device_unref', ptr, ptr)
    bind('device_get_type', C.c_int, ptr)
    bind('device_has_capability', C.c_bool, ptr, C.c_int)
    bind('device_get_region', ptr, ptr, C.c_size_t)
    bind('region_get_mapping_id', C.c_char_p, ptr)
    for field in ('x', 'y', 'width', 'height'):
        bind('region_get_' + field, C.c_uint32, ptr)
    bind('device_start_emulating', None, ptr, C.c_uint32)
    bind('device_pointer_motion_absolute', None, ptr, C.c_double, C.c_double)
    bind('device_button_button', None, ptr, C.c_uint32, C.c_bool)
    bind('device_frame', None, ptr, C.c_uint64)
    bind('device_stop_emulating', None, ptr)
    return lib


class Pointer:
    """Take ownership of ConnectToEIS's fd, including on construction failure."""

    def __init__(self, eis_fd, mapping_id, geometry, on_loss):
        self._context = self._device = self._watch = None
        self._expected = _CONNECT
        self._sequence = 0
        self._on_loss = on_loss
        try:
            if not isinstance(mapping_id, str) or not mapping_id:
                raise ValueError('Missing pointer mapping')
            self._mapping = mapping_id.encode()
            _, _, self._width, self._height = geometry
            self._lib = lib = _sender_api()
            self._context = lib.ei_new_sender(None)
            if not self._context:
                raise ValueError('Pointer unavailable')
            lib.ei_configure_name(self._context, b'Wingsuit')
            status = lib.ei_setup_backend_fd(self._context, eis_fd)
            eis_fd = None  # libei owns it even on setup failure
            if status != 0:
                raise ValueError('Pointer connection failed')
            fd = lib.ei_get_fd(self._context)
            if fd < 0:
                raise ValueError('Pointer connection unavailable')
            self._watch = GLibUnix.fd_add_full(GLib.PRIORITY_DEFAULT, fd,
                                               GLib.IO_IN | _ERRORS, self._readable)
        except (OSError, AttributeError) as exc:
            raise ValueError('libei sender unavailable') from exc
        finally:
            if not self._watch:
                self.close()
            if eis_fd is not None:
                os.close(eis_fd)

    @property
    def ready(self):
        return self._device is not None and self._expected is None

    def _event(self, event):
        lib = self._lib
        kind = lib.ei_event_get_type(event)
        if kind == _SYNC:
            return True  # unref sends the reply
        if kind != self._expected:
            # Disconnect, pause, removal, additional devices/seats: never
            # resume, rebind or retarget a pending approval on this session.
            return False
        if kind == _CONNECT:
            self._expected = _SEAT_ADDED
        elif kind == _SEAT_ADDED:
            seat = lib.ei_event_get_seat(event)
            if not seat or not (lib.ei_seat_has_capability(seat, _ABSOLUTE)
                                and lib.ei_seat_has_capability(seat, _BUTTON)):
                return False
            lib.ei_seat_bind_capabilities(seat, C.c_int(_ABSOLUTE), C.c_int(_BUTTON), C.c_void_p())
            self._expected = _DEVICE_ADDED
        elif kind == _DEVICE_ADDED:
            device = lib.ei_event_get_device(event)
            if (not device or lib.ei_device_get_type(device) != _VIRTUAL
                    or not lib.ei_device_has_capability(device, _ABSOLUTE)
                    or not lib.ei_device_has_capability(device, _BUTTON)):
                return False
            # Regions are borrowed and immutable over the device lifetime.
            region = lib.ei_device_get_region(device, 0)
            if (not region or lib.ei_device_get_region(device, 1)
                    or lib.ei_region_get_mapping_id(region) != self._mapping
                    or lib.ei_region_get_width(region) != self._width
                    or lib.ei_region_get_height(region) != self._height):
                return False
            self._x = lib.ei_region_get_x(region)
            self._y = lib.ei_region_get_y(region)
            self._device = lib.ei_device_ref(device)
            self._expected = _DEVICE_RESUMED
        elif kind == _DEVICE_RESUMED:
            if lib.ei_event_get_device(event) != self._device:
                return False
            self._expected = None
        return True

    def _readable(self, fd, condition, data=None):
        return self._dispatch(condition)

    def _dispatch(self, condition=0):
        lib = self._lib
        if not condition & _ERRORS:
            lib.ei_dispatch(self._context)
            while event := lib.ei_get_event(self._context):
                try:
                    if not self._event(event):
                        break
                finally:
                    lib.ei_event_unref(event)
            else:
                return True
        notify = self._on_loss
        self.close()
        notify()
        return False

    def click(self, box, *, double=False):
        if (not isinstance(box, (tuple, list)) or len(box) != 4
                or any(type(n) not in (int, float) for n in box)):
            raise ValueError('Invalid pointer target')
        left, top, right, bottom = box
        if not (0 <= left < right <= self._width and 0 <= top < bottom <= self._height):
            raise ValueError('Pointer target outside display')
        # A GLib fd notification may still be pending behind confirmation.
        if not self.ready or not self._dispatch():
            raise ValueError('Pointer no longer available')
        lib, device = self._lib, self._device
        x = self._x + (left + right) / 2
        y = self._y + (top + bottom) / 2
        self._sequence += 1
        lib.ei_device_start_emulating(device, self._sequence)
        try:
            lib.ei_device_pointer_motion_absolute(device, x, y)
            lib.ei_device_frame(device, lib.ei_now(self._context))
            # One confirmed gesture at one position. Never retry a click
            # based on a missing visual result.
            for _ in range(2 if double else 1):
                try:
                    lib.ei_device_button_button(device, _BTN_LEFT, True)
                    lib.ei_device_frame(device, lib.ei_now(self._context))
                finally:
                    lib.ei_device_button_button(device, _BTN_LEFT, False)
                    lib.ei_device_frame(device, lib.ei_now(self._context))
        finally:
            lib.ei_device_stop_emulating(device)

    def close(self):
        if self._watch:
            GLib.source_remove(self._watch)
            self._watch = None
        if self._device:
            self._device = self._lib.ei_device_unref(self._device)
        if self._context:
            self._context = self._lib.ei_unref(self._context)
        self._on_loss = None
