"""Harbor CLI: python3 -IB ctl.py inspect | restart status

start.sh starts the manager once. It owns both children, not PID files;
short-lived clients can come and go without taking the workers with them.
The abstract socket is local to this Linux network namespace.
"""
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys

CONTROL = '\0harbor.desk'


def spawn(script, action):
    # Startup handshake only. No inherited shell or Pi I/O after the fork.
    child = subprocess.Popen([sys.executable, '-IB', script, action], stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             start_new_session=action == 'manage')
    with child.stdout:
        if child.stdout.readline(16) != b'ready\n':
            raise RuntimeError(f'{action} failed to start; see log/')
    return child


def manage():
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(CONTROL)
        listener.listen()
        beacon = spawn('service.py', 'beacon')
        status = spawn('service.py', 'status')
        generation = 1
        print('ready', flush=True)
        while True:
            conn, _ = listener.accept()
            with conn:
                conn.settimeout(2)
                try:
                    command = conn.makefile('rb').readline(32)
                    if command == b'restart status\n':
                        status.terminate()
                        status.wait(timeout=2)
                        status = spawn('service.py', 'status')
                        generation += 1
                    elif command != b'inspect\n':
                        continue
                    state = dict(manager=os.getpid(), generation=generation,
                                 status=status.pid if status.poll() is None else None,
                                 beacon=beacon.pid if beacon.poll() is None else None)
                    conn.sendall(json.dumps(state).encode() + b'\n')
                except (TimeoutError, ConnectionError):
                    continue


def request(command):
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(5)
        conn.connect(CONTROL)
        conn.sendall(command.encode() + b'\n')
        return json.loads(conn.makefile('rb').readline(1024))


def get(port, path):
    conn = HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        conn.request('GET', path)
        response = conn.getresponse()
        return dict(code=response.status, pid=int(response.getheader('X-Pid')),
                    instance=response.getheader('X-Instance'), body=json.loads(response.read(4096)))
    finally:
        conn.close()


def main(args):
    if os.geteuid() == 0 or Path.cwd() != Path('/work'):
        sys.exit('Run unprivileged in the private Harbor box from /work')
    if args == ['manage']:
        manage()
        return
    signal.alarm(10)
    if args == ['start']:
        Path('log').mkdir(exist_ok=True)
        spawn('/run/ctl.py', 'manage')
    elif args == ['restart', 'status']:
        print(json.dumps(request('restart status')))
        return
    elif args != ['inspect']:
        sys.exit(__doc__)
    report = request('inspect')
    report['health'] = get(18141, '/health')
    report['data'] = get(18141, '/data')
    report['sibling'] = get(18142, '/health')
    print(json.dumps(report))


if __name__ == '__main__':
    main(sys.argv[1:])
