"""Dedicated lab console for a single C3 plan: the run's dashboard, served while it lasts."""
import atexit
import contextlib
import http.server
import json
import os
import shutil
import subprocess
import sys
import threading

import console
import progress

PORT = 18738


def _tern(op):
    out = subprocess.run(["tern", "browser", json.dumps(op)], capture_output=True, text=True, timeout=10, check=True)
    return json.loads(out.stdout)["ok"]


def _focused():
    """The shown tab's focused terminal block, else its first: where a command started by Tern's
    Run button is watched. Browser blocks (an earlier dashboard) are never an owner."""
    pages = {b["block"] for b in _tern({"op": "blocks"})["blocks"]}
    out = subprocess.run(["tern", "inspect", "--json"], capture_output=True, text=True, timeout=10, check=True)
    for session in json.loads(out.stdout)["sessions"]:
        for tab in session["tabs"] if session["shown"] else ():
            blocks = [b for b in tab["blocks"] if b["id"] not in pages] if tab["shown"] else []
            for block in sorted(blocks, key=lambda b: not b["focused"]):
                return block["id"]
    raise ValueError("no shown Tern block")


def show_in_tern(url):
    """Inside Tern, the dashboard as a picture in picture over the block running the run, or, for a
    command Tern started itself (its Run button: no $TERN_PANE), over the focused block.

    A page left at the same address by an earlier run is closed first. Not opening it never stops a run."""
    inside = os.environ.get("TERN_PANE") or os.environ.get("TERN_DAEMON_SOCKET")
    if not inside or not shutil.which("tern"):
        return
    try:
        pane = os.environ.get("TERN_PANE") or _focused()
        for block in _tern({"op": "blocks"})["blocks"]:
            if block["url"].startswith(url):
                _tern({"op": "close", "block": block["block"]})
        _tern({"op": "open", "owner": int(pane), "url": url})
        print("Dashboard opened in Tern, over this block.", file=sys.stderr, flush=True)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"Dashboard not opened in Tern ({exc}); open it yourself.", file=sys.stderr, flush=True)


@contextlib.contextmanager
def dashboard(plan, directory, port=PORT):
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), console.Handler) as server:
        server.work = server.seen = None  # console.Handler's fields: no Pi session here
        progress.directory(directory)
        progress.plan(plan["limits"]["max_requests"])
        work = plan["workload"]
        progress.state.update(script=f"Calibration · {work['model']} · {plan['change']}",
                              display=dict(hz=work["active_refresh_hz"], bar=work["gate2_bars"]["prefill"][2]))
        progress.write()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"Dashboard: {url}", file=sys.stderr, flush=True)
        show_in_tern(url)
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            atexit.unregister(progress.end)
            progress.end()
