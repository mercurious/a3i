#!/usr/bin/env python3
"""a3i's memory worker: turns the transcripts omp saves into memories, with a local model.

omp runs with `mnemopi.llmMode: none`: it still saves each transcript as the conversation goes and
on quit, and calls no model. This service reads those transcripts, asks the model behind the
governor for what is worth keeping, at background priority, and saves that through omp itself.

omp updates itself almost daily, so nothing here runs inside the user's omp or links to its code.
Three things are relied on: the transcript rows (read only), the `llmMode` setting, and the
documented extension call `ctx.memory.save`. `qualify` tries all three on every new omp binary, in a
throwaway home with a stand-in model, before that omp is used. If one has changed, the worker
pauses: omp works as before, its transcripts stay searchable, and work resumes by itself with the
next omp or a3i that fits.

usage: worker.py            run as the service
       worker.py --qualify  only try the installed omp; exit 1 if it does not fit
       worker.py --once     handle what is waiting now, then exit
"""
import fcntl
import http.server
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import urllib.error
import urllib.request

HOME = Path.home()
BANKS = HOME / ".omp/agent/memories/mnemopi/banks"
STATE = Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "a3i/memory.db"
STATUS = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / "a3i-memory.json"
BASE = f"http://127.0.0.1:{int(os.environ.get('A3I_MEMORY_PORT') or 8088)}"
MODEL = os.environ.get("A3I_MEMORY_MODEL") or "Qwen4-35B-A3B-GGUF"
SAVE = Path(__file__).resolve().with_name("save.js")
OVERLAY = "mnemopi:\n  llmMode: none\n  autoRetain: false\n  autoRecall: false\n"

# The model sorts every statement, and only the first four kinds are kept. Asked to leave out
# requests and questions it kept a third of them; asked to name them it does.
KEEP = ("durable_fact", "preference", "standing_rule", "dated_event")
KINDS = KEEP + ("one_off_request", "question_or_idea", "current_status")
PIECE = 4000      # characters of typed text a request
BEFORE = 1200     # characters of the assistant's message before one of the user's
LATER = 12000     # characters of the assistant's later messages, all together, a check reads
SENTENCE = 300    # characters of the user's own sentence a memory carries
ITEMS = 12        # statements a request may return
TRIES = 3         # unusable answers before a transcript is given up

PROMPT = """You read what a user typed to a coding assistant and list what is worth remembering in a different session weeks from now.
The user's messages are in <typed>. An <assistant> before one is what the assistant had just said, shortened. Use it only to work out what the user's words mean and refer to. Agreeing to what the assistant offers to do is a one_off_request, never a standing permission.
Return one item per distinct statement, at most 12, the lasting ones first. Start each with a quote: 3 to 12 words in a row, copied exactly from <typed>, that say it. What cannot be quoted from <typed> is not an item. Then a kind:
- durable_fact: something that stays true: names, ports, paths, devices, how a project works, a measured result, a decision already made and why.
- preference: how the user likes things done in general.
- standing_rule: a rule for every future session. The user must say it holds generally ("always", "never", "from now on", "whenever") or describe a repeated procedure.
- dated_event: something that already happened and matters later.
- one_off_request: anything asked for now: do, run, push, merge, deploy, delete, move, rename, fix, check, write, update, "yes, do that", and any limit or condition that belongs to that one job.
- question_or_idea: a question, a request to confirm something, a guess, a maybe, a possible plan. Never turn a question into a statement that it is so.
- current_status: what is running, broken, finished, or being changed right now, or a bug about to be fixed.
When in doubt between a durable kind and one of the last three, choose one of the last three.
Write each text as one self-contained sentence in the user's language that names the project or thing it is about. Keep exact names, ports, paths and numbers. Do not add anything the user did not say. Skip greetings and acknowledgments. Never repeat an item. If nothing qualifies, return an empty list."""
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "maxItems": ITEMS, "items": {
        "type": "object", "additionalProperties": False, "required": ["quote", "kind", "text"],
        "properties": {"quote": {"type": "string"}, "kind": {"type": "string", "enum": list(KINDS)}, "text": {"type": "string"}}}}},
}

