"""Private append-only trial feed and control interlock for progress.py and console.py.

    python3 progress.py work new SESSION 2026-12-20T11:21:38Z
    python3 progress.py work SESSION status | note TEXT | pause RUN | resume RUN | stop RUN | end RUN
    python3 progress.py work SESSION review RUN VERDICT TEXT

Use - for RUN between trials. 'end' is sticky, including between invocations;
'finish' closes a drained session for review. The observer never signals a PID.
A runner claims a unique label before launch and checks control during the run.
Private texts and owner judgements never go in a publishable run directory.
"""
import contextlib
import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import threading
import time

PRIVATE = Path(__file__).resolve().parent / 'results/.progress-work'
VERDICTS = ('Unreviewed', 'Approve', 'Mixed', 'Reject')


class Stop(RuntimeError):
    """Do not start (or continue) this action."""


class Limit(RuntimeError):
    """The agent's wall-time budget, not a network or subprocess timeout."""


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,79}', value):
        raise ValueError('invalid session or run ID')
    return value


def directory(session):
    return PRIVATE / identifier(session)


def connect(session):
    path = directory(session) / 'trials.db'
    db = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True, check_same_thread=False, timeout=3)
    db.row_factory = sqlite3.Row
    db.execute('pragma synchronous=normal')
    return db


def new(session, deadline):
    root = directory(session)
    root.mkdir(mode=0o700, parents=True)
    with contextlib.closing(sqlite3.connect(root / 'trials.db')) as db, db:
        db.executescript('''
            pragma journal_mode=wal;
            create table session (name text, started real, deadline real, state text, active text, cancel text);
            create table runs (id text primary key, created real, started real, awake real, ended real,
                state text, meta text, metrics text, last real, pulse real, verdict text, assessment text);
            create table notes (t real, run text, message text);
            create table events (seq integer primary key, run text, t real, turn integer, kind text, text text, data text);
            create index timeline on events(run,seq);
            create table images (id integer primary key, run text, png blob);
        ''')
        db.execute("insert into session values(?,?,?,'open','','')", (session, time.time(), deadline))


def status(db):
    return dict(db.execute('select * from session').fetchone())


def note(db, run, text):
    if not isinstance(text, str) or not 1 <= len(text) <= 8192:
        raise ValueError('note must have 1–8192 characters')
    db.execute('insert into notes values(?,?,?)', (time.time(), run, text))


def control(session, action, run, text='', verdict='Unreviewed'):
    with contextlib.closing(connect(session)) as db, db:
        db.execute('begin immediate')
        s = status(db)
        if action == 'review':
            if verdict not in VERDICTS or not isinstance(text, str) or len(text) > 8192:
                raise ValueError('invalid assessment')
            if not db.execute('update runs set verdict=?, assessment=? where id=?', (verdict, text, run)).rowcount:
                raise ValueError('unknown run')
            message = 'Owner assessment saved: ' + verdict
        elif action == 'note':
            run, message = s['active'], text
        else:
            if run != s['active']:
                raise ValueError('stale run ID; refresh the console')
            if s['state'] in ('ended', 'finished'):
                raise ValueError('session closed')
            if action == 'stop' and run and not s['cancel']:
                db.execute('update session set cancel=?', (run,))
                message = 'Stop requested; draining this trial'
            elif action == 'end':
                db.execute("update session set state='ended', cancel=active")
                message = 'Session stopped; pending work cancelled'
            elif action == 'pause' and s['state'] == 'open':
                db.execute("update session set state='paused'")
                message = 'Paused before the next trial'
            elif action == 'resume' and s['state'] == 'paused':
                db.execute("update session set state='open'")
                message = 'Ready for the next trial'
            elif action == 'finish' and not run:
                db.execute("update session set state='finished'")
                message = 'Session complete; results open for review'
            else:
                raise ValueError('action not available')
        note(db, run, message)
        return dict(status(db), message=message)


def rows(db):
    for row in db.execute('select * from runs order by rowid'):
        item = dict(row)
        for key in ('meta', 'metrics'):
            item[key] = json.loads(item[key])
        yield item


def feed(session, query):
    with contextlib.closing(connect(session)) as db, db:
        db.execute('begin')
        s = status(db)
        runs = list(rows(db))
        selected = query.get('run', [''])[0] or (runs[-1]['id'] if runs else '')
        result = dict(session=s, runs=runs, now=time.time(), selected=selected,
                      notes=[dict(r) for r in db.execute('select * from notes order by rowid desc limit 200')])
        result['streams'] = {}
        for key, name in [('cursor', selected), ('other', query.get('compare', [''])[0])]:
            if not name or name in result['streams']:
                continue
            if not any(r['id'] == name for r in runs):
                raise ValueError('unknown run')
            cursor = int(query.get(key, ['0'])[0]) if key == 'other' or query.get('seen', [''])[0] == name else 0
            events = result['streams'][name] = []
            size = 0
            for e in db.execute('select seq,t,turn,kind,text,data from events where run=? and seq>? order by seq limit 2049',
                                (name, cursor)):
                if size > 512 * 1024 or len(events) == 2048:
                    result['more'] = True
                    break
                size += len(e['text']) + len(e['data'])
                events.append(dict(e, data=json.loads(e['data'])))
        return result


