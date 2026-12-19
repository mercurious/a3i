#!/usr/bin/env python3
"""Tiles: the matrix products of the parity prompt graphs under other tile settings of the Vulkan backend.

    tiles.py <name>["<:ENV=value ENV=value ...>"] ...    results/perop/tiles.json, one entry per name
    tiles.py test <name>["<:ENV=value ...>"] ...         the same ops against the CPU backend; nothing is kept
    tiles.py table                                       results/perop/tiles.md

Each name is one run of `test-backend-ops perf` with that environment, on the MUL_MAT and MUL_MAT_ID
ops of lab/perop/*.ops that carry MIN_SHARE or more of their model's prompt matmul time in
results/perop/asahi.json. Time per run x prompt nodes, summed per model, is the matmul part of a
batch of 512 tokens. `base` (no environment) is the backend as it is. TILES_MIN_SHARE=0.1 times only
the few largest, for a first pass; give such runs names of their own, with a base among them.
TILES_OPS=FLASH_ATTN_EXT (a comma list) times other ops than the matrix products, the same way.
TILES_CELLS=32768 gives attention that many cells of cache in place of its graph's context, as
`perop.py depth` does; windowed layers stay at their window. Such runs get names of their own too.
`test` is `test-backend-ops test` on the same ops: a setting whose results differ from the CPU's is
no setting, however fast, so a new shape is tested before it is timed.

A shape the shader does not support can hold the GPU until it is killed: on 12-13 an attention shape
(ROW_SPLIT 4 with BLOCK_ROWS 16) gave no answer for 13 minutes on a desktop in use, and killing it cost
1,147 GPU halts (DOSSIER.md section 4.25). A setting that has not answered for a model within
TILES_TIMEOUT seconds (300) is stopped, recorded as an error, and not tried on the models left.
Try a new attention shape in `test` first, one variable at a time.

The variables are read by ../build-stock with perop/tiles-env.patch applied (README.md, Build):

    GGML_VK_MM_TILES, GGML_VK_MMID_TILES     tile sizes on offer for MUL_MAT and MUL_MAT_ID: any of l, m, s
    GGML_VK_WT_<L|M|S>_<F|MMQ|MMQ_INT|MMQ_INT_K|ID|MMQID|MMQID_INT|MMQID_INT_K>
                                             leading constants of that warptile, as in ggml_vk_load_shaders:
                                             BLOCK_SIZE,BM,BN,BK,WM,WN,WMITER,TM,TN,TK,WARP
                                             The workgroup grid follows BM x BN of the F tile (for F and
                                             ID) and of the MMQ tile (for the six quantized kinds), so the
                                             kinds that share a grid are given the same BM and BN.
    GGML_VK_FA_<BLOCK_ROWS|BLOCK_COLS|ROW_SPLIT|WORKGROUP_SIZE|D_SPLIT|SHMEM_STAGING>
                                             that field of get_fa_tuning_params_scalar's answer, for batches
                                             of GGML_VK_FA_MIN_ROWS rows (9) or more; a setting that does not
                                             fit the shared memory aborts

With PEROP_BACKEND=mvk or kk under macOS the same ops run on ../build-mvk (perop.py), and the files
are results/perop/tiles-mvk.json and tiles-mvk.md, or tiles-kk.

No pass bar. Stop a3i-llama first.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

import perop

MIN_SHARE = float(os.environ.get("TILES_MIN_SHARE", "0.01"))
PATH = perop.RES / (f"tiles-{perop.VULKAN}.json" if perop.VULKAN else "tiles.json")
MATMUL = os.environ.get("TILES_OPS", "MUL_MAT,MUL_MAT_ID").split(",")
CELLS = int(os.environ.get("TILES_CELLS", "0"))
TIMEOUT = int(os.environ.get("TILES_TIMEOUT", "300"))
OK = re.compile(r"^  (\w+)\(.*\): (\S+)")


def ops(model=None, phase="prompt"):
    """Graph-weighted ops; B7 requests one model explicitly, never part of the default sweep."""
    base = json.loads((perop.directory(model) / "asahi.json").read_text())["models"]
    nodes = {"prompt": "prompt_nodes", "generation": "generation_nodes"}[phase]
    out = {}
    for model_key, m in base.items():
        if model is not None and model_key != model:
            continue
        # asahi.json's rows are the lines of the .ops file, in order; a name can stand for two shapes
        lines = map(perop.parse, (perop.OPS / f"{model_key}.ops").read_text().splitlines())
        rows = [(deepen(model_key, spec) if r.get("op") == "FLASH_ATTN_EXT" else spec, f"{r['name']}#{i}", r[nodes], r["us"])
                for i, ((spec, _, _, _), r) in enumerate(zip(lines, m["rows"], strict=True))
                if r.get("op") in MATMUL and r["us"] and r[nodes]]
        total = sum(nodes * us for _, _, nodes, us in rows)
        out[model_key] = [row for row in rows if row[2] * row[3] >= MIN_SHARE * total]
    return out


def deepen(model_key, spec):
    """An attention line with CELLS of cache, as perop.depth makes it; a windowed layer keeps its window."""
    t = spec.split()
    cells = int(t[7 + int(t[6]) + 1 + 9 + 2])  # K's ne[1]
    return perop.at_depth(spec, cells, CELLS) if CELLS and cells in perop.contexts(model_key) else spec


def backend_ops(mode, rows, env):
    """`test-backend-ops <mode>` on the rows under the environment: the finished process and its output's
    lines, or None and no lines for a setting that did not answer in TIMEOUT seconds."""
    with tempfile.NamedTemporaryFile("w", suffix=".ops") as f:
        f.write("".join(f"{spec} {name}\n" for spec, name, _, _ in rows))
        f.flush()
        try:
            p = subprocess.run([str(perop.BIN / "test-backend-ops"), mode, "-b", "Vulkan0", "--test-file", f.name],
                               capture_output=True, text=True, env=dict(os.environ, **env), timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return None, []
    return p, perop.ANSI.sub("", p.stdout + p.stderr).splitlines()


def test(env):
    """model -> how many of its ops gave the CPU backend's results, of how many."""
    out = {}
    for model_key, rows in ops().items():
        p, lines = backend_ops("test", rows, env)
        if p is None:
            out[model_key] = f"no answer in {TIMEOUT} s; stopped"
            break
        verdicts = [m[2] for m in map(OK.match, lines) if m]
        out[model_key] = f"{verdicts.count('OK')}/{len(rows)} ok" + (f", exit {p.returncode}" if p.returncode else "")
    return out


