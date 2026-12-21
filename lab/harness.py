#!/usr/bin/env python3
"""L0 (DOSSIER.md section 17.3): what a harness sends before the first word.

    harness.py capture [pi|omp ...]   each harness once, in an empty directory, against a local stub that
                                      records its requests and answers "ok": no model, nothing on the GPU
    harness.py count [URL]            the captured first requests counted by the template and tokenizer of
                                      the llama-server at URL (default the lab's): /apply-template and
                                      /tokenize, no completion. results/air/harness.json; lazy.py calls it
                                      on each model it loads

A harness runs with a fresh configuration directory that holds a3i's own files for it (../harnesses)
with the address changed to the stub's: not the owner's settings, sessions, rules or login. What is
counted is what a new installation sends. Pi looks for local models only when it may use the network
at start, so it also gets its own record of the ones it found at the installed governor
(~/.pi/agent/models-store.json), moved to the stub the same way, and runs --offline: nothing is asked
of pi.dev. The request bodies carry this machine's paths: they stay in
$XDG_RUNTIME_DIR/a3i-harness (0700) and only counts go under results/. The stub answers /v1/models with
what the installed governor answers, if it is up (a GET that loads nothing), and every other GET with
404. No verdict.
"""
import http.server
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error

import run

PORT = 18736  # 18733 llama-server, 18734 gate0, 18735 governor, 18737 console.py, 18738 calibrate.py
STUB = f"http://127.0.0.1:{PORT}"
INSTALLED = "http://127.0.0.1:8088"  # the address in ../harnesses
PRIVATE = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "a3i-harness"
FILES = run.LAB.parent / "harnesses"
OUT = run.LAB / "results/air/harness.json"
MODEL = "gemma-4-E4B_q4_0-it"
BRIEF = "Reply with the single word ok."
SENT = ("max_tokens", "max_completion_tokens", "reasoning_effort", "temperature", "top_p", "stream", "tool_choice")
SYSTEM = ("system", "developer")


