"""Dedicated lab console for a single C3 plan: the run's dashboard, served while it lasts."""
import atexit
import contextlib
import http.server
import sys
import threading

import console
import progress

PORT = 18738


@contextlib.contextmanager
def dashboard(plan, directory, port=PORT):
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), console.Handler) as server:
        progress.directory(directory)
        progress.plan(plan["limits"]["max_requests"])
        work = plan["workload"]
        progress.state.update(script=f"Calibration · {work['model']} · {plan['change']}",
                              display=dict(hz=work["active_refresh_hz"], bar=work["gate2_bars"]["prefill"][2]))
        progress.write()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        print(f"Dashboard: http://127.0.0.1:{server.server_port}/", file=sys.stderr, flush=True)
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()
            atexit.unregister(progress.end)
            progress.end()
