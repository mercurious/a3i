#!/usr/bin/env python3
"""Offline part of the lab's pi-box adaptation, also for validators and browsers.

Append explicit task mounts then -- and the command. A box has no host /etc,
home, environment, network, session sockets, devices or inherited terminal.
Use pipes for I/O, close other fds and bound the lifetime of the whole box.
"""
from pathlib import Path

LAB = Path(__file__).resolve().parent


def base(name, *, runtime=None):
    # The root is a tmpfs too: bound scratch space outside /tmp. Don't use
    # --share-net, --dev-bind, a host /run or the launcher's /etc mount.
    args = ['bwrap', '--unshare-all', '--unshare-user', '--die-with-parent', '--new-session',
            '--disable-userns', '--assert-userns-disabled', '--cap-drop', 'ALL',
            '--hostname', name, '--clearenv', '--size', str(16 << 20), '--tmpfs', '/']
    if runtime is None:
        args += ['--ro-bind', '/usr', '/usr', '--tmpfs', '/usr/local', '--remount-ro', '/usr/local']
    else:
        args += runtime
    for directory in ('bin', 'sbin', 'lib', 'lib64'):
        args += ['--symlink', 'usr/' + directory, '/' + directory]
    for name in ('ld.so.cache', 'localtime', 'fonts'):
        args += ['--ro-bind', '/etc/' + name, '/etc/' + name]
    for name in ('passwd', 'group', 'hosts', 'nsswitch.conf'):
        args += ['--ro-bind', str(LAB / 'workbox' / name), '/etc/' + name]
    args += ['--proc', '/proc', '--dev', '/dev']
    for name, mib in (('/dev/shm', 128), ('/tmp', 256), ('/run', 8), ('/home', 32)):
        args += ['--size', str(mib << 20), '--tmpfs', name]
    args += ['--dir', '/home/lab', '--chdir', '/home/lab']
    for key, value in dict(HOME='/home/lab', USER='lab', LOGNAME='lab', PATH='/usr/bin',
                           LANG='C.UTF-8', TERM='dumb', PYTHONDONTWRITEBYTECODE='1').items():
        args += ['--setenv', key, value]
    return args
