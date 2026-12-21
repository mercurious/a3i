"""Inside workbox only. Serve one read-only snapshot, pass the two pipes to Chrome."""
import os
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
import resource
import socket


class Assets(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never echo untrusted URLs to the controller.

    def list_directory(self, path):
        self.send_error(404)

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Content-Security-Policy',
                         "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                         "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                         "font-src 'self' data:; connect-src 'self'; object-src 'none'; "
                         "worker-src 'none'; frame-src 'none'; form-action 'none'; base-uri 'self'")
        super().end_headers()

    def do_GET(self):
        if self.path == '/favicon.ico' and not Path('favicon.ico').exists():
            self.send_response(204)  # Chrome's automatic request isn't a missing scene asset.
            self.end_headers()
        else:
            super().do_GET()


# No external server, profile, CDP port or host-mounted writable directory. Check
# the expected box before starting either process. The PID namespace is reaped
# with Chrome. A single-threaded HTTPServer needs to close speculative sockets.
os.chdir('/bundle')
if (os.uname().nodename != 'a3i-browser' or not os.statvfs('.').f_flag & os.ST_RDONLY
        or {name for _, name in socket.if_nameindex()} != {'lo'}
        or os.listdir('/home') != ['lab'] or os.listdir('/run') or Path('/dev/dri').exists()):
    raise RuntimeError('browser isolation check failed')
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
resource.setrlimit(resource.RLIMIT_FSIZE, (64 << 20, 64 << 20))
server = HTTPServer(('127.0.0.1', 8765), Assets)
if not os.fork():
    os.close(0)
    os.close(1)
    Assets.timeout = 1
    server.serve_forever()
server.server_close()
os.dup2(0, 3)
os.dup2(1, 4)
with open('/dev/null', 'r+b') as null:
    os.dup2(null.fileno(), 0)
    os.dup2(null.fileno(), 1)

# Nested user namespaces are deliberately disabled. The outer workbox, not
# Chrome's sandbox, is the security boundary. No GPU device is mounted.
chrome = '/opt/google/chrome/chrome'
os.execv(chrome, [chrome, '--headless', '--no-sandbox', '--remote-debugging-pipe',
                  '--user-data-dir=/tmp/profile', '--no-first-run', '--no-default-browser-check',
                  '--disable-sync', '--disable-background-networking', '--disable-extensions',
                  '--disable-component-update', '--disable-default-apps', '--disable-breakpad',
                  '--password-store=basic', '--renderer-process-limit=2',
                  '--js-flags=--max-old-space-size=192 --random-seed=731',
                  # Rasterize Canvas 2D directly in software. Sending every 2D
                  # operation through software GLES can stall a large scene.
                  '--disable-accelerated-2d-canvas',
                  '--use-angle=swiftshader', '--enable-unsafe-swiftshader', 'about:blank'])
