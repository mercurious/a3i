#!/usr/bin/env python3
"""Per-op profile: every op of the parity models' graphs, timed alone on this boot's GPU backend.

    perop.py export [small|mid|qwen4 ...]   Asahi: perop/<model>.ops from the model files
    perop.py [small|mid|qwen4 ...]          this boot: results/perop/asahi.json or macos.json
    perop.py table                          both boots side by side: results/perop/table.md

parity.py (DOSSIER.md section 4.15) measured how much faster llama.cpp is on Metal than on Vulkan.
This says in which ops. `export` lists the unique ops of a model's two graphs with the number of
nodes each stands for: the prompt graph (a batch of 512 tokens, one output) and the generation graph
(one token). The lists are committed, so both boots time the same ops. The profile hands a list to
`test-backend-ops perf --test-file`, which runs each op on its own for at least a second on random
data, and keeps the time per run. The table multiplies by the node counts, sums a batch and a token,
and sets the sums beside the speeds parity.py measured.

    asahi  ../build-stock: llama.cpp b13019 on Vulkan, unpatched, default queue (Vulkan0)
    macos  ../build-metal: llama.cpp b13019 on Metal (MTL0)

Attention is as long as the context. The prompt graph is exported at the mean context of the parity
prompt's batches, the generation graph at the context halfway through the answer.

What the sums leave out: ops the backend does not support (they run on the CPU; listed), the work
between ops (graph setup, readback, sampling), and what a backend gains by fusing neighbouring ops.
FLASH_ATTN_EXT is timed with test-backend-ops's random mask, not a causal one.

No pass bar. Stop a3i-llama, Ollama and Unsloth Studio first.
"""
import collections
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
import tempfile

import gate1
import parity
import run

SIDE = parity.SIDE
OPS = run.LAB / "perop"
RES = run.LAB / "results/perop"
PARITY_RES = run.LAB / "results/parity"
BIN = run.LAB.parent / ("build-metal" if SIDE == "macos" else "build-stock") / "bin"
BACKEND = {"asahi": "Vulkan0", "macos": "MTL0"}
PARITY_ROW = {"asahi": "stock", "macos": "metal"}
UBATCH = 512  # llama-server's default, which parity.py's servers ran with
PHASES = [("prompt", "prefill", f"a batch of {UBATCH} tokens"), ("generation", "decode", "a token")]
SPLIT_BY_TYPE = {"MUL_MAT", "MUL_MAT_ID", "GET_ROWS"}  # ops whose cost depends on the weights' type
MAX_SOURCE_BYTES = 4 << 30  # Qwen4's n-gram table: on the CPU in every parity row (-ot), not timed here
ANSI = re.compile(r"\x1b\[[0-9;]*m")
RESULT = re.compile(r"^  (\w+)\((.*)\): +(?:not supported|(\d+) runs - +([\d.]+) us/run)")

run.RES = RES


