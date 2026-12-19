#!/usr/bin/env python3
"""B7: python3 b7_products.py LABEL → results/b7/LABEL/{products.json,products.csv,*.log,*.stderr}

§4.59's Qwen3.8 prompt products covering at least 1% each. All four CPU and
shader checks before timing; then two rounds in opposite driver order. Use
the same eight warps, 8 ms heavy-graph budget and 32-repeat limit throughout.
The gate is 1.3x on the node-weighted sum against Fedora, not on any one op.
No model server. Leave the governor and dashboard up and unload the router.
"""
import csv
import json
import os
import re
import statistics
import sys
import time

import b7
import b7_profile
import perop
import progress
import run
import tiles

ORDER = ("system", "base", "scalar", "coop8")
BAR = 1.3


def selection():
    path = perop.directory("qwen38") / "asahi.json"
    profile = json.loads(path.read_text())["models"]["qwen38"]
    if profile["ops_sha256"] != run.sha256(perop.OPS / "qwen38.ops"):
        sys.exit("B7: Qwen3.8 graph differs from the profile")
    if tiles.MIN_SHARE != 0.01 or tiles.MATMUL != ["MUL_MAT", "MUL_MAT_ID"]:
        sys.exit("B7: unset TILES_MIN_SHARE and TILES_OPS")
    rows = tiles.ops("qwen38")["qwen38"]
    shapes, attention = {}, []
    total = sum(r["us"] * r["prompt_nodes"] for r in profile["rows"] if r.get("op") == "MUL_MAT")
    for spec, name, count, us in rows:
        r = profile["rows"][int(name.rsplit("#", 1)[1])]
        t = spec.split()
        shapes[name] = dict(weight=perop.group(r).split()[1], m=int(t[2]), n=int(t[3]), k=int(t[9 + int(t[6])]),
                            nodes=count, profile_us=us)
    for i, (line, r) in enumerate(zip(perop.ops_text("qwen38").splitlines(), profile["rows"], strict=True)):
        if r.get("op") == "FLASH_ATTN_EXT":
            attention.append((perop.parse(line)[0], f"{r['name']}#{i}"))
    if len(shapes) != 19 or any(s["n"] != 512 for s in shapes.values()) or len(attention) != 2:
        sys.exit("B7: expected §4.59's 19 wide products and two attention shapes")
    inputs = [(spec, name) for spec, name, _, _ in rows]
    info = dict(model="qwen38", phase="prompt", profile_sha256=run.sha256(path), ops_sha256=profile["ops_sha256"],
                shapes=shapes, profile_share=sum(s["profile_us"] * s["nodes"] for s in shapes.values()) / total)
    return info, inputs, attention


def compare(data, arms, phase, name, inputs, path):
    mode = "perf" if phase.startswith("perf") else "test"
    v, expected = arms[name]
    settings = {k: val for k, val in v.items() if k.isupper()}
    if mode == "perf":
        del settings["GGML_VK_B7_TRACE"]
    settings.update(b7_profile.PACE, LD_LIBRARY_PATH=str(b7.BIN), TEST_ARG_PARALLEL_WORKERS="1",
                    A3I_TEST_MAX_REPEATS="32")
    stem = f"{phase}-{name}"
    log = run.RES / f"{stem}.log"
    names = [key for _, key in inputs]

    def measure(row):
        row.update(variant=name, phase=phase, env=settings)
        if phase == "small":
            b7.check_ops(row, stem, dict(os.environ, **settings), expected, name == "coop8", False)
            return
        b7_profile.backend_ops(data, row, mode, path, names, log, settings, expected)
        lines = perop.ANSI.sub("", log.read_text()).splitlines()
        diagnostic = log.with_suffix(".stderr").read_text()
        if "queue global priority LOW" not in diagnostic:
            raise RuntimeError("expected LOW queue")
        if mode == "test":
            passed = [m[1] for line in lines if (m := re.match(r"^  (\w+)\(name=.*\): OK$", line))]
            if passed != ["MUL_MAT"] * len(data["shapes"]) + ["FLASH_ATTN_EXT"] * 2:
                raise RuntimeError(f"missing CPU agreement: {log}")
            traces = b7.dispatch(diagnostic, name == "coop8", True)
            if len(traces) != len(names) or any(not shader.startswith("matmul_" if op == "MUL_MAT" else "flash_attn_")
                                                for (shader, _), op in zip(traces, passed)):
                raise RuntimeError(f"unexpected dispatches: {log.with_suffix('.stderr')}")
            row.update(passed=len(passed), dispatch=dict(zip(names, traces)))
        else:
            results = [m for m in map(perop.RESULT.match, lines) if m]
            if "b7: dispatch" in diagnostic or len(results) != len(names) or any(
                    m[1] != "MUL_MAT" or not m[4] or not m[2].startswith(f"name={key},")
                    for m, key in zip(results, names)):
                raise RuntimeError(f"traced, unsupported or mismatched results: {log}")
            row["us"] = {key: float(m[4]) for key, m in zip(names, results)}
            row["ms"] = sum(s["nodes"] * row["us"][key] for key, s in data["shapes"].items()) / 1000

    b7_profile.capture(data, stem, "products", measure)
    row = data["runs"][-1]
    result = f"{row['ms']:.2f} ms" if mode == "perf" else f"{row['passed']} CPU matches"
    print(time.strftime("%T"), stem, result, flush=True)
    progress.note(f"{stem}: {result}")


def report(data):
    rounds = {name: [r for r in data["runs"] if r["variant"] == name and "ms" in r] for name in ORDER}
    means = {name: statistics.mean(r["ms"] for r in rows) for name, rows in rounds.items()}
    speedup = means["system"] / means["coop8"]
    data["verdict"] = dict(mean_ms=means, speedup=speedup, over_scalar=means["scalar"] / means["coop8"],
                           bar=BAR, passed=speedup >= BAR)
    with (run.RES / "products.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        fields = ("weight", "m", "n", "k", "nodes")
        writer.writerow(["name", *fields, *(f"{name}_{i}_us" for name in ORDER for i in (1, 2)),
                         "coop8_over_system", "coop8_over_scalar"])
        for key, shape in data["shapes"].items():
            us = {name: [r["us"][key] for r in rows] for name, rows in rounds.items()}
            writer.writerow([key, *(shape[k] for k in fields), *(v for pair in us.values() for v in pair),
                             *(round(sum(us[name]) / sum(us["coop8"]), 4) for name in ("system", "scalar"))])
    run.save("products", data)
    print(json.dumps(data["verdict"], indent=1))
    progress.note(f"Weighted product gain {speedup:.3f}× over Fedora, bar {BAR}×")


def main(label):
    info, products, attention = selection()
    build = json.loads((b7.ROOT / "drivers.json").read_text())
    arms = {name: (settings, expected) for name, settings, expected in b7.variants(build)}
    run.RES = run.LAB / "results/b7" / label
    data = b7_profile.conditions(0)
    run.RES.mkdir(parents=True)
    data.update(info, drivers=build, order=ORDER, bar=BAR)
    for phase in ("small", "test", "perf1", "perf2"):
        inputs = products + attention if phase == "test" else products
        path = run.RES / ("check.ops" if phase == "test" else "products.ops")
        if phase in ("test", "perf1"):
            path.write_text("".join(f"{spec} {key}\n" for spec, key in inputs))
        for name in reversed(ORDER) if phase == "perf2" else ORDER:
            compare(data, arms, phase, name, inputs, path)
    report(data)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[\w-]+", sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