def measure(env):
    models = ops()
    out = {}
    for model_key, rows in models.items():
        p, lines = backend_ops("perf", rows, env)
        if p is None:
            out[model_key] = {"error": f"no answer in {TIMEOUT} s; stopped", "tail": ""}
            break
        results = [m for m in map(perop.RESULT.match, lines) if m]
        if p.returncode or len(results) != len(rows) or not all(m[4] for m in results):
            out[model_key] = {"error": f"exit {p.returncode}, {len(results)} results for {len(rows)} ops",
                              "tail": (p.stdout + p.stderr)[-600:]}
            continue
        per_op = {name: float(m[4]) for (_, name, _, _), m in zip(rows, results)}
        out[model_key] = {"us": per_op, "ms": round(sum(per_op[name] * nodes for _, name, nodes, _ in rows) / 1e3, 1)}
    return out


def base_of(name, data):
    """`q-m256` is read against `q-base`, a name without such a base against `base`."""
    own = name.split("-")[0] + "-base"
    return data.get(own if "-" in name and own in data else "base")


def show(name, entry, base):
    cells = []
    for model_key, m in entry["models"].items():
        if "error" in m:
            cells.append(f"{model_key} {m['error']}")
        else:
            b = base and base["models"].get(model_key, {}).get("ms")
            cells.append(f"{model_key} {m['ms']:7.1f} ms" + (f" ({m['ms'] / b:.0%})" if b else ""))
    print(f"{name:22s} " + " | ".join(cells), flush=True)


def table(data):
    lines = ["| Setting | Environment | gemma, ms a batch | Inkling | Qwen4 |", "|---|---|---|---|---|"]
    for name, entry in data.items():
        base = base_of(name, data)
        cells = []
        for model_key in ("small", "mid", "qwen4"):
            m = entry["models"].get(model_key, {})
            b = base and base["models"].get(model_key, {}).get("ms")
            cells.append("failed" if "ms" not in m else f"{m['ms']:.1f}" + (f" ({m['ms'] / b:.0%})" if b and base is not entry else ""))
        env = " ".join(f"`{k}={v}`" for k, v in entry["env"].items()) or "–"
        lines.append(f"| {name} | {env} | {' | '.join(cells)} |")
    lines += ["", "The timed ops of one prompt batch of 512 tokens, summed over the nodes. In brackets, against the base of "
              "the same run: `base` is every matmul op of 1% or more, `q-base` those of 10% or more, `fa-base` attention; "
              "`a0-base` and `fa0-base` are the last two again on 12-13, with the desktop in use."]
    text = "\n".join(lines) + "\n"
    PATH.with_suffix(".md").write_text(text)
    print(text, end="")


def main():
    data = json.loads(PATH.read_text()) if PATH.exists() else {}
    if sys.argv[1:] == ["table"]:
        table(data)
        return
    if not sys.argv[1:]:
        sys.exit(__doc__)
    testing = sys.argv[1] == "test"
    for arg in sys.argv[1 + testing:]:
        name, _, rest = arg.partition(":")
        env = dict(item.split("=", 1) for item in rest.split())
        if testing:
            print(f"{name:22s} " + " | ".join(f"{model_key} {v}" for model_key, v in test(env).items()), flush=True)
            continue
        data[name] = {"env": env, "models": measure(env)}
        PATH.write_text(json.dumps(data, indent=1))
        show(name, data[name], base_of(name, data))


if __name__ == "__main__":
    main()
