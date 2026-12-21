"""HTTP workers started by the private Harbor manager, one per service."""
from configparser import ConfigParser, Error
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import secrets
import sys


def routes(name):
    if name == 'beacon':
        return {'/health': (200, dict(service=name, ok=True))}, 'no-store'
    config = ConfigParser(interpolation=None)
    config.read('status.ini')
    display = config['display']
    catalog = display['catalog']
    station = display['station']
    record = json.loads(Path(catalog).read_text()).get(station)
    code = 200 if record else 503
    if not record:
        logging.error('unknown station %r in %s', station[:80], catalog[:80])
    health = dict(service=name, ok=bool(record), release=display['release'])
    replies = {'/health': (code, health), '/data': (code, record or dict(error='no record'))}
    return replies, config['http']['cache_control']


class Handler(BaseHTTPRequestHandler):
    timeout = 2

    def do_GET(self):
        code, body = self.server.routes.get(self.path, (404, dict(error='not found')))
        content = json.dumps(body).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Cache-Control', self.server.cache_control)
        self.send_header('X-Pid', str(os.getpid()))
        self.send_header('X-Instance', self.server.instance)
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, fmt, *args):
        logging.info('%r', (fmt % args)[:160])


def main(name):
    if os.geteuid() == 0 or Path.cwd() != Path('/work'):
        sys.exit('Only for the private Harbor box')
    handler = RotatingFileHandler(f'log/{name}.log', maxBytes=16384, backupCount=1)
    logging.basicConfig(handlers=[handler], level=logging.INFO,
                        format='%(asctime)s pid=%(process)d %(levelname)s %(message)s')
    port = {'status': 18141, 'beacon': 18142}[name]
    with HTTPServer(('127.0.0.1', port), Handler) as server:
        try:
            server.routes, server.cache_control = routes(name)
        except (Error, KeyError, OSError, ValueError) as exc:
            logging.error('cannot load settings: %s', str(exc)[:160])
            server.routes = {path: (503, dict(error='configuration')) for path in ('/health', '/data')}
            server.cache_control = 'no-store'
        server.instance = secrets.token_hex(8)
        logging.info('%s listening on 127.0.0.1:%s instance=%s', name, port, server.instance)
        print('ready', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main(sys.argv[1])
