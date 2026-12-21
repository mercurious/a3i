"""One active AT-SPI window; only tab selection and submenu expansion are navigation.

Run snapshot, resolve and verified on the serialized worker. Resolve again after
any wait (including confirmation) and compare on the controller loop. Only that
loop may call dispatch, after checking generation, scene and authorization.
"""

from dataclasses import dataclass, replace
from functools import lru_cache
import os
import re
import subprocess
from time import monotonic

import gi

gi.require_version('Atspi', '2.0')
from gi.repository import Atspi, Gio, GLib


_MANUAL = re.compile(
    r'\b(?:wingsuit|polkit\w*|\w*portal\w*|k?screenlocker\w*|lock screen|unlock|'
    r'passwords?|passphrases?|passkeys?|credentials?|secrets?|one.time codes?|'
    r'pin|otp|2fa|mfa|verification code|sign in|log in|login|authenticate\w*|'
    r'keyring|kwallet\w*|private key|api key|recovery code|access token|'
    r'authentication|authori[sz]\w*|privileg\w*|administrator|sudo|root access|'
    r'permissions?|grant|allow|trust|security|screen shar\w*|share (?:this |my |your )?'
    r'(?:screen|display)|remote (?:access|desktop|control))\b')


def _normal(text):
    return ' '.join(text.casefold().split())


def _tab_request(request, label):
    # Only the user's complete spoken navigation request can narrow the
    # role. A model-generated label or effect cannot disambiguate controls.
    match = re.fullmatch(r'(?:please )?(?:switch to|go to|select|activate|open|click on|click) '
                         r'(?:the )?(.+?) tab(?: please)?[.!?]*', _normal(request))
    if not match:
        return False
    _require(match[1] == label, 'The proposed tab doesn’t match the requested name')
    return True


def ends_task(target, request):
    """Only after verification: a named tab switch is a goal, not a waypoint."""
    return target.kind in ('confirm', 'folder') or (
        target.kind == 'tab' and _tab_request(request, _normal(target.name)))


def _unique_path(matches, tab_only):
    if tab_only:
        tabs = [path for role, path in matches if role == 'page_tab']
        _require(tabs, 'I couldn’t find a visible tab with that name')
        _require(len(tabs) == 1, 'More than one tab has that name')
        return tabs[0]
    _require(len(matches) <= 1, 'More than one control has that name')
    return matches[0][1] if matches else None


def manual(text):
    """Deny known sensitive contexts, never treat absence as authorization."""
    return bool(_MANUAL.search(_normal(text).replace('_', ' ').replace('-', ' ')))


def _folder_request(request):
    return bool(re.fullmatch(r'(?:please )?open (?:the |this )?selected folder(?: please)?[.!?]*',
                             _normal(request)))


def _folder_metadata(name, label, description, state, count):
    # Dolphin's accessible description starts with the MIME comment. Accept
    # only the positive English folder type, never a link or an unknown type.
    _require(count == 1 and {'active', 'selected', 'focused', 'enabled', 'showing'} <= state,
             'Select exactly one folder in Dolphin')
    _require(name.isprintable() and len(name) <= 100 and _normal(name) == label
             and not manual(name), 'The outlined name does not match the selection')
    _require(re.match(r'^,\s*Folder(?:,|$)', description, re.I),
             'Only ordinary Dolphin folders can be opened this way')


def _dolphin(window):
    try:
        return _normal(window.app) == 'dolphin' and os.path.samefile(
            f'/proc/{window.pid}/exe', '/usr/bin/dolphin')
    except OSError:
        return False


class AccessError(ValueError):
    """A refusal safe to display, never raw D-Bus data."""


def _require(ok, message='I couldn’t identify a safe control'):
    if not ok:
        raise AccessError(message)


_EXPAND = {'expand', 'show menu', 'show-menu', 'showmenu'}
_ACTIVATE = {'press', 'click', 'toggle', 'activate'}


def classify(role, parent='', actions=(), state=(), *, selection=False):
    """Classify an already unique, showing, enabled control, not model output."""
    if role == 'page_tab':
        _require(parent == 'page_tab_list' and selection and 'selected' not in state)
        return 'tab'
    if role in ('menu', 'menu_item'):
        _require('collapsed' in state and 'expanded' not in state
                 and sum(_normal(a) in _EXPAND for a in actions) == 1)
        return 'expand'
    _require(role not in ('check_menu_item', 'radio_menu_item', 'password_text',
                          'entry', 'text', 'dialog', 'alert') and 'editable' not in state)
    _require(sum(_normal(a) in _ACTIVATE for a in actions) == 1)
    return 'confirm'


@dataclass(frozen=True)
class Window:
    app: str
    pid: int
    root: tuple
    node: tuple
    role: str
    title: str