class Stub(http.server.BaseHTTPRequestHandler):
    """HTTP/1.0: a streamed answer ends where the connection does."""

    def log_message(self, *args):
        pass

    def answer(self, status, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.seen.append(f"GET {self.path}")
        if self.path.split("?")[0].rstrip("/") in ("/v1/models", "/models"):
            self.answer(200, self.server.models)
        else:
            self.answer(404, {"error": {"message": "the stub has /v1/models alone", "type": "not_found"}})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.seen.append(f"POST {self.path}")
        if not self.path.split("?")[0].endswith("/chat/completions"):
            self.answer(404, {"error": {"message": "the stub completes chats alone", "type": "not_found"}})
            return
        request = json.loads(body)
        self.server.bodies.append(request)
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if not request.get("stream"):
            self.answer(200, {"id": "stub", "object": "chat.completion", "created": 0, "model": MODEL, "usage": usage,
                              "choices": [{"index": 0, "finish_reason": "stop",
                                           "message": {"role": "assistant", "content": "ok"}}]})
            return
        chunks = [[{"index": 0, "delta": {"role": "assistant", "content": "ok"}, "finish_reason": None}],
                  [{"index": 0, "delta": {}, "finish_reason": "stop"}], []]
        events = [{"id": "stub", "object": "chat.completion.chunk", "created": 0, "model": MODEL, "choices": c}
                  for c in chunks]
        events[-1]["usage"] = usage
        self.answer(200, ("".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n").encode(),
                    "text/event-stream")


def environment(root, home):
    """Nothing of the session this runs in: an agent's own harness has variables of its own set."""
    (root / "run").mkdir(mode=0o700)
    kept = {key: os.environ[key] for key in ("PATH", "LANG", "USER", "LOGNAME", "SHELL") if key in os.environ}
    return dict(kept, HOME=str(home), TERM="dumb", XDG_RUNTIME_DIR=str(root / "run"))


def moved(path):
    """One of a3i's harness files with the stub in the installed governor's place."""
    text = path.read_text()
    assert INSTALLED in text, f"{path}: no {INSTALLED} to replace"
    return text.replace(INSTALLED, STUB)


def pi(root):
    agent = root / "agent"
    agent.mkdir()
    (agent / "auth.json").write_text(moved(FILES / "pi/auth.json"))
    (agent / "models-store.json").write_text(moved(pathlib.Path.home() / ".pi/agent/models-store.json"))
    shutil.copy(FILES / "pi/models.json", agent / "models.json")
    return (["pi", "--agent-dir", str(agent), "--no-session", "--offline", "--print", "--model",
             f"llama.cpp/{MODEL}", BRIEF], environment(root, pathlib.Path.home()))


def omp(root):
    home = root / "home"
    (home / ".omp/agent").mkdir(parents=True)
    (home / ".omp/agent/models.yml").write_text(moved(FILES / "omp/models.yml"))
    return (["omp", "--print", "--no-session", "--no-title", "--offline", "--cwd", str(root / "work"), "--model",
             f"llama.cpp/{MODEL}", BRIEF], environment(root, home))


HARNESSES = {"pi": pi, "omp": omp}


def left_behind(root):
    """Processes still running with one of this capture's directories as HOME or XDG_RUNTIME_DIR."""
    marks = [f"HOME={root}/".encode(), f"XDG_RUNTIME_DIR={root}/".encode()]
    out = []
    for path in pathlib.Path("/proc").glob("[0-9]*/environ"):
        try:
            if any(mark in path.read_bytes() for mark in marks):
                out.append(int(path.parent.name))
        except OSError:
            pass
    return out


def capture(name):
    root = PRIVATE / name
    shutil.rmtree(root, ignore_errors=True)
    (root / "work").mkdir(parents=True)
    argv, env = HARNESSES[name](root)
    version = subprocess.run([argv[0], "--version"], capture_output=True, text=True, env=env, timeout=60)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Stub)
    server.seen, server.bodies = [], []
    try:
        server.models = run.http_json(f"{INSTALLED}/v1/models", timeout=5)
    except (OSError, ValueError):
        server.models = {"object": "list", "data": [{"id": MODEL, "object": "model", "owned_by": "llamacpp"}]}
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        proc = subprocess.run(argv, cwd=root / "work", env=env, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=180, start_new_session=True)
        status, said = proc.returncode, (proc.stdout + proc.stderr).strip()
    except subprocess.TimeoutExpired as e:
        status, said = "timeout", str(e.stdout or "")
    finally:
        server.shutdown()
        server.server_close()
        for pid in left_behind(root):
            os.kill(pid, signal.SIGTERM)
    for path in root.iterdir():  # a harness unpacks itself into its home, and this directory is in RAM
        shutil.rmtree(path)
    (root / "requests.json").write_text(json.dumps(server.bodies))
    summary = {"version": (version.stdout + version.stderr).strip().splitlines()[:1], "exit": status,
               "seen": server.seen, "said": said[-300:]}
    (root / "summary.json").write_text(json.dumps(summary))
    print(f"{name}: exit {status}, {len(server.bodies)} completion requests, {server.seen}", flush=True)
    if not server.bodies:
        print(f"{name}: nothing captured: {said[-600:]}", flush=True)


def tokens(url, body):
    """How many tokens the server would read for a chat request, or what it answers instead."""
    try:
        prompt = run.http_json(f"{url}/apply-template", body, timeout=300)["prompt"]
        return len(run.http_json(f"{url}/tokenize", {"content": prompt, "parse_special": True}, timeout=300)["tokens"])
    except urllib.error.HTTPError as e:
        return f"{e.code}: {e.read()[:200].decode(errors='replace')}"


def parts(url, body):
    """The whole request, and by difference its tool definitions and its system messages."""
    body = {key: value for key, value in body.items() if key != "stream"}
    plain = {key: value for key, value in body.items() if key not in ("tools", "tool_choice")}
    rest = [m for m in body["messages"] if m.get("role") not in SYSTEM]
    total, no_tools, no_system = tokens(url, body), tokens(url, plain), tokens(url, {**plain, "messages": rest})
    out = {"total": total, "rest": no_system}
    if isinstance(total, int) and isinstance(no_tools, int):
        out["tools"] = total - no_tools
    if isinstance(no_tools, int) and isinstance(no_system, int):
        out["system"] = no_tools - no_system
    return out


def count(url):
    """Add the loaded model's counts of every captured first request to results/air/harness.json."""
    props = run.http_json(f"{url}/props", timeout=30)
    model = pathlib.Path(props["model_path"]).stem
    window = props["default_generation_settings"]["n_ctx"]
    out = json.loads(OUT.read_text()) if OUT.exists() else {"brief": BRIEF, "harnesses": {}}
    for root in sorted(p for p in PRIVATE.glob("*") if (p / "requests.json").exists()):
        bodies = json.loads((root / "requests.json").read_text())
        summary = json.loads((root / "summary.json").read_text())
        h = out["harnesses"].setdefault(root.name, {})
        h.update(version=summary["version"], exit=summary["exit"], seen=summary["seen"], completions=len(bodies),
                 captured=time.strftime("%Y-%m-%d %H:%M", time.localtime((root / "requests.json").stat().st_mtime)))
        if not bodies:
            continue
        first = bodies[0]
        system = [m for m in first["messages"] if m.get("role") in SYSTEM]
        h.update(sent={key: first[key] for key in SENT if key in first}, messages=len(first["messages"]),
                 tools=len(first.get("tools") or []),
                 chars={"system": sum(len(json.dumps(m.get("content"))) for m in system),
                        "tools": len(json.dumps(first.get("tools") or []))})
        counted = parts(url, first)
        if isinstance(counted["total"], int):
            counted["of_window"] = round(counted["total"] / window, 3)
        h.setdefault("tokens", {})[model] = {"window": window, **counted}
        print(f"{root.name} on {model}: {counted}", flush=True)
    OUT.write_text(json.dumps(out, indent=1))
    return out


def main():
    args = sys.argv[1:]
    if args[:1] == ["capture"]:
        os.umask(0o077)
        PRIVATE.mkdir(mode=0o700, exist_ok=True)
        for name in args[1:] or list(HARNESSES):
            capture(name)
        return
    if args[:1] == ["count"] and len(args) <= 2:
        count(args[1] if len(args) == 2 else f"http://127.0.0.1:{run.PORT}")
        return
    sys.exit(__doc__)


if __name__ == "__main__":
    main()
