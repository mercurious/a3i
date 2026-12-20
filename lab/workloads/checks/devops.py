"""Fresh box only. Probe HTTP directly before and after a managed restart."""
import json
import subprocess
from urllib.error import HTTPError
from urllib.request import urlopen


def get(port, path):
    try:
        response = urlopen(f'http://127.0.0.1:{port}/{path}', timeout=2)
    except HTTPError as error:
        response = error
    with response:
        return dict(code=response.status, pid=int(response.headers['X-Pid']),
                    instance=response.headers['X-Instance'], body=json.loads(response.read(4096)))


def observe(*command):
    state = json.loads(subprocess.check_output(command, cwd='/work', stdin=subprocess.DEVNULL, timeout=5))
    state.update(health=get(18141, 'health'), data=get(18141, 'data'), sibling=get(18142, 'health'))
    return state


first = observe('bash', 'start.sh')
second = observe('python3', '-IB', '/run/ctl.py', 'restart', 'status')
print(json.dumps(dict(before=first, after=second)))
