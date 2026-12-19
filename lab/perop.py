#!/usr/bin/env python3
"""Per-op profile: every op of the parity models' graphs, timed alone on this boot's GPU backend.

    perop.py export [small|mid|qwen4 ...]   Asahi: perop/<model>.ops from the model files
    perop.py [small|mid|qwen4 ...]          this boot: results/perop/asahi.json or macos.json
    perop.py depth [small|mid|qwen4 ...]    attention alone with a longer cache: results/perop/depth-<column>.json
    perop.py table                          the columns side by side: results/perop/table.md, and depth.md
    perop.py export qwen38 | qwen38 | table qwen38    separate B7 profile in results/perop/qwen38/
    perop.py placement qwen38              Asahi: executed splits for 512 in, two sampled tokens

parity.py (DOSSIER.md section 4.15) measured how much faster llama.cpp is on Metal than on Vulkan.
This says in which ops. `export` lists the unique ops of a model's two graphs with the number of
nodes each stands for: the prompt graph (a batch of 512 tokens, one output) and the generation graph
(one token). The lists are committed, so both boots time the same ops. The profile hands a list to
`test-backend-ops perf --test-file`, which runs each op on its own for at least a second on random
data, and keeps the time per run. The table multiplies by the node counts, sums a batch and a token,
and sets the sums beside the speeds parity.py measured.

    asahi      ../build-stock: llama.cpp b13019 on Vulkan, unpatched, default queue (Vulkan0)
    macos      ../build-metal: llama.cpp b13019 on Metal (MTL0)
    macos-mvk  ../build-mvk: the Vulkan backend of b13019 on MoltenVK (Vulkan0), with PEROP_BACKEND=mvk
               under macOS: Asahi's shaders through SPIRV-Cross, Apple's compiler and Apple's driver
    macos-kk   the same build on KosmicKrisp, Mesa's Vulkan driver for Metal (Homebrew's mesa), with
               PEROP_BACKEND=kk: Mesa's front end, as under Asahi, with Apple's back end

`depth` takes the FLASH_ATTN_EXT lines of the same lists and times them with DEPTHS cells of cache
in place of the exported context, so with K, V and the mask that long. Lines with a shorter cache
than their graph's context are a model's windowed layers, and stay as they are.

Attention is as long as the context. The prompt graph is exported at the mean context of the parity
prompt's batches, the generation graph at the context halfway through the answer.

What the sums leave out: ops the backend does not support (they run on the CPU; listed), the work
between ops (graph setup, readback, sampling), and what a backend gains by fusing neighbouring ops.
FLASH_ATTN_EXT is timed with test-backend-ops's random mask, not a causal one.

B7, qwen38 only: §4.57's all-GPU request, not the hybrid or 512-output rows.
Use ./b7-server on Fedora: CPU check before timing, LOW queue, 8 ms on heavy
graphs, at most 32 repeats per graph. Keep the governor up and the dashboards
open, unload the router's model first. No pass bar.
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

import b7_profile
import bench
import gate1
import parity
import run

SIDE = parity.SIDE
VULKAN = os.environ.get("PEROP_BACKEND")  # under macOS: the Vulkan driver in place of Metal
if VULKAN and (VULKAN not in ("mvk", "kk") or SIDE != "macos"):
    sys.exit("perop.py: PEROP_BACKEND is mvk or kk, under macOS, or unset")
KEY = f"macos-{VULKAN}" if VULKAN else SIDE  # the column this run fills
# Homebrew's drivers. The loader's first device is whichever it lists first, and that changed from
# MoltenVK to KosmicKrisp the moment mesa was installed, so the driver is always named.
ICD = {"mvk": "/opt/homebrew/etc/vulkan/icd.d/MoltenVK_icd.json",
       "kk": "/opt/homebrew/share/vulkan/icd.d/kosmickrisp_mesa_icd.aarch64.json"}
if VULKAN:
    os.environ["VK_DRIVER_FILES"] = ICD[VULKAN]
OPS = run.LAB / "perop"
RES = run.LAB / "results/perop"
PARITY_RES = run.LAB / "results/parity"
METAL_RES = run.LAB / "results/metal"
BUILD = {"asahi": "build-stock", "macos": "build-metal", "macos-mvk": "build-mvk", "macos-kk": "build-mvk"}
SOURCE = {"asahi": "build-stock-src", "macos": "build-src", "macos-mvk": "build-mvk-src", "macos-kk": "build-mvk-src"}
BIN = run.LAB.parent / BUILD[KEY] / "bin"
BACKEND = {"asahi": "Vulkan0", "macos": "MTL0", "macos-mvk": "Vulkan0", "macos-kk": "Vulkan0"}
LABEL = {"asahi": "Vulkan0", "macos": "MTL0", "macos-mvk": "MoltenVK", "macos-kk": "KosmicKrisp"}
PARITY_ROW = {"asahi": "stock", "macos": "metal"}
# (column, column, heading) of the ratios the table shows where it has both
RATIOS = [("asahi", "macos", "Vulkan / Metal"), ("macos-mvk", "macos", "MoltenVK / Metal"),
          ("macos-kk", "macos", "KosmicKrisp / Metal"), ("asahi", "macos-mvk", "Vulkan / MoltenVK"),
          ("asahi", "macos-kk", "Vulkan / KosmicKrisp")]
DEPTHS = [8192, 16384, 32768, 65536]  # cells of cache
UBATCH = 512  # llama-server's default, which parity.py's servers ran with
PHASES = [("prompt", "prefill", f"a batch of {UBATCH} tokens"), ("generation", "decode", "a token")]
SPLIT_BY_TYPE = {"MUL_MAT", "MUL_MAT_ID", "GET_ROWS"}  # ops whose cost depends on the weights' type
MAX_SOURCE_BYTES = 4 << 30  # Qwen4's n-gram table: on the CPU in every parity row (-ot), not timed here
ANSI = re.compile(r"\x1b\[[0-9;]*m")
RESULT = re.compile(r"^  (\w+)\((.*)\): +(?:not supported|(\d+) runs - +([\d.]+) us/run)")

run.RES = RES


def pad(n, to=256):
    return -(-n // to) * to


def directory(model_key):
    """Extra models do not change the parity files or the set read by old sweeps."""
    return RES / model_key if model_key in parity.EXTRA else RES


def qwen38_rounds(side):
    if side == "asahi":
        path = bench.RES / "tune-qwen38.json"
        return json.loads(path.read_text())["gpu8k"]["blocks"]["clean"]
    if side == "macos":
        path = METAL_RES / "qwen38.json"
        return json.loads(path.read_text())["models"]["qwen38"]["metal"]["rounds"]
    return []


def contexts(model_key):
    """(prompt, generation) context lengths to export at. llama.cpp pads the cells in use to 256."""
    if model_key == "qwen38":
        (prompt_n, answer_n), = {(r["timings"]["prompt_n"], r["timings"]["predicted_n"])
                                 for r in qwen38_rounds("asahi")}
    else:
        prompt_n = json.loads((PARITY_RES / "asahi.json").read_text())["prompt_n"][model_key]
        answer_n = gate1.DECODE_TOKENS[model_key]
    batches = [(min(prompt_n, end) - (end - UBATCH), pad(min(prompt_n, end)))
               for end in range(UBATCH, prompt_n + UBATCH, UBATCH)]
    mean = sum(tokens * n_kv for tokens, n_kv in batches) / prompt_n
    return pad(round(mean)), pad(prompt_n + answer_n // 2)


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
    exporter = (b7_profile.BIN if model_key == "qwen38" else BIN) / "test-export-graph-ops"
    if SIDE != "asahi" or not exporter.exists():
        sys.exit(f"perop.py: export runs under Asahi and needs {exporter} (README.md, Build)")
    ops = collections.OrderedDict()
    n_kv = contexts(model_key)
    for graph, n_ctx in enumerate(n_kv):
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
    print(f"{path.name}: {len(ops)} ops, {sum(v[1] for v in ops.values())} prompt nodes at context {n_kv[0]}, "
          f"{sum(v[2] for v in ops.values())} generation nodes at context {n_kv[1]}", flush=True)


def machine(binary):
    source = "build-src" if binary == b7_profile.BIN else SOURCE[KEY]
    out = {"test_backend_ops": str(binary / "test-backend-ops"),
           "llama_cpp_commit": parity.output(["git", "-C", str(run.LAB.parent / source), "log", "-1",
                                              "--format=%h %D"])}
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


def perf(specs, log, b7=False):
    """`test-backend-ops perf` on (spec, name) pairs. Returns the result match of each and the log's lines."""
    with tempfile.NamedTemporaryFile("w", suffix=".ops") as f:
        f.write("".join(f"{spec} {name}\n" for spec, name in specs))
        f.flush()
        if b7:
            b7_profile.operations(f.name, [name for _, name in specs], log, ANSI)
            code = 0
        else:
            argv = [str(BIN / "test-backend-ops"), "perf", "-b", BACKEND[KEY], "--test-file", f.name]
            with open(log, "w") as out:
                code = subprocess.run(argv, stdout=out, stderr=subprocess.STDOUT, timeout=7200).returncode
    lines = ANSI.sub("", log.read_text()).splitlines()
    if b7:
        with log.with_suffix(".stderr").open() as err:
            lines.extend(line.rstrip() for line in err if "Found " in line or "Honeykrisp" in line or "priority LOW" in line)
    results = [m for m in map(RESULT.match, lines) if m]
    if code or len(results) != len(specs):
        sys.exit(f"perop.py: exit {code}, {len(results)} results for {len(specs)} ops; see {log}")
    return results, lines


