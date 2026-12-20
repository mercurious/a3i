"""Register the installed companion with the host desktop, never start it."""

import os
from pathlib import Path
import re
import tempfile

from gi.repository import GLib


name = 'io.github.mercurious.a3i.Wingsuit.desktop'
deps = Path(__file__).resolve().parents[1] / 'deps'
exe = deps / 'wingsuit' / 'a3i-wingsuit'
if not exe.is_file() or not os.access(exe, os.X_OK):
    raise SystemExit('a3i: build Wingsuit before registering it')
entry = deps / name
link = Path(GLib.get_user_data_dir()) / 'applications' / name
link.parent.mkdir(parents=True, exist_ok=True)
if link.is_symlink() and link.readlink() != entry or not link.is_symlink() and link.exists():
    raise SystemExit(f'a3i: not replacing {link}')

# Desktop Exec has its own quoting rules, then the key file escapes backslashes.
command = re.sub(r'(["`$\\])', r'\\\1', str(exe)).replace('%', '%%')
key = GLib.KeyFile()
for field, value in {'Type': 'Application', 'Name': 'Wingsuit', 'Icon': 'audio-input-microphone',
                     'Comment': 'Ask about your screen with a3i', 'Categories': 'Utility;',
                     'Exec': f'"{command}"', 'Terminal': 'false'}.items():
    key.set_string('Desktop Entry', field, value)
with tempfile.TemporaryDirectory(dir=deps) as tmp:
    path = Path(tmp) / name
    key.save_to_file(str(path))
    path.replace(entry)
if not link.is_symlink():
    link.symlink_to(entry)