# What the user said can be out of date by the end of the conversation. A verdict on every statement,
# for the reason above, and a quote again: code looks up that the assistant said it, and after the user.
CHECK = """A user made the numbered statements to a coding assistant. <later> holds what the assistant reported after that, in order, shortened. Say for each statement whether a later report shows that it is false or no longer so.
Return one item per statement: its number, a quote and a verdict.
- contradicted: a later report states a result that cannot be true together with the statement, or says that what the statement describes has since changed. The quote is 3 to 15 words in a row, copied exactly from <later>, that say so.
- holds: anything else: the reports confirm the statement, build on it, or do not speak of it. The quote is empty.
A plan, an offer or a suggestion of the assistant's contradicts nothing. Neither does work that is unfinished or failed, unless the statement says it succeeded. What the user likes or wants, and what already happened, is not contradicted by later work. When in doubt, choose holds."""
VERDICTS = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["statement", "quote", "verdict"],
        "properties": {"statement": {"type": "integer"}, "quote": {"type": "string"},
                       "verdict": {"type": "string", "enum": ["contradicted", "holds"]}}}}},
}


class Deferred(Exception):
    """The governor has foreground work, or is not there: later, nothing is wrong."""


class Held(Deferred):
    """The machine runs on battery, or has little charge."""


class Unusable(Exception):
    """The model's answer cannot be used."""


class Changed(Exception):
    """omp no longer does what this worker relies on."""


def say(text):
    # Never the user's words, a project's name or a model's answer: this goes to the journal.
    print(f"a3i memory: {text}", file=sys.stderr, flush=True)


def report(pending, state):
    tmp = STATUS.with_name(f"{STATUS.name}.{os.getpid()}")
    tmp.write_text(json.dumps({"pending": pending, "state": state}))
    tmp.replace(STATUS)