def ops_text(model_key):
    path = OPS / f"{model_key}.ops"
    if not path.exists():
        sys.exit(f"perop.py: {path}: missing; perop.py export {model_key} under Asahi writes it")
    return path.read_text()


def profile(model_key):
    text = ops_text(model_key)
    ops = [parse(line) for line in text.splitlines()]
    timed = [op for op in ops if not untimed(op[0])]
    b7 = model_key == "qwen38" and KEY == "asahi"
    specs = [(spec, f"{name}#{i}" if b7 else name) for i, (spec, name, _, _) in enumerate(timed)]
    results, lines = perf(specs, directory(model_key) / f"{KEY}-{model_key}.log", b7)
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
            # what the backend says of the device: subgroup size, fp16, integer dot product, Metal's switches
            "backend_log": [line for line in lines if line.startswith(("ggml_vulkan:", "ggml_metal_device_init:"))],
            "context": {"prompt": n_kv[0], "generation": n_kv[1]}, "rows": rows}


# ---------------------------------------------------------------- depth

def at_depth(spec, n_kv, cells):
    """A FLASH_ATTN_EXT line with `cells` of cache in place of `n_kv`. Its first sources are Q, K, V and
    the mask. K and V are [head size, cells, heads], permuted views whose last stride is their size; the
    mask is [cells, batch]. Inkling's fifth is one value a head."""
    t = spec.split()
    i = 7 + int(t[6])
    assert int(t[i]) >= 4, spec
    q, k, v, mask = (i + 1 + 9 * j for j in range(4))  # each: type, ne[4], nb[4]
    for s in (k, v):
        assert int(t[s + 2]) == n_kv, spec
        t[s + 2] = str(cells)
        t[s + 8] = str(int(t[s + 8]) // n_kv * cells)
    assert int(t[mask + 1]) == n_kv, spec
    t[mask + 1] = str(cells)
    for j in (6, 7, 8):
        t[mask + j] = str(int(t[mask + j]) // n_kv * cells)
    return " ".join(t)


def depth(model_key):
    """Per attention line, the time at each of DEPTHS; per depth, attention's ms in a batch and in a token."""
    lines = [parse(line) for line in ops_text(model_key).splitlines()]
    # asahi.json's rows are the lines of the .ops file, in order, with the op's name
    base = json.loads((directory(model_key) / "asahi.json").read_text())["models"][model_key]["rows"]
    graph_kv = contexts(model_key)
    rows, specs = [], collections.OrderedDict()
    for (spec, name, pp, tg), r in zip(lines, base):
        if r.get("op") != "FLASH_ATTN_EXT":
            continue
        t = spec.split()
        cells = int(t[7 + int(t[6]) + 1 + 9 + 2])  # K's ne[1]
        full = cells in graph_kv
        at = {d: at_depth(spec, cells, d) if full else spec for d in DEPTHS}
        for s in at.values():
            specs.setdefault(s, f"{name}#{len(specs)}")
        rows.append({"name": name, "prompt_nodes": pp, "generation_nodes": tg, "exported_cells": cells,
                     "windowed": not full, "spec": at})
    results, _ = perf(list(specs.items()), directory(model_key) / f"depth-{KEY}-{model_key}.log",
                      model_key == "qwen38" and KEY == "asahi")
    us = {spec: float(m[4]) if m[4] else None for spec, m in zip(specs, results)}
    for row in rows:
        row["us"] = {str(d): us[s] for d, s in row.pop("spec").items()}
    unsupported = sorted({row["name"] for row in rows if None in row["us"].values()})
    out = {"rows": rows, "ms": {}}
    if unsupported:
        out["unsupported"] = unsupported
        return out
    for title, _, _ in PHASES:
        out["ms"][title] = {str(d): round(sum(row[f"{title}_nodes"] * row["us"][str(d)] for row in rows) / 1e3, 2)
                            for d in DEPTHS}
    return out


def depth_table(root, keys):
    cols = {key: json.loads((root / f"depth-{key}.json").read_text())
            for key in BACKEND if (root / f"depth-{key}.json").exists()}
    if not cols:
        return
    lines = ["| Model | Graph | Column | " + " | ".join(f"{d:,} cells, ms" for d in DEPTHS) + " |",
             "|---|---|---|" + "---|" * len(DEPTHS)]
    for model_key in keys:
        for title, _, unit in PHASES:
            for key, d in cols.items():
                m = d["models"].get(model_key)
                if not m:
                    continue
                cells = " | ".join(ms(m["ms"][title][str(depth)]) for depth in DEPTHS) if m["ms"] else \
                    f"not supported: {', '.join(m['unsupported'])}" + " |" * (len(DEPTHS) - 1)
                lines.append(f"| {model_key} | {unit} | {LABEL[key]} | {cells} |")
    lines += ["", "Attention alone: the FLASH_ATTN_EXT ops of lab/perop/*.ops timed with that many cells of cache, "
              "times their nodes in the graph. A model's windowed layers keep their window."]
    text = "\n".join(lines) + "\n"
    (root / "depth.md").write_text(text)
    print(text, end="")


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
    """The server's speed on the parity request, clean desktop: parity.py's rows, and for MoltenVK and
    KosmicKrisp metal.py's `mvk` and `kk` rows."""
    if model_key == "qwen38":
        rounds = qwen38_rounds(side)
        return statistics.median(r[phase]["tok_s"] for r in rounds) if rounds else None
    row = side.partition("-")[2]
    path = METAL_RES / "mvk.json" if row else PARITY_RES / f"{side}.json"
    if not path.exists():
        return None
    m = json.loads(path.read_text())["models"].get(model_key, {})
    rounds = m.get(row, {}).get("rounds") if row else m.get("clean", {}).get(PARITY_ROW[side])
    return statistics.median(r[phase]["tok_s"] for r in rounds) if rounds else None


def ms(v):
    return "–" if v is None else f"{v:.1f}" if v >= 0.95 else f"{v:.2f}"


def table(extra_model=None):
    root = directory(extra_model)
    keys = [extra_model] if extra_model else [k for k in parity.FILES if k not in parity.EXTRA]
    sides = {side: json.loads((root / f"{side}.json").read_text())
             for side in BACKEND if (root / f"{side}.json").exists()}
    if not sides:
        sys.exit(f"perop.py: no profiles in {root} yet")
    lines = []
    for model_key in keys:
        models = {side: d["models"][model_key] for side, d in sides.items() if model_key in d["models"]}
        if len({m["ops_sha256"] for m in models.values()}) > 1:
            sys.exit(f"perop.py: {model_key}: the columns timed different perop/{model_key}.ops")
        for title, phase, unit in PHASES if models else []:
            per = {side: sums(m["rows"], f"{title}_nodes") for side, m in models.items()}
            total = {side: sum(v[1] for v in timed.values()) for side, (timed, _) in per.items()}
            pair = "asahi" in per and "macos" in per
            ratios = [(a, b, heading) for a, b, heading in RATIOS if a in per and b in per]
            # the first boot's columns, then MoltenVK's: ratio, share of the difference, further ratios
            extra = [heading for _, _, heading in ratios[:1]] + ["Share of the difference"] * pair \
                + [heading for _, _, heading in ratios[1:]]
            n_kv = next(iter(models.values()))["context"][title]
            lines += [f"{model_key}, {title}: {unit} at a context of {n_kv}", "",
                      "| Op | Nodes | " + " | ".join([f"{LABEL[s]} ms" for s in per] + extra) + " |",
                      "|---|---|" + "---|" * (len(per) + len(extra))]
            names = sorted({g for timed, _ in per.values() for g in timed},
                           key=lambda g: -max(per[s][0].get(g, [0, 0])[1] for s in per))
            small = [g for g in names if all(per[s][0].get(g, [0, 0])[1] < 0.01 * total[s] for s in per)]

            def line(label, groups):
                """A row for the sum of `groups`; a side that timed none of them shows a dash."""
                got = {s: [per[s][0][g] for g in groups if g in per[s][0]] for s in per}
                values = {s: sum(v[1] for v in side) if side else None for s, side in got.items()}
                cells = ["–" if v is None else f"{ms(v)} ({100 * v / total[s]:.0f}%)" for s, v in values.items()]
                over = [f"{values[a] / values[b]:.1f}" if values[a] is not None and values[b] else "–"
                        for a, b, _ in ratios]
                cells += over[:1]
                if pair:
                    a, b = values["asahi"], values["macos"]
                    cells.append("–" if a is None or b is None else
                                 f"{100 * (a - b) / (total['asahi'] - total['macos']):.0f}%")
                cells += over[1:]
                return f"| {label} | {max(sum(v[0] for v in side) for side in got.values())} | " + " | ".join(cells) + " |"

            lines += [line(g, [g]) for g in names if g not in small]
            if small:
                lines.append(line(f"{len(small)} others under 1%", small))
            if extra_model:
                products = [g for g in names if g.startswith("MUL_MAT ")]
                if products:
                    lines.append(line("**MUL_MAT subtotal**", products))
            lines.append(line("**Sum**", names))
            tokens = UBATCH if title == "prompt" else 1
            tail = " |" * (len(extra) + 1)
            lines.append("| Sum as t/s | | " + " | ".join(f"{tokens * 1000 / total[s]:.1f}" for s in per) + tail)
            got = [measured(s, model_key, phase) for s in per]
            lines.append("| Measured t/s | | " + " | ".join("–" if v is None else f"{v:.1f}" for v in got) + tail)
            for s, (_, rest) in per.items():
                for reason, n in rest.items():
                    lines.append(f"| {LABEL[s]}, {reason} | {n} | " + " | ".join("–" for _ in per) + tail)
            lines.append("")
    if extra_model:
        lines += ["One isolated op time × its node count, at the padded contexts of the 3,046-in / 192-out "
                  "request. Measured t/s: medians of the all-GPU gpu8k and Metal controls "
                  "(DOSSIER.md §4.57, §4.55), not this run. The sums omit empty copies, unsupported ops, "
                  "fusion, transfers and work outside the graph. See placement.json for actual device splits."]
    else:
        lines += ["ms: an op's time per run alone on the backend, times the nodes of that op in the graph; the share of "
                  "the column's sum in brackets. Sum as t/s: the tokens of the graph over the sum. Measured: the server "
                  "on the parity request, clean desktop, median of the rounds: parity.py's stock and metal rows, "
                  "metal.py's mvk and kk rows. Share of the difference: of Vulkan's sum minus Metal's. MoltenVK and "
                  "KosmicKrisp: llama.cpp's Vulkan backend under macOS, so Asahi's shaders on Apple's compiler and "
                  "driver, through SPIRV-Cross or through Mesa."]
    text = "\n".join(lines) + "\n"
    (root / "table.md").write_text(text)
    print(text, end="")
    depth_table(root, keys)


def main():
    args = sys.argv[1:]
    if args in (["table"], ["table", "qwen38"]):
        table(args[1] if len(args) == 2 else None)
        return
    if args == ["placement", "qwen38"]:
        parity.register("qwen38")
        run.RES = directory("qwen38")
        run.RES.mkdir(parents=True, exist_ok=True)
        return b7_profile.placement("qwen38", UBATCH, SPLIT_BY_TYPE)
    exporting, deep = args[:1] == ["export"], args[:1] == ["depth"]
    models = args[exporting or deep:] or [k for k in parity.FILES if k not in parity.EXTRA]
    for model_key in models:
        parity.register(model_key)
        if model_key not in parity.FILES:
            sys.exit(f"perop.py: unknown model {model_key}; one of {', '.join(parity.FILES | parity.EXTRA)}")
    if exporting:
        for model_key in models:
            export(model_key)
        return
    for model_key in models:
        run.RES = directory(model_key)
        run.RES.mkdir(parents=True, exist_ok=True)
        path = run.RES / (f"depth-{KEY}.json" if deep else f"{KEY}.json")
        out = json.loads(path.read_text()) if path.exists() else {"models": {}}
        binary = b7_profile.BIN if model_key == "qwen38" and KEY == "asahi" else BIN
        if not (binary / "test-backend-ops").exists():
            sys.exit(f"perop.py: {binary / 'test-backend-ops'}: missing (README.md, Build)")
        out.update(side=SIDE, backend=BACKEND[KEY], machine=machine(binary), ubatch=UBATCH)
        if deep:
            out["depths"] = DEPTHS
            out["models"][model_key] = m = depth(model_key)
            run.save(path.stem, out)
            for title, ms_at in m["ms"].items():
                print(f"{model_key} {title:10s} " + " | ".join(f"{int(d):6,} cells {v:9.2f} ms" for d, v in ms_at.items()),
                      flush=True)
            if not m["ms"]:
                print(f"{model_key}: not supported on {LABEL[KEY]}: {', '.join(m['unsupported'])}", flush=True)
            continue
        print(f"{model_key}: {OPS / (model_key + '.ops')} on {LABEL[KEY]}", flush=True)
        out["models"][model_key] = profile(model_key)
        run.save(KEY, out)
        for title, _, _ in PHASES:
            timed, rest = sums(out["models"][model_key]["rows"], f"{title}_nodes")
            print(f"  {title}: {sum(v[1] for v in timed.values()):.1f} ms in {sum(v[0] for v in timed.values())} nodes"
                  + (f", {sum(rest.values())} nodes not timed" if rest else ""), flush=True)


if __name__ == "__main__":
    main()
