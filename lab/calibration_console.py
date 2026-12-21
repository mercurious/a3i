"""Dedicated lab console for a single C3 plan. A listening port is not a viewer.

Only a successful, visible poll acknowledging this run's start time counts.
The private URL carries no approval; approval comes from the owner's terminal.
"""
import atexit
import contextlib
import http.server
import secrets
import select
import sys
import threading
import time
import urllib.parse

import console
import progress
from calibration_review import Stop

PORT = 18738


class Handler(console.Handler):
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        if (self.headers.get("Host") != self.server.address or query.get("watch") != [self.server.token]
                or url.path not in ("/", "/state")):
            self.send_error(404)
            return
        super().do_GET()
        if url.path == "/state" and query.get("started") == [str(progress.state["started"])]:
            self.server.seen = time.monotonic() if query.get("visibility") == ["visible"] else None


class Dashboard(http.server.ThreadingHTTPServer):
    def __init__(self, port, timeout):
        super().__init__(("127.0.0.1", port), Handler)
        self.address = f"127.0.0.1:{self.server_port}"
        self.token = secrets.token_urlsafe(20)
        self.url = f"http://{self.address}/?watch={self.token}"
        self.seen = None
        self.max_age = timeout

    def age(self):
        seen = self.seen
        if seen is None or time.monotonic() - seen > self.max_age:
            raise Stop("lost_dashboard", "no visible dashboard following this run")
        return time.monotonic() - seen


@contextlib.contextmanager
def dashboard(plan, directory, port=PORT):
    with Dashboard(port, plan["screen"]["heartbeat_s"]) as server:
        progress.directory(directory)
        progress.plan(plan["limits"]["max_requests"])
        work = plan["workload"]
        progress.state.update(script=f"Calibration · {work['model']} · {plan['change']}",
                              display=dict(hz=work["active_refresh_hz"], bar=work["gate2_bars"]["prefill"][2]))
        progress.write()
        progress.note("Waiting for owner approval. No model loaded by calibration.")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            atexit.unregister(progress.end)
            progress.end()


def approve(server, sha, timeout):
    """One new, plan-specific challenge, never a reusable CLI switch or receipt."""
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Stop("approval_required", "run from the owner's interactive terminal")
    print(f"\nOpen in Tern and leave visible: {server.url}\n"
          f"The approval prompt appears here once the page is open ({timeout:.0f} s).", file=sys.stderr, flush=True)
    start = time.monotonic()
    while server.seen is None:
        if time.monotonic() - start >= timeout:
            raise Stop("lost_dashboard", "no visible viewer before approval deadline")
        time.sleep(.2)
    token = f"RUN {sha} {secrets.token_hex(4)}"
    print("One comparison only. No installation changes. To approve this plan, type exactly:\n" + token,
          file=sys.stderr, flush=True)
    remaining = max(0, timeout - (time.monotonic() - start))
    if not select.select([sys.stdin], [], [], remaining)[0]:
        raise Stop("stale_approval")
    answer = sys.stdin.readline().strip()
    age = time.monotonic() - start
    if answer != token:
        raise Stop("approval_declined")
    if age > timeout:
        raise Stop("stale_approval")
    server.age()
    return dict(plan_sha256=sha, age_s=age)