def read_bank(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    return db


def shorten(text, size, start):
    """The first `start` characters of a longer text and its end, `size` in all."""
    return text if len(text) <= size else text[:start] + "\n[…]\n" + text[start + 5 - size:]


def typed(transcript, before=""):
    """The user's own messages of a transcript, each as [what the assistant had just said, message],
    what the assistant said last, and all it said after a message of the user's, each as [how many of
    those came before it, text]. `before` is the last one of the session's transcript before this one."""
    found = re.findall(r"\[role: (user|assistant)\]\n(.*?)\n\[\1:end\]", transcript, re.S)
    if not found and "[role: " not in transcript:
        raise Changed("transcripts have another format")
    messages, later = [], []
    for role, text in found:
        text = text.strip()
        if role == "assistant":
            # What it did is at the start, what it asks at the end.
            before = shorten(text, BEFORE, BEFORE // 3) or before
            if text and messages:
                later.append([len(messages), before])
        elif text:
            messages.append([before, text])
            before = ""
    return messages, before, later


def pieces(messages):
    """Messages packed into requests of PIECE typed characters; a longer one keeps its start and end."""
    out, size = [], PIECE
    for before, text in messages:
        text = shorten(text, PIECE, PIECE * 3 // 4)
        shown = (f"<assistant>\n{before}\n</assistant>\n" if before else "") + f"<typed>\n{text}\n</typed>"
        size += len(text) + 2
        if size <= PIECE:
            out[-1] += "\n\n" + shown
        else:
            out.append(shown)
            size = len(text)
    return out


def words(text):
    return " ".join(re.findall(r"\w+", text.lower()))


def own(items, text):
    """The items whose quote the user did type. Told to leave out what only the assistant had said,
    the model kept it as the user's; a quote can be looked up."""
    mine = [f" {words(part)} " for part in re.findall(r"<typed>\n(.*?)\n</typed>", text, re.S)]
    return [item for item in items if words(item["quote"]) and any(f" {words(item['quote'])} " in part for part in mine)]


def sourced(text, quote, messages):
    """A statement with the user's sentence its quote is from. The model's wording can lose the name of
    what it is about, and a memory without the words a later search uses is not found."""
    mine = f" {words(quote)} "
    # The last time it was said, as in `contradicted`. A quote that runs over two sentences stands for itself.
    for _, message in reversed(messages):
        for part in re.split(r"(?<=[.!?;])\s+|\n+", message):
            part = textwrap.shorten(part, SENTENCE, placeholder=" […]")
            if mine in f" {words(part)} ":
                return f'{text} The user typed: "{part}"'
    return f'{text} The user typed: "{" ".join(quote.split())}"'


def ask(prompt, schema, text, tries):
    """The items the model answers with."""
    body = {
        # Another try at temperature 0 would be the same answer.
        "model": MODEL, "temperature": 0.3 * tries, "max_tokens": 3072, "reasoning_effort": "low",
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "memory", "strict": True, "schema": schema}},
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": text}],
    }
    request = urllib.request.Request(f"{BASE}/v1/chat/completions", json.dumps(body).encode(),
                                     {"Content-Type": "application/json", "X-A3I-Priority": "background"})
    try:
        # A governor from before background admission would let this take the slot of a conversation.
        with urllib.request.urlopen(f"{BASE}/a3i/status", timeout=5) as answer:
            if json.load(answer).get("background_supported") is not True:
                raise Deferred("the governor has no background admission")
        with urllib.request.urlopen(request, timeout=600) as answer:
            choice = json.load(answer)["choices"][0]
    except urllib.error.HTTPError as e:
        if e.code == 429 and b'"held":"' in e.read():
            raise Held("power") from None
        if e.code in (429, 502, 503):
            raise Deferred(f"HTTP {e.code}") from None
        raise Unusable(f"HTTP {e.code}") from None
    except OSError as e:
        raise Deferred(type(e).__name__) from None
    except (ValueError, LookupError):
        raise Unusable("no completion in the answer") from None
    try:
        if choice["finish_reason"] != "stop":
            raise Unusable(f"answer ended by {choice['finish_reason']}")
        return json.loads(choice["message"]["content"])["items"]
    except (ValueError, LookupError, TypeError):
        raise Unusable("answer does not fit the schema") from None


def extract(piece, tries):
    """The statements worth keeping in one piece of a conversation, each as [quote, text]."""
    return [[item["quote"], item["text"].strip()] for item in own(ask(PROMPT, SCHEMA, piece, tries), piece)
            if item["kind"] in KEEP and item["text"].strip()]


def contradicted(kept, messages, later, tries):
    """The texts among `kept` that the assistant found to be otherwise after the user had said them."""
    said = [f" {words(text)} " for _, text in messages]
    # A statement the user made twice counts from the last time.
    since = [max((n for n, text in enumerate(said, 1) if f" {words(quote)} " in text), default=len(said))
             for quote, _ in kept]
    later = [[n, text] for n, text in later if n >= min(since, default=len(said) + 1)]
    if not later:
        return set()
    size = min(BEFORE, LATER // len(later))
    later = [[n, shorten(text, size, size // 3)] for n, text in later]
    asked = "\n".join(f"{n}. {text}" for n, (_, text) in enumerate(kept, 1)) \
        + "\n\n<later>\n" + "\n\n".join(text for _, text in later) + "\n</later>"
    wrong = set()
    for item in ask(CHECK, VERDICTS, asked, tries):
        quote, at = words(item["quote"]), item["statement"] - 1
        if item["verdict"] == "contradicted" and quote.count(" ") >= 2 and 0 <= at < len(kept) \
                and any(n >= since[at] and f" {quote} " in f" {words(text)} " for n, text in later):
            wrong.add(kept[at][1])
    return wrong


def omp_binary():
    path = os.environ.get("A3I_OMP") or shutil.which("omp", path=f"{HOME}/.local/bin:{os.environ.get('PATH', '')}")
    if not path:
        raise Changed("no omp found")
    return Path(path).resolve()


def run_omp(omp, args, cwd, env):
    try:
        done = subprocess.run([omp, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise Changed("omp did not finish") from None
    return done.stdout


def save(omp, texts, cwd, env=None):
    """Saves the texts as memories of the project in `cwd` and returns their ids."""
    with tempfile.TemporaryDirectory(prefix="a3i-memory.") as tmp:
        items, overlay = Path(tmp) / "items.json", Path(tmp) / "overlay.yml"
        items.write_text(json.dumps(texts))
        overlay.write_text(OVERLAY)
        out = run_omp(omp, ["-p", "--no-session", "--no-extensions", "-e", SAVE, "--config", overlay,
                            "--no-lsp", "--no-skills", "--no-rules", "--no-title", "/a3i-save"],
                      cwd, {**(env or os.environ), "A3I_MEMORY_ITEMS": str(items)})
    for line in out.splitlines():
        if line.startswith("A3I_SAVED "):
            ids = json.loads(line[len("A3I_SAVED "):])
            if len(ids) == len(texts) and all(ids):
                return ids
    raise Changed("omp did not save the memories")


class StandIn(http.server.BaseHTTPRequestHandler):
    """A model that answers "Noted." and counts what it is asked."""
    asked = 0

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.answer("application/json", json.dumps({"object": "list", "data": [{"id": "stand-in", "object": "model"}]}))

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        StandIn.asked += 1
        chunks = ({"delta": {"role": "assistant", "content": "Noted."}, "finish_reason": None},
                  {"delta": {}, "finish_reason": "stop"})
        self.answer("text/event-stream", "".join("data: " + json.dumps({
            "id": "x", "object": "chat.completion.chunk", "model": "stand-in",
            "choices": [{"index": 0, **chunk}]}) + "\n\n" for chunk in chunks) + "data: [DONE]\n\n")

    def answer(self, kind, text):
        data = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def qualify(omp):
    """Tries the whole path on this omp, in a home of its own. Raises Changed at what differs."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), StandIn)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with tempfile.TemporaryDirectory(prefix="a3i-memory.") as tmp:
            home, project, run = Path(tmp) / "home", Path(tmp) / "project", Path(tmp) / "run"
            agent = home / ".omp/agent"
            for path in (agent, project, run):
                path.mkdir(parents=True, mode=0o700)
            (agent / "models.yml").write_text(
                f"providers:\n  a3i:\n    baseUrl: http://127.0.0.1:{server.server_port}/v1\n"
                "    api: openai-completions\n    auth: none\n    models:\n      - id: stand-in\n"
                "        name: stand-in\n        contextWindow: 32000\n        maxTokens: 1000\n")
            (agent / "config.yml").write_text(
                "modelRoles:\n  default: a3i/stand-in\n  smol: a3i/stand-in\n  memory: a3i/stand-in\n"
                "memory:\n  backend: mnemopi\nmnemopi:\n  noEmbeddings: true\n  llmMode: none\n")
            env = {"PATH": os.environ.get("PATH", ""), "TERM": "dumb", "HOME": str(home),
                   "PI_CODING_AGENT_DIR": str(agent), "XDG_RUNTIME_DIR": str(run)}
            run_omp(omp, ["-p", "The Windlass staging server listens on TCP port 7283."], project, env)
            banks = list(agent.glob("memories/mnemopi/banks/*/mnemopi.db"))
            if len(banks) != 1:
                raise Changed("omp keeps its memories elsewhere")
            rows = list(transcripts(banks[0]))
            if len(rows) != 1 or typed(rows[0]["content"]) != (
                    [["", "The Windlass staging server listens on TCP port 7283."]], "Noted.", [[1, "Noted."]]) \
                    or Path(rows[0]["cwd"] or "") != project:
                raise Changed("omp does not save transcripts on exit as before")
            asked = StandIn.asked
            text = "Windlass staging uses TCP port 7283."
            ids = save(omp, [text], project, env)
            if StandIn.asked != asked:
                raise Changed("saving a memory now calls a model")
            if saved(banks[0], ids) != [text] or len(list(transcripts(banks[0]))) != 1:
                raise Changed("saved memories do not arrive where they are read")
    finally:
        server.shutdown()
        server.server_close()


def transcripts(path, since=""):
    db = read_bank(path)
    try:
        yield from db.execute("""SELECT id, content, timestamp, json_extract(metadata_json, '$.cwd') AS cwd,
                json_extract(metadata_json, '$.session_id') AS session FROM working_memory
            WHERE source = 'coding-agent-transcript' AND superseded_by IS NULL AND timestamp > ?
              AND json_extract(metadata_json, '$.a3iReceipt') IS NULL
            ORDER BY timestamp""", (since,))
    finally:
        db.close()


def saved(path, ids):
    db = read_bank(path)
    try:
        found = dict(db.execute(f"SELECT id, content FROM working_memory WHERE id IN ({','.join('?' * len(ids))})", ids))
        return [found.get(i) for i in ids]
    finally:
        db.close()


class Worker:
    def __init__(self):
        STATE.parent.mkdir(parents=True, exist_ok=True)
        self.lock = open(STATE.with_suffix(".lock"), "w")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("a3i memory: another worker is running")
        self.db = sqlite3.connect(STATE, isolation_level=None)
        STATE.chmod(0o600)
        # Which transcripts are done, by bank and row, answers not saved yet, and a copy of what
        # was typed, and what it answered, while a job has to wait: omp deletes some transcripts once they are a day old.
        # Answer and copy go when the job ends.
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS jobs (bank TEXT, row TEXT, copy TEXT, answer TEXT, tries INTEGER DEFAULT 0,
                outcome TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY (bank, row));""")
        # What was saved before the worker's first start stays as it is.
        self.db.execute("INSERT OR IGNORE INTO meta VALUES ('since', strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))")

    def meta(self, key, value=None):
        if value is not None:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, value))
        found = self.db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return found and found[0]

    def waiting(self):
        """The transcripts not done yet, as (bank's file, job), kept copies of deleted ones first."""
        done = set(self.db.execute("SELECT bank, row FROM jobs WHERE outcome IS NOT NULL"))
        copies = {(bank, row): json.loads(copy) for bank, row, copy in
                  self.db.execute("SELECT bank, row, copy FROM jobs WHERE copy IS NOT NULL")}
        jobs = []
        for path in sorted(BANKS.glob("*/mnemopi.db")):
            said = {}       # by session: omp saves one in several transcripts
            try:
                for row in transcripts(path, self.meta("since")):
                    where = (path.parent.name, row["id"])
                    copies.pop(where, None)
                    messages, last, later = typed(row["content"], said.get(row["session"], ""))
                    if row["session"]:
                        said[row["session"]] = last
                    if where not in done:
                        jobs.append((path, {"id": row["id"], "cwd": row["cwd"], "at": row["timestamp"],
                                            "typed": messages, "later": later}))
            except sqlite3.OperationalError as e:
                # A bank being created or busy is read next time; one without these columns is not.
                if "no such" in str(e) and path.stat().st_size > 0:
                    raise Changed("the memory database has another layout") from None
                copies = {where: job for where, job in copies.items() if where[0] != path.parent.name}
        day_ago = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - 86400))
        for (bank, row), job in copies.items():
            # A copy from before the assistant's side was read has the messages alone.
            job["typed"] = [m if isinstance(m, list) else ["", m] for m in job["typed"]]
            job.setdefault("later", [])
            path = BANKS / bank / "mnemopi.db"
            # Gone within a day, or with its whole bank, it was the user who deleted it.
            if job["at"] < day_ago and path.exists():
                jobs.insert(0, (path, job))
            else:
                self.db.execute("DELETE FROM jobs WHERE bank = ? AND row = ?", (bank, row))
        return jobs

    def keep(self, jobs):
        """Copies what waits, so that omp deleting an old transcript costs no memory."""
        for path, job in jobs:
            self.db.execute("""INSERT INTO jobs (bank, row, copy) VALUES (?, ?, ?)
                ON CONFLICT (bank, row) DO UPDATE SET copy = excluded.copy""", (path.parent.name, job["id"], json.dumps(job)))

    def fits(self, omp):
        """Tries an omp once, and again only when the binary or this worker is another."""
        stat, own = omp.stat(), Path(__file__).stat()
        key = f"{omp} {stat.st_size} {stat.st_mtime_ns} {own.st_mtime_ns} {SAVE.stat().st_mtime_ns}"
        if self.meta("omp") != key:
            try:
                qualify(omp)
                verdict = ""
                say(f"omp {omp.name} fits")
            except Changed as e:
                verdict = str(e)
            self.meta("verdict", verdict)
            self.meta("omp", key)
        if self.meta("verdict"):
            raise Changed(self.meta("verdict"))

    def handle(self, path, job, omp):
        where = (path.parent.name, job["id"])
        self.db.execute("INSERT OR IGNORE INTO jobs (bank, row) VALUES (?, ?)", where)
        answer, tries = self.db.execute("SELECT answer, tries FROM jobs WHERE bank = ? AND row = ?", where).fetchone()

        def finish(outcome):
            self.db.execute("""UPDATE jobs SET answer = NULL, copy = NULL, outcome = ?, at = CURRENT_TIMESTAMP
                WHERE bank = ? AND row = ?""", (outcome, *where))

        if not job["cwd"] or not Path(job["cwd"]).is_dir():
            return finish("project gone")
        # One list a piece, each kept as it comes: a job held or stopped halfway asks for the rest
        # only. Saving a text twice leaves one memory.
        answer = json.loads(answer or "[]")
        if any(isinstance(item, str) for part in answer for item in part):
            answer = []     # from before the quotes were kept
        try:
            for piece in pieces(job["typed"])[len(answer):]:
                answer.append(extract(piece, tries))
                self.db.execute("UPDATE jobs SET answer = ? WHERE bank = ? AND row = ?", (json.dumps(answer), *where))
            kept = [item for part in answer for item in part]
            wrong = contradicted(kept, job["typed"], job["later"], tries)
        except Unusable as e:
            self.db.execute("UPDATE jobs SET tries = tries + 1 WHERE bank = ? AND row = ?", where)
            say(f"{e}, try {tries + 1} of {TRIES}")
            if tries + 1 >= TRIES:
                finish("given up")
            return None
        quotes = {}
        for quote, text in kept:
            if text not in wrong:
                quotes.setdefault(text, quote)
        texts = [sourced(text, quote, job["typed"]) for text, quote in quotes.items()]
        if texts:
            # omp may have replaced itself while the model was at work.
            if omp_binary() != omp:
                return None
            ids = save(omp, texts, job["cwd"])
            # omp names a bank by the folder's real path: behind a link left where a renamed project
            # was, the memories belong in the bank of its new name.
            moved = Path(job["cwd"]).resolve() != Path(job["cwd"])
            banks = BANKS.glob("*/mnemopi.db") if moved else [path]
            if not any(saved(bank, ids) == texts for bank in banks):
                raise Changed("memories arrived in another bank")
        return finish(f"saved {len(texts)}" + (f", {len(wrong)} contradicted" if wrong else ""))

    def step(self):
        """One transcript at most. Returns the seconds to wait before the next."""
        jobs = []
        try:
            jobs = self.waiting()
            if not jobs:
                report(0, "idle")
                return 60
            omp = omp_binary()
            self.fits(omp)
            report(len(jobs), "running")
            beat = threading.Event()
            threading.Thread(target=self.heartbeat, args=(beat, len(jobs)), daemon=True).start()
            try:
                self.handle(*jobs[0], omp)
            finally:
                beat.set()
            self.meta("said", "")
            return 1
        except Deferred as e:
            self.keep(jobs)
            report(len(jobs), "held" if isinstance(e, Held) else "waiting")
            return 15
        except Changed as e:
            self.keep(jobs)
            if self.meta("said") != str(e):
                say(f"paused: {e}")
                self.meta("said", str(e))
            report(max(1, len(jobs)), "paused")
            return 60

    @staticmethod
    def heartbeat(done, pending):
        # The governor takes a report older than two minutes for a stopped worker's.
        while not done.wait(30):
            report(pending, "running")


def main():
    if sys.argv[1:] == ["--qualify"]:
        try:
            omp = omp_binary()
            qualify(omp)
        except Changed as e:
            sys.exit(f"a3i memory: {e}")
        print(f"omp {omp.name} fits")
        return
    if sys.argv[1:] not in ([], ["--once"]):
        sys.exit(__doc__)
    worker, own = Worker(), Path(__file__).stat().st_mtime_ns
    while True:
        delay = worker.step()
        if sys.argv[1:] and delay != 1:
            return
        time.sleep(delay)
        if Path(__file__).stat().st_mtime_ns != own:
            say("updated: starting again")      # systemd does, with the new release
            return


if __name__ == "__main__":
    main()
