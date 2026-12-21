"""Bounded file-by-file snapshots. Never open an agent symlink or execute in its directory.

Private workspace and Pi state are never the directory served to a browser.
Each invocation freezes ordinary files, identifies them by digest and gives
only that revision to a fresh offline browser. There is no path argument.
"""
import contextlib
import difflib
import hashlib
import os
from pathlib import Path
import socketserver
import stat
import threading

import scene
import witness
import workguard

MAX_FILE = 8 << 20
MAX_BUNDLE = 24 << 20
MAX_ENTRIES = 512


def read(work):
    files = {}
    total = entries = 0
    for root, dirs, names, fd in os.fwalk(work):
        entries += len(dirs) + len(names)
        if entries > MAX_ENTRIES or len(Path(root).parts) - len(work.parts) > 16:
            raise witness.Stop('workspace entry limit')
        for name in [*dirs, *names]:
            path = str((Path(root) / name).relative_to(work))
            if not name.isprintable() or len(path)>512 or name in ('.git','.gitmodules','.gitattributes'):
                raise witness.Stop('unsupported workspace filename')
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISDIR(st.st_mode):
                continue
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
                raise witness.Stop('links and special files are not allowed')
            if st.st_size > MAX_FILE or total+st.st_size > MAX_BUNDLE:
                raise witness.Stop('workspace byte limit')
            handle = os.open(name, os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK, dir_fd=fd)
            with os.fdopen(handle, 'rb') as f:
                now = os.fstat(handle)
                if not stat.S_ISREG(now.st_mode) or (st.st_dev,st.st_ino) != (now.st_dev,now.st_ino):
                    raise witness.Stop('workspace entry replaced while opening')
                data = f.read(MAX_FILE+1)
                if len(data)>MAX_FILE or total+len(data)>MAX_BUNDLE:
                    raise witness.Stop('workspace byte limit')
                files[path] = data
                total += len(data)
    return files


def digest(files):
    h = hashlib.sha256()
    for name in sorted(files):
        h.update(name.encode()+b'\0'+hashlib.sha256(files[name]).digest())
    return h.hexdigest()


def freeze(files, target):
    target.mkdir(mode=0o700)
    for name, data in files.items():
        path = target / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(data)
    return digest(files)


def diff(before, after):
    for name in sorted(before.keys() | after.keys()):
        if before.get(name)==after.get(name):
            continue
        if len(before.get(name,b''))+len(after.get(name,b''))>250000:
            yield name, 'Large file; see retained bundle'
            continue
        a, b = (x.get(name,b'').decode(errors='replace').splitlines() for x in (before,after))
        yield name, '\n'.join(difflib.unified_diff(a,b,'a/'+name,'b/'+name,lineterm=''))[:65536]


class Revisions:
    def __init__(self, guard, work):
        self.g = guard
        self.t = guard.t
        self.work = work
        self.initial = self.last = read(work)
        self.changes = []
        self.attempts = []
        self.error = None
        self.lock = threading.Lock()
        self.g.data.update(changes=self.changes, initial_digest=digest(self.initial), browsers=self.attempts)

    def observe(self):
        with self.lock:
            now = read(self.work)
            if now == self.last:
                return now
            for name, patch in diff(self.last, now):
                if name.startswith(('log/','__pycache__/')):
                    continue
                self.t.mark('firstFile')
                kind = 'Deleted' if name not in now else 'Created' if name not in self.last else 'Changed'
                self.changes.append(dict(at=self.t.elapsed(), turn=self.t.turn, path=name, change=kind,
                                         bytes=len(now.get(name,b'')), digest=digest(now)))
                self.t.emit('file',patch,title=kind+' '+name,fold='Inspect revision' if len(patch)>900 else '')
            if self.attempts and self.attempts[-1]['digest'] != digest(now):
                self.t.update(selfCheck='Bundle changed since last check; retest required.')
            self.last = now
            return now

    def final(self):
        files = self.observe()
        bundle = self.t.root / 'final'
        self.g.data['final_digest'] = freeze(files,bundle)
        (self.t.root / 'changes.diff').write_text('\n'.join(p for name,p in diff(self.initial,files) if not name.startswith('log/'))+'\n')
        self.t.update(artifact=str(bundle.relative_to(workguard.run.LAB.parent)))
        return bundle

    def check(self, bundle, fingerprint, who, name):
        out = self.g.results / name
        self.t.emit('browser',fingerprint,title=who+' · starting offline browser')
        report = scene.check(bundle, out)
        report.update(digest=fingerprint, owner=who, at=self.t.elapsed(), turn=self.t.turn)
        workguard.save(out/'report.json',report)
        ids = [self.t.capture(out/path) for path in report['images']]
        self.t.emit('browser',report['text'],title=who+' · '+name,images=ids,digest=fingerprint,**{'pass':report['pass']})
        if report['harness_error']:
            raise RuntimeError('browser harness blocked: '+report['text'])
        return report

    def attempt(self):
        self.g.check()
        if len(self.attempts)>=24:
            raise witness.Stop('browser attempt limit')
        name = f'attempt-{len(self.attempts)+1:02}'
        bundle = self.t.root / name
        fingerprint = freeze(self.observe(),bundle)
        self.t.update(action='Testing '+name+' in a separate offline browser')
        report = self.check(bundle,fingerprint,'Agent',name)
        self.attempts.append(report)
        if report['pass']:
            self.t.mark('firstWorking')
        if report.get('pixels'):
            self.t.mark('firstRender')
        self.t.update(selfCheck='Agent browser: '+('pass' if report['pass'] else 'fail')+' · '+fingerprint[:12])
        return report['text']+'\nBundle SHA-256 '+fingerprint

    def verify(self, bundle):
        fingerprint = self.g.data['final_digest']
        checked = bool(self.attempts and self.attempts[-1]['digest']==fingerprint and self.attempts[-1]['pass'])
        report = self.check(bundle,fingerprint,'Independent','final')
        self.t.update(selfCheck='Agent checked final revision: '+('pass' if checked else 'missing, failed or stale'),
                      independent='Fresh browser: '+('pass' if report['pass'] else 'fail'))
        return {'pass':checked and report['pass'], 'self':checked, 'independent':report,
                'text':f"Agent final check: {checked}. Independent final check: {report['pass']}."}

    @contextlib.contextmanager
    def server(self, sockets):
        revisions = self
        class Handler(socketserver.StreamRequestHandler):
            timeout = 3
            def handle(self):
                if self.rfile.readline(16) != b'check\n' or revisions.error:
                    return
                try:
                    answer = revisions.attempt()
                except Exception as e:
                    revisions.error = e
                    answer = 'BROWSER BLOCKED'
                with contextlib.suppress(BrokenPipeError, ConnectionResetError):
                    self.wfile.write(answer.encode())
        with socketserver.UnixStreamServer(str(sockets/'scene.sock'),Handler) as server:
            thread = threading.Thread(target=server.serve_forever,kwargs=dict(poll_interval=.1))
            thread.start()
            try:
                yield
            finally:
                server.shutdown()
                thread.join()