def pad(n, to=256):
    return -(-n // to) * to


def contexts(model_key):
    """(prompt, generation) context lengths to export at. llama.cpp pads the cells in use to 256."""
    prompt_n = json.loads((PARITY_RES / "asahi.json").read_text())["prompt_n"][model_key]
    batches = [(min(prompt_n, end) - (end - UBATCH), pad(min(prompt_n, end)))
               for end in range(UBATCH, prompt_n + UBATCH, UBATCH)]
    mean = sum(tokens * n_kv for tokens, n_kv in batches) / prompt_n
    return pad(round(mean)), pad(prompt_n + gate1.DECODE_TOKENS[model_key] // 2)


def parse(line):
    """One line of an .ops file -> (what test-backend-ops reads, node name, prompt nodes, generation nodes)."""
    t = line.split()
    i = 7 + int(t[6])            # op, type, ne[4], n op_params, op_params
    i += 1 + 9 * int(t[i])       # n sources, then type, ne[4], nb[4] each
    return " ".join(t[:i]), "_".join(t[i:-2]), int(t[-2]), int(t[-1])


def untimed(spec):
    """Why test-backend-ops does not get this op, or None."""
    t = spec.split()
    if "0" in t[2:6]:
        return "an empty tensor"  # a copy of no elements, which it cannot allocate
    i = 7 + int(t[6])
    # nb[3] * ne[3]: the size of a contiguous source
    if any(int(t[j + 4]) * int(t[j + 8]) > MAX_SOURCE_BYTES for j in range(i + 1, i + 1 + 9 * int(t[i]), 9)):
        return f"a source over {MAX_SOURCE_BYTES >> 30} GiB"
    return None


def export(model_key):
    exporter = BIN / "test-export-graph-ops"
    if SIDE != "asahi" or not exporter.exists():
        sys.exit(f"perop.py: export runs under Asahi and needs {exporter} (README.md, Build)")
    ops = collections.OrderedDict()
    for graph, n_ctx in enumerate(contexts(model_key)):
        with tempfile.NamedTemporaryFile("r", suffix=".ops") as f:
            argv = [str(exporter), "-m", str(run.MODELS[model_key]), "-c", str(n_ctx), "-ub", str(UBATCH),
                    "-fa", "on", "-o", f.name]
            done = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            if done.returncode:
                sys.exit(f"perop.py: {' '.join(argv)}:\n{done.stdout[-2000:]}")
            for line in f.read().splitlines():
                spec, name, *counts = parse(line)
                if counts[graph]:
                    ops.setdefault(spec, [name, 0, 0])[1 + graph] += counts[graph]
    OPS.mkdir(exist_ok=True)
    path = OPS / f"{model_key}.ops"
    path.write_text("".join(f"{spec} {name or '-'} {pp} {tg}\n" for spec, (name, pp, tg) in ops.items()))
    n_kv = contexts(model_key)
    print(f"{path.name}: {len(ops)} ops, {sum(v[1] for v in ops.values())} prompt nodes at context {n_kv[0]}, "
          f"{sum(v[2] for v in ops.values())} generation nodes at context {n_kv[1]}", flush=True)


def machine():
    out = {"test_backend_ops": str(BIN / "test-backend-ops"),
           "llama_cpp_commit": parity.output(["git", "-C", str(run.LAB.parent / ("build-src" if SIDE == "macos"
                                              else "build-stock-src")), "log", "-1", "--format=%h %D"])}
    if SIDE == "asahi":
        summary = parity.output(["vulkaninfo", "--summary"])
        out.update(kernel=parity.output(["uname", "-r"]),
                   preemption=parity.PREEMPTION in open("/proc/cmdline").read(),
                   mesa=next((line.split("=", 1)[1].strip() for line in summary.splitlines()
                              if "driverInfo" in line), None))
    else:
        power = re.search(r"'([^']*)'", parity.output(["pmset", "-g", "batt"]))
        out.update(os=parity.output(["sw_vers", "-productVersion"]),
                   hw_model=parity.output(["sysctl", "-n", "hw.model"]),
                   power=power[1] if power else None,
                   load_average=round(os.getloadavg()[0], 2))
    return out


def profile(model_key):
    path = OPS / f"{model_key}.ops"
    if not path.exists():
        sys.exit(f"perop.py: {path}: missing; perop.py export {model_key} under Asahi writes it")
    text = path.read_text()
    ops = [parse(line) for line in text.splitlines()]
    timed = [op for op in ops if not untimed(op[0])]
    log = RES / f"{SIDE}-{model_key}.log"
    with tempfile.NamedTemporaryFile("w", suffix=".ops") as f:
        f.write("".join(f"{spec} {name}\n" for spec, name, _, _ in timed))
        f.flush()
        argv = [str(BIN / "test-backend-ops"), "perf", "-b", BACKEND[SIDE], "--test-file", f.name]
        with open(log, "w") as out:
            code = subprocess.run(argv, stdout=out, stderr=subprocess.STDOUT, timeout=7200).returncode
    lines = ANSI.sub("", log.read_text()).splitlines()
    results = [m for m in map(RESULT.match, lines) if m]
    if code or len(results) != len(timed):
        sys.exit(f"perop.py: {model_key}: exit {code}, {len(results)} results for {len(timed)} ops; see {log}")
    by_spec = {op[0]: m for op, m in zip(timed, results)}
    rows = []
    for spec, name, pp, tg in ops:
        m = by_spec.get(spec)
        row = {"name": name, "prompt_nodes": pp, "generation_nodes": tg}
        if m:
            row.update(op=m[1], params=m[2], us=float(m[4]) if m[4] else None, runs=int(m[3]) if m[3] else None)
        else:
            row.update(spec=spec, us=None, runs=None, skipped=untimed(spec))
        rows.append(row)
    device = next((line.split(":", 1)[1].strip() for line in lines if "Device description" in line), None)
    n_kv = contexts(model_key)
    return {"ops_sha256": hashlib.sha256(text.encode()).hexdigest(), "device": device,
            "context": {"prompt": n_kv[0], "generation": n_kv[1]}, "rows": rows}


# ---------------------------------------------------------------- table

def group(row):
    src = re.search(r"sources=(\w+)\[", row["params"])
    return f"{row['op']} {src[1]}" if row["op"] in SPLIT_BY_TYPE and src else row["op"]


def sums(rows, nodes):
    """{group: [nodes, ms]} of the timed ops, and {reason: nodes} of the others."""
    timed, rest = {}, collections.Counter()
    for row in rows:
        if not row[nodes]:
            continue
        if row["us"] is None:
            rest[f"{group(row)}: not supported, runs on the CPU" if "op" in row else f"not timed: {row['skipped']}"] \
                += row[nodes]
        else:
            g = timed.setdefault(group(row), [0, 0.0])
            g[0] += row[nodes]
            g[1] += row[nodes] * row["us"] / 1000
    return timed, rest


def measured(side, model_key, phase):
    path = PARITY_RES / f"{side}.json"
    if not path.exists():
        return None
    rounds = json.loads(path.read_text())["models"].get(model_key, {}).get("clean", {}).get(PARITY_ROW[side])
    return statistics.median(r[phase]["tok_s"] for r in rounds) if rounds else None


def ms(v):
    return "–" if v is None else f"{v:.1f}" if v >= 0.95 else f"{v:.2f}"


def table():
    sides = {side: json.loads((RES / f"{side}.json").read_text())
             for side in BACKEND if (RES / f"{side}.json").exists()}
    if not sides:
        sys.exit("perop.py: no results/perop/asahi.json or macos.json yet")
    lines = []
    for model_key in parity.FILES:
        models = {side: d["models"][model_key] for side, d in sides.items() if model_key in d["models"]}
        if len({m["ops_sha256"] for m in models.values()}) > 1:
            sys.exit(f"perop.py: {model_key}: the boots timed different perop/{model_key}.ops")
        for title, phase, unit in PHASES if models else []:
            per = {side: sums(m["rows"], f"{title}_nodes") for side, m in models.items()}
            total = {side: sum(v[1] for v in timed.values()) for side, (timed, _) in per.items()}
            pair = len(per) == 2
            n_kv = next(iter(models.values()))["context"][title]
            lines += [f"{model_key}, {title}: {unit} at a context of {n_kv}", "",
                      "| Op | Nodes | " + " | ".join(f"{BACKEND[s]} ms" for s in per)
                      + (" | Vulkan / Metal | Share of the difference |" if pair else " |"),
                      "|---|---|" + "---|" * (len(per) + 2 * pair)]
            names = sorted({g for timed, _ in per.values() for g in timed},
                           key=lambda g: -max(per[s][0].get(g, [0, 0])[1] for s in per))
            small = [g for g in names if all(per[s][0].get(g, [0, 0])[1] < 0.01 * total[s] for s in per)]

            def line(label, groups):
                """A row for the sum of `groups`; a side that timed none of them shows a dash."""
                got = [[per[s][0][g] for g in groups if g in per[s][0]] for s in per]
                values = [sum(v[1] for v in side) if side else None for side in got]
                cells = ["–" if v is None else f"{ms(v)} ({100 * v / total[s]:.0f}%)" for s, v in zip(per, values)]
                if pair:
                    a, b = values
                    known = a is not None and b is not None
                    cells += [f"{a / b:.1f}" if known and b else "–",
                              f"{100 * (a - b) / (total['asahi'] - total['macos']):.0f}%" if known else "–"]
                return f"| {label} | {max(sum(v[0] for v in side) for side in got)} | " + " | ".join(cells) + " |"

            lines += [line(g, [g]) for g in names if g not in small]
            if small:
                lines.append(line(f"{len(small)} others under 1%", small))
            lines.append(line("**Sum**", names))
            tokens = UBATCH if title == "prompt" else 1
            tail = " | | |" if pair else " |"
            lines.append("| Sum as t/s | | " + " | ".join(f"{tokens * 1000 / total[s]:.1f}" for s in per) + tail)
            got = [measured(s, model_key, phase) for s in per]
            lines.append("| Measured t/s (parity.py) | | " + " | ".join("–" if v is None else f"{v:.1f}" for v in got)
                         + tail)
            for s, (_, rest) in per.items():
                for reason, n in rest.items():
                    lines.append(f"| {BACKEND[s]}, {reason} | {n} | " + " | ".join("–" for _ in per) + tail)
            lines.append("")
    lines += ["ms: an op's time per run alone on the backend, times the nodes of that op in the graph; the share of "
              "the column's sum in brackets. Sum as t/s: the tokens of the graph over the sum. Measured: parity.py's "
              "clean desktop, median of three rounds, stock and metal rows. Share of the difference: of Vulkan's "
              "sum minus Metal's."]
    text = "\n".join(lines) + "\n"
    (RES / "table.md").write_text(text)
    print(text, end="")


def main():
    args = sys.argv[1:]
    if args == ["table"]:
        table()
        return
    exporting = args[:1] == ["export"]
    models = args[exporting:] or list(parity.FILES)
    unknown = [m for m in models if m not in parity.FILES]
    if unknown:
        sys.exit(f"perop.py: unknown model {', '.join(unknown)}; one of {', '.join(parity.FILES)}")
    if exporting:
        for model_key in models:
            export(model_key)
        return
    if not (BIN / "test-backend-ops").exists():
        sys.exit(f"perop.py: {BIN / 'test-backend-ops'}: missing (README.md, Build)")
    RES.mkdir(parents=True, exist_ok=True)
    path = RES / f"{SIDE}.json"
    out = json.loads(path.read_text()) if path.exists() else {"models": {}}
    out.update(side=SIDE, backend=BACKEND[SIDE], machine=machine(), ubatch=UBATCH)
    for model_key in models:
        print(f"{model_key}: {OPS / (model_key + '.ops')} on {BACKEND[SIDE]}", flush=True)
        out["models"][model_key] = profile(model_key)
        run.save(SIDE, out)
        for title, _, _ in PHASES:
            timed, rest = sums(out["models"][model_key]["rows"], f"{title}_nodes")
            print(f"  {title}: {sum(v[1] for v in timed.values()):.1f} ms in {sum(v[0] for v in timed.values())} nodes"
                  + (f", {sum(rest.values())} nodes not timed" if rest else ""), flush=True)


if __name__ == "__main__":
    main()