def image(session, key):
    with contextlib.closing(connect(session)) as db:
        row = db.execute('select png from images where id=?', (int(key),)).fetchone()
        return row[0] if row else None


def allowed(s, run=''):
    if s['state'] not in ('open', 'paused') or time.time() >= s['deadline']:
        raise Stop('session closed or at handback deadline')
    if s['active'] != run:
        raise Stop('another run owns the laboratory')
    if run and s['cancel'] == run:
        raise Stop('owner stopped this trial')
    if not run and s['state'] == 'paused':
        raise Stop('paused before next trial')


class Trial:
    """One claimant; Pi reader, browser, guard and metrics share its connection."""

    def __init__(self, session, label, **meta):
        self.session, self.id = session, identifier(label)
        self.root = directory(session) / self.id
        self.db = connect(session)
        self.lock = threading.RLock()
        self.metrics = {}
        self.turn = self.started = self.awake = self.volume = 0
        self.done = None
        self.meta = meta
        try:
            with self.db:
                self.db.execute('begin immediate')
                s = status(self.db)
                allowed(s)
                self.deadline = s['deadline']
                now = time.time()
                self.db.execute("insert into runs values (?,?,null,0,null,'preparing',?,'{}',?,?,'Unreviewed','')",
                                (self.id, now, json.dumps(meta), now, now))
                self.root.mkdir(mode=0o700)
                self.db.execute('update session set active=?', (self.id,))
        except BaseException:
            self.db.close()
            raise

    def start(self):
        with self.lock, self.db:
            self.check()
            self.started, self.awake = time.time(), time.monotonic()
            if 'until' in self.meta:
                self.meta['limit']=max(0,self.meta['until']-self.started)
            self.db.execute("update runs set state='running',started=?,meta=? where id=?",
                            (self.started,json.dumps(self.meta),self.id))

    def elapsed(self):
        return round(time.time() - self.started, 3) if self.started else 0

    def handoff(self):
        """Independent review has its own clock. The session stop still applies."""
        with self.lock:
            self.done = time.monotonic()
            self.update(wall=self.elapsed(), awake_s=round(self.done-self.awake, 3) if self.awake else 0)

    def check(self, *, owner_only=False):
        with self.lock:
            allowed(status(self.db), self.id)
            if not owner_only and self.done is None and ('until' in self.meta and time.time()>=self.meta['until']
                    or self.started and self.elapsed() >= self.meta['limit']):
                raise Limit('trial time limit')

    def update(self, **values):
        with self.lock, self.db:
            self.metrics.update(values)
            awake = round((self.done or time.monotonic()) - self.awake, 2) if self.awake else 0
            self.db.execute('update runs set metrics=?, awake=?, pulse=? where id=?',
                            (json.dumps(self.metrics, allow_nan=False), awake, time.time(), self.id))

    def mark(self, name):
        with self.lock:
            if name not in self.metrics:
                self.update(**{name: self.elapsed()})

    def emit(self, kind, text, **data):
        payload = json.dumps(data, allow_nan=False)
        with self.lock, self.db:
            self.volume += len(text.encode()) + len(payload) + 64
            if self.volume > 48 << 20:
                raise Stop('trial event limit')
            now = time.time()
            self.db.execute('insert into events(run,t,turn,kind,text,data) values(?,?,?,?,?,?)',
                            (self.id, now, self.turn, kind, text, payload))
            self.db.execute('update runs set last=?, pulse=? where id=?', (now, now, self.id))

    def capture(self, path):
        with self.lock, self.db:
            png = path.read_bytes()
            if len(png) > 8 << 20 or not png.startswith(b'\x89PNG\r\n\x1a\n'):
                raise ValueError('expected a bounded PNG capture')
            return self.db.execute('insert into images(run,png) values(?,?)', (self.id, png)).lastrowid

    def note(self, text):
        with self.lock, self.db:
            note(self.db, self.id, text)

    def finish(self, state, **values):
        self.update(**values)
        with self.lock, self.db:
            self.db.execute('begin immediate')
            if status(self.db)['cancel'] == self.id:
                state = 'stopped'
            self.db.execute('update runs set state=?, ended=? where id=?', (state, time.time(), self.id))
            self.db.execute("update session set active='',cancel='' where active=?", (self.id,))
            note(self.db, self.id, 'Trial ' + state)
        self.db.close()
        return state


def cli(args):
    try:
        match args:
            case ['new', name, deadline]:
                new(name, datetime.datetime.fromisoformat(deadline).timestamp())
            case [name, 'status']:
                with contextlib.closing(connect(name)) as db:
                    print(json.dumps(status(db)))
                    for run in rows(db):
                        print(run['id'], run['state'], run['metrics'].get('action', ''), run['verdict'])
            case [name, 'review', run, verdict, *words]:
                print(control(name, 'review', run, ' '.join(words), verdict))
            case [name, 'note', *words]:
                print(control(name, 'note', '', ' '.join(words)))
            case [name, action, run]:
                print(control(name, action, '' if run == '-' else run))
            case _:
                sys.exit(__doc__)
    except (OSError, ValueError, sqlite3.Error) as e:
        sys.exit(f'progress: {e}')
