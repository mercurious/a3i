"""Read-only userspace for the §14 creative revisit. No installed GUI packages.

Resolve shared libraries only for the trusted system executables below and
Python's own extension modules. No trial path or generated file enters ldd.
The browser runs separately; the Pi box needs only the command client.
"""
from pathlib import Path
import subprocess
import sysconfig

# The scene agent edits text files and invokes the browser. Only the
# launcher uses the shell. No package manager, management tools or desktop.
PROGRAMS = 'bash cat cp env grep hostname ln mkdir node python3 readlink sh socat timeout'.split()


def mounts():
    programs = [Path('/usr/bin')/name for name in PROGRAMS]
    std = Path(sysconfig.get_path('stdlib'))
    libraries = [*programs, *(std/'lib-dynload').glob('*.so')]
    result = subprocess.run(['ldd', *libraries],capture_output=True,text=True,
                            env={'LANG':'C','PATH':'/usr/bin'},timeout=15)
    paths = {str(path):path.resolve(strict=True) for path in programs}
    for line in result.stdout.splitlines():
        if '=> not found' in line:
            raise RuntimeError('missing dynamic library: '+line.strip())
        if ' (0x' not in line:
            continue
        name = line.partition(' (0x')[0].split('=>')[-1].strip()
        if not name.startswith('/'):
            continue
        path = Path(name).resolve(strict=True)
        if not path.is_relative_to('/usr'):
            raise RuntimeError('expected system dependency')
        dest = '/usr'+name if name.startswith('/lib') else name
        paths[dest] = path
    if '/usr/lib/ld-linux-aarch64.so.1' not in paths:
        raise RuntimeError('missing aarch64 loader')
    args=[]
    for dest,source in sorted(paths.items()):
        args += ['--ro-bind',str(source),dest]
    args += ['--ro-bind',str(std),str(std), '--tmpfs',str(std/'site-packages'),
             '--remount-ro',str(std/'site-packages'), '--ro-bind','/usr/share/zoneinfo','/usr/share/zoneinfo']
    return args