@dataclass(frozen=True)
class Target:
    kind: str
    name: str
    state: frozenset
    role: str = ''
    path: tuple = ()
    actions: tuple = ()
    index: int = -1


# Use the AT-SPI wire interfaces via Gio. No shared libatspi cache (which
# includes background documents), event loop re-entry or proxy handoff between
# threads. A reference is always (unique accessibility bus owner, object path).
_ACCESSIBLE = Atspi.DBUS_INTERFACE_ACCESSIBLE
_ACTION = Atspi.DBUS_INTERFACE_ACTION
_SELECTION = Atspi.DBUS_INTERFACE_SELECTION
_DBUS = 'org.freedesktop.DBus'
_REGISTRY = (Atspi.DBUS_NAME_REGISTRY, Atspi.DBUS_PATH_ROOT)
_STATES = tuple((i // 32, 1 << (i % 32), value.value_nick.replace('-', '_'))
                for i, value in Atspi.StateType.__enum_values__.items())


def _active_candidate(role, state):
    # Some applications keep ACTIVE on an unmapped frame after focus moves.
    # A partly visible frame, focused object or dialog is not safe to ignore.
    if role == 'frame' and state.isdisjoint({'showing', 'visible', 'focused', 'modal'}):
        return False
    _require('modal' not in state and role not in ('dialog', 'alert'),
             'Finish the active dialog manually')
    _require(role in ('frame', 'window') and 'showing' in state,
             'Focus a visible application window, then hold to act again')
    return True


def _missing_window():
    try:
        session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        enabled, = session.call_sync('org.a11y.Bus', '/org/a11y/bus', _DBUS + '.Properties',
                                     'Get', GLib.Variant('(ss)', ('org.a11y.Status', 'IsEnabled')),
                                     GLib.VariantType.new('(v)'), Gio.DBusCallFlags.NONE,
                                     500, None).unpack()
    except GLib.Error:
        return 'Desktop accessibility is unavailable'
    if not enabled:
        return ('Desktop accessibility is off. Run wingsuit/accessibility.sh on '
                'in the a3i folder to use Hold to act.')
    return 'Focus the window you want to control, then hold to act again'


@lru_cache(maxsize=1)
def _bus():
    session = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    address, = session.call_sync('org.a11y.Bus', '/org/a11y/bus', 'org.a11y.Bus',
                                 'GetAddress', None, GLib.VariantType.new('(s)'),
                                 Gio.DBusCallFlags.NONE, 1000, None).unpack()
    flags = Gio.DBusConnectionFlags
    return Gio.DBusConnection.new_for_address_sync(
        address, flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None)


class _Read:
    def __init__(self, seconds=2):
        try:
            self.bus = _bus()
        except GLib.Error:
            raise AccessError('Desktop accessibility is unavailable') from None
        self.deadline = monotonic() + seconds

    def call(self, node, method, result, interface=_ACCESSIBLE, args=None):
        ms = int((self.deadline - monotonic()) * 1000)
        _require(ms > 0, 'Accessibility timed out')
        try:
            reply = self.bus.call_sync(*node, interface, method, args,
                                       GLib.VariantType.new('(' + result + ')'),
                                       Gio.DBusCallFlags.NO_AUTO_START, min(150, ms), None)
        except GLib.Error:
            raise AccessError('I lost access to the control') from None
        return reply.unpack()[0]

    def prop(self, node, key, interface=_ACCESSIBLE):
        return self.call(node, 'Get', 'v', _DBUS + '.Properties',
                         GLib.Variant('(ss)', (interface, key)))

    def name(self, node):
        name = self.prop(node, 'Name')
        _require(isinstance(name, str))
        return name

    def children(self, node):
        children = self.call(node, 'GetChildren', 'a(so)')
        _require(len(children) <= 1024)
        for child in children:
            _require(Gio.dbus_is_unique_name(child[0]) and child[1] != Atspi.DBUS_PATH_NULL
                     and (node == _REGISTRY or child[0] == node[0]))
        return children

    def role(self, node):
        role = Atspi.Role.__enum_values__.get(self.call(node, 'GetRole', 'u'))
        _require(role is not None and role != Atspi.Role.INVALID)
        return role.value_nick.replace('-', '_')

    def state(self, node):
        words = self.call(node, 'GetState', 'au')
        _require(len(words) == 2)
        state = frozenset(name for i, mask, name in _STATES if words[i] & mask)
        _require(not state.intersection(('invalid', 'defunct', 'stale')))
        return state

    def window(self, root, node):
        state = self.state(node)
        role = self.role(node)
        _require({'active', 'showing'} <= state and 'modal' not in state
                 and role in ('frame', 'window') and self.prop(node, 'Parent') == root,
                 'The active window changed — focus it and try again')
        pid = self.call((_DBUS, '/org/freedesktop/DBus'), 'GetConnectionUnixProcessID',
                        'u', _DBUS, GLib.Variant('(s)', (node[0],)))
        app, title = self.name(root), self.name(node)
        _require(pid and app.strip() and app.isprintable() and len(app) <= 100
                 and not manual(app) and not manual(title), 'Use this window manually')
        return Window(app, pid, root, node, role, title)

    def active(self):
        active = None
        for root in self.children(_REGISTRY):
            for node in self.children(root):
                state = self.state(node)
                if 'active' not in state or not _active_candidate(self.role(node), state):
                    continue
                _require(active is None, 'More than one visible window is active')
                active = self.window(root, node)
        if active is None:
            raise AccessError(_missing_window())
        return active

    def scan(self, window, label=None, *, tab_only=False, folder_view=False):
        # Never request text, values, descriptions, or names of text fields.
        # Incomplete walks cannot establish uniqueness or authorize visual input.
        matches = []
        pending = [(window.node,)]
        seen = set()
        while pending:
            path = pending.pop()
            node = path[-1]
            _require(node not in seen and len(path) <= 32 and len(seen) < 1024)
            seen.add(node)
            state = self.state(node)
            if 'showing' not in state:
                _require('focused' not in state)
                continue
            role = self.role(node)
            field = role in ('text', 'entry', 'spin_button') or 'editable' in state
            _require(role not in ('dialog', 'alert', 'password_text') and 'modal' not in state
                     and not ('focused' in state and field),
                     'Finish the dialog or field manually')
            if folder_view and role == 'list' and 'active' in state and not field:
                matches.append((role, path))
            if (label or folder_view) and not field and node != window.node:
                if role == 'page_tab' or _ACTION in self.call(node, 'GetInterfaces', 'as'):
                    name = _normal(self.name(node))
                    _require(name not in ('allow', 'grant access', 'authorize', 'authenticate',
                                          'share screen', 'allow once', 'always allow'),
                             'Handle permissions manually')
                    if name == label:
                        matches.append((role, path))
            children = self.children(node)
            _require(len(children) + len(pending) + len(seen) <= 1024)
            pending.extend(path + (child,) for child in children)
        _require(self.window(window.root, window.node) == window, 'The active window changed')
        return _unique_path(matches, tab_only)

    def folder(self, path, label):
        view = path[-1]
        _require(self.role(view) == 'list' and {'active', 'enabled', 'showing'} <= self.state(view)
                 and _SELECTION in self.call(view, 'GetInterfaces', 'as'),
                 'Focus the folder list in Dolphin')
        count = self.prop(view, 'NSelectedChildren', _SELECTION)
        _require(count == 1, 'Select exactly one folder in Dolphin')
        item = self.call(view, 'GetSelectedChild', '(so)', _SELECTION, GLib.Variant('(i)', (0,)))
        _require(item[0] == view[0] and self.prop(item, 'Parent') == view
                 and self.role(item) == 'list_item', 'The folder selection changed')
        state, name = self.state(item), self.name(item)
        _folder_metadata(name, label, self.prop(item, 'Description'), state, count)
        _require(_normal(self.name(view)) != label, 'I couldn’t distinguish these folders')
        return Target('folder', name, state, 'list_item', path + (item,))

    def target(self, path, label):
        _require(len(path) >= 2)
        parent, node = path[-2:]
        role, name, state = self.role(node), self.name(node), self.state(node)
        _require(_normal(name) == label and {'enabled', 'showing'} <= state
                 and name.isprintable() and len(name) <= 100 and 'editable' not in state)
        _require(self.prop(node, 'Parent') == parent)
        if role == 'page_tab':
            kind = classify(role, self.role(parent), state=state,
                            selection=_SELECTION in self.call(parent, 'GetInterfaces', 'as'))
            _require({'enabled', 'showing'} <= self.state(parent))
            index = self.call(node, 'GetIndexInParent', 'i')
            _require(index >= 0 and self.call(parent, 'GetChildAtIndex', '(so)',
                                              args=GLib.Variant('(i)', (index,))) == node)
            return Target(kind, name, state, role, path, (), index)
        count = self.prop(node, 'NActions', _ACTION)
        _require(type(count) is int and 1 <= count <= 16)
        actions = tuple(self.call(node, 'GetName', 's', _ACTION, GLib.Variant('(i)', (i,)))
                        for i in range(count))
        kind = classify(role, actions=actions, state=state)
        allowed = _EXPAND if kind == 'expand' else _ACTIVATE
        index = next(i for i, a in enumerate(actions) if _normal(a) in allowed)
        return Target(kind, name, state, role, path, actions, index)


def snapshot():
    read = _Read()
    window = read.active()
    read.scan(window)
    return window


def resolve(window, label, request):
    _require(_normal(label) and len(label) <= 100 and label.isprintable() and not manual(label),
             'Use this control manually')
    read = _Read()
    _require(read.active() == window, 'The active window changed')
    key = _normal(label)
    if _folder_request(request):
        _require(_dolphin(window), 'Use this command in Dolphin')
        # Read the actual KDE preference again after confirmation. A second
        # click on a single-click desktop could land in the newly opened view.
        try:
            mode = subprocess.run(['kreadconfig6', '--file', 'kdeglobals', '--group', 'KDE',
                                   '--key', 'SingleClick', '--default', 'false'],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  timeout=1, check=True).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            raise AccessError('Could not check Dolphin’s click setting') from None
        _require(mode == b'false', 'Open this folder manually in single-click mode')
        view = read.scan(window, folder_view=True)
        _require(view, 'Focus the folder list in Dolphin')
        return read.folder(view, key)
    tab_only = _tab_request(request, key)
    path = read.scan(window, key, tab_only=tab_only)
    if path is None:
        return Target('visual', label, frozenset())
    target = read.target(path, key)
    _require(not tab_only or target.kind == 'tab', 'The tab changed — ask again')
    return target


def clear_effect(target, effect):
    """Only present explicit, named effects. Generic 'click here' isn't one."""
    words = _normal(effect).strip('.')
    name = _normal(target.name)
    if not name or name not in words or manual(words):
        return False
    if target.role in ('check_box', 'toggle_button'):
        if 'indeterminate' in target.state:
            return False
        prefixes = ('disable ', 'uncheck ', 'turn off ') if 'checked' in target.state else (
            'enable ', 'check ', 'turn on ')
        return words.startswith(prefixes)
    return words.startswith(('open ', 'select ', 'activate ', 'enable ', 'disable ', 'turn on ',
                             'turn off ', 'send ', 'submit ', 'delete ', 'buy ', 'save ', 'close ',
                             'start ', 'stop ', 'apply ', 'remove ', 'choose ', 'switch to '))


def current(window):
    return _Read(0.075).window(window.root, window.node) == window


def folder_current(window, target):
    read = _Read(0.075)
    return (_dolphin(window) and target.kind == 'folder'
            and read.folder(target.path[:-1], _normal(target.name)) == target
            and read.window(window.root, window.node) == window)


def dispatch(window, target):
    """No walks here: recheck the exact worker-resolved chain and action only."""
    _require(target.path and target.path[0] == window.node and not manual(target.name))
    read = _Read(0.075)
    for parent, child in zip(target.path, target.path[1:-1]):
        _require(read.prop(child, 'Parent') == parent and 'showing' in read.state(child))
    _require(read.target(target.path, _normal(target.name)) == target, 'The control changed')
    _require(read.window(window.root, window.node) == window, 'The active window changed')
    index = GLib.Variant('(i)', (target.index,))
    if target.kind == 'tab':
        ok = read.call(target.path[-2], 'SelectChild', 'b', _SELECTION, index)
    else:
        ok = read.call(target.path[-1], 'DoAction', 'b', _ACTION, index)
    _require(ok, 'I couldn’t verify the action')
    return True


def _same_destination(window, current, target):
    # Navigating into a folder or changing tabs can update the caption.
    # The process and accessible window must still be identical.
    if target.kind in ('tab', 'folder'):
        window = replace(window, title=current.title)
    return current == window


def _opened_folder(window, current, target, view, name):
    return (_same_destination(window, current, target) and window.title != current.title
            and view == target.path[:-1] and _normal(name) == _normal(target.name))


def verified(window, target, request):
    """Return the current window only after a transition on the same named object."""
    if not target.path:
        return None
    try:
        read = _Read()
        current = read.active()
        if not _same_destination(window, current, target):
            return None
        key = _normal(target.name)
        if target.kind == 'folder':
            if not _folder_request(request) or not _dolphin(current):
                return None
            view = read.scan(current, folder_view=True)
            if not view or not _opened_folder(window, current, target, view, read.name(view[-1])):
                return None
            return current
        if read.scan(current, key, tab_only=_tab_request(request, key)) != target.path:
            return None
        node = target.path[-1]
        if read.role(node) != target.role or read.name(node) != target.name:
            return None
        state = read.state(node)
        if 'showing' not in state:
            return None
        if target.kind == 'tab':
            changed = 'selected' in state and 'selected' not in target.state
        elif target.kind == 'expand':
            changed = 'expanded' in state and 'collapsed' not in state and 'collapsed' in target.state
        else:
            changed = ('checked' in state) != ('checked' in target.state) and 'indeterminate' not in state
        return current if changed else None
    except ValueError:
        return None
