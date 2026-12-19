#!/usr/bin/env python3
"""B7: python3 b7_products.py LABEL [--barrier|--q5] → results/b7/LABEL/{products.json,products.csv,*.log,*.stderr}

§4.59's Qwen3.8 prompt products covering at least 1% each. All four CPU and
shader checks before timing; then two rounds in opposite driver order. Use
the same eight warps, 8 ms heavy-graph budget and 32-repeat limit throughout.
The gate is 1.3x on the node-weighted sum against Fedora, not on any one op.
No model server. Leave the governor and dashboard up and unload the router.

--barrier: only with approval, use b7-server --vectors. Generation products,
same PR driver and launch policy, default vs full barrier. CPU and dispatch
checks on both before timing in reverse pairs. Diagnostic only, no speed bar.

--q5: same approval and checks, b7-server --q5, six generation products.
Default barrier throughout. Change only the q5_K lane packing. A 9.2% time
cut here would give 5% higher speed on §4.63's list with the other ops fixed.
"""
import csv
import json
import os
import pathlib
import re
import statistics
import sys
import time

import b7
import b7_profile
import b7_turn
import honeykrisp
import parity
import perop
import progress
import run
import tiles

ORDER = ("system", "base", "scalar", "coop8")
BAR = 1.3


def selection(phase="prompt", q5=False):
    path = perop.directory("qwen38") / "asahi.json"
    profile = json.loads(path.read_text())["models"]["qwen38"]
    if profile["ops_sha256"] != run.sha256(perop.OPS / "qwen38.ops"):
        sys.exit("B7: Qwen3.8 graph differs from the profile")
    if tiles.MIN_SHARE != 0.01 or tiles.MATMUL != ["MUL_MAT", "MUL_MAT_ID"]:
        sys.exit("B7: unset TILES_MIN_SHARE and TILES_OPS")
    rows = tiles.ops("qwen38", phase)["qwen38"]
    shapes, attention = {}, []
    total = sum(r["us"] * r[f"{phase}_nodes"] for r in profile["rows"] if r.get("op") == "MUL_MAT")
    for spec, name, count, us in rows:
        r = profile["rows"][int(name.rsplit("#", 1)[1])]
        t = spec.split()
        shapes[name] = dict(weight=perop.group(r).split()[1], m=int(t[2]), n=int(t[3]), k=int(t[9 + int(t[6])]),
                            nodes=count, profile_us=us)
    if phase == "prompt":
        for i, (line, r) in enumerate(zip(perop.ops_text("qwen38").splitlines(), profile["rows"], strict=True)):
            if r.get("op") == "FLASH_ATTN_EXT":
                attention.append((perop.parse(line)[0], f"{r['name']}#{i}"))
        if len(shapes) != 19 or any(s["n"] != 512 for s in shapes.values()) or len(attention) != 2:
            sys.exit("B7: expected §4.59's 19 wide products and two attention shapes")
    elif len(shapes) != 20 or any(s["n"] != 1 for s in shapes.values()) or sum(s["nodes"] for s in shapes.values()) != 446:
        sys.exit("B7: expected §4.59's 20 one-column products across 446 generation nodes")
    if q5:
        shapes = {k: s for k, s in shapes.items() if s["weight"] == "q5_K"}
        if len(shapes) != 6 or sum(s["nodes"] for s in shapes.values()) != 195:
            sys.exit("B7: expected §4.63's six q5_K shapes across 195 generation nodes")
        rows = [r for r in rows if r[1] in shapes]
    inputs = [(spec, name) for spec, name, _, _ in rows]
    info = dict(model="qwen38", phase=phase, profile_sha256=run.sha256(path), ops_sha256=profile["ops_sha256"],
                shapes=shapes, profile_share=sum(s["profile_us"] * s["nodes"] for s in shapes.values()) / total)
    return info, inputs, attention


def generation_arms(data, q5):
    prior = json.loads(b7_turn.PRODUCTS.read_text())
    build = prior["drivers"]
    if build["revisions"] != honeykrisp.REVS or data["profile_sha256"] != prior["profile_sha256"]:
        sys.exit("B7: driver revisions or profile differ from §4.60")
    v, expected = next((v, libs) for name, v, libs in b7.variants(build) if name == "coop8")
    checked, = [r["mapped"] for r in prior["runs"] if r["phase"] == "test" and r["variant"] == "coop8"]
    if expected != checked:
        sys.exit("B7: private PR or control backend differs from §4.60")
    if q5:
        root = b7.ROOT / "q5"
        name, change = "packed", dict(GGML_VK_B7_Q5_PACKED="1")
        if "AGX_MESA_DEBUG" in os.environ or "MESA_SHADER_CACHE_DISABLE" in os.environ:
            sys.exit("B7: unset shader debugging and cache overrides before timing")
    else:
        # Never force a reduced word: an explicit mask bypasses the sparse guard.
        root = b7.ROOT / "vectors"
        name, change = "full", dict(HK_CDM_BARRIER_MASK=str(0xfffff))
    b7_profile.overlay(data, expected, root, f"b7-{root.name}.patch", "bin/test-backend-ops")
    v["lib"] = str(root)
    data.update(drivers=build, products_sha256=run.sha256(b7_turn.PRODUCTS))
    return {"default": (v, expected), name: (dict(v, **change), expected)}


def vector_dispatch(text, shapes, packed=False):
    if not re.search(r"Apple M1 Max \(G13C .*Honeykrisp.*int dot: 0 .*matrix cores: KHR_coopmat", text):
        raise RuntimeError("expected G13X Honeykrisp and the PR matrix setting")
    traces = re.findall(r"b7: dispatch (\S+) ([^\n]+)", text)
    if len(traces) != len(shapes):
        raise RuntimeError(f"expected one dispatch per vector product, got {len(traces)}")
    for (key, s), (shader, details) in zip(shapes.items(), traces):
        grid = re.fullmatch(r"path=scalar threads=32 rows=(\d+) cols=1 grid=(\d+)x1x(\d+)", details)
        # The output head may fold the row grid into Z to stay within the device's X limit.
        want = f"mul_mat_vec_{s['weight'].lower()}_f32_f32"
        if packed:
            want += "_packed"
        if (shader != want or not grid or (s["weight"] == "q5_K" and grid[1] != "2")
                or int(grid[1]) * int(grid[2]) * int(grid[3]) != s["m"]):
            raise RuntimeError(f"{key}: unexpected vector dispatch {shader} {details}")
    return traces


def compare(data, arms, phase, name, inputs, path):
    mode = "perf" if phase.startswith("perf") else "test"
    v, expected = arms[name]
    settings = {k: val for k, val in v.items() if k.isupper()}
    if mode == "perf":
        del settings["GGML_VK_B7_TRACE"]
    elif "packed" in arms:
        # Capture generated instructions and register pressure only on the CPU checks.
        settings.update(AGX_MESA_DEBUG="shaders,shaderdb", MESA_SHADER_CACHE_DISABLE="true")
    bin_dir = pathlib.Path(v["lib"]) / "bin"
    settings.update(b7_profile.PACE, LD_LIBRARY_PATH=str(bin_dir), TEST_ARG_PARALLEL_WORKERS="1",
                    A3I_TEST_MAX_REPEATS="32")
    stem = f"{phase}-{name}"
    log = run.RES / f"{stem}.log"
    names = [key for _, key in inputs]

    def measure(row):
        row.update(variant=name, phase=phase, env=settings)
        if data["phase"] == "generation":
            b7_profile.watched()
            b7_profile.check(data)
        if phase == "small":
            b7.check_ops(row, stem, dict(os.environ, **settings), expected, name == "coop8", False)
            return
        b7_profile.backend_ops(data, row, mode, path, names, log, settings, expected, bin_dir)
        lines = perop.ANSI.sub("", log.read_text()).splitlines()
        diagnostic = log.with_suffix(".stderr").read_text()
        if "queue global priority LOW" not in diagnostic:
            raise RuntimeError("expected LOW queue")
        if mode == "test":
            passed = [m[1] for line in lines if (m := re.match(r"^  (\w+)\(name=.*\): OK$", line))]
            if passed != ["MUL_MAT"] * len(data["shapes"]) + ["FLASH_ATTN_EXT"] * (len(names) - len(data["shapes"])):
                raise RuntimeError(f"missing CPU agreement: {log}")
            if data["phase"] == "generation":
                traces = vector_dispatch(diagnostic, data["shapes"], name == "packed")
                if name != "default":
                    reference = data["runs"][0]["dispatch"]
                    if any(detail != reference[key][1] for key, (_, detail) in zip(names, traces)):
                        raise RuntimeError("vector specialization or grid differs from control")
            else:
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
    order = data["order"]
    rounds = {name: [r for r in data["runs"] if r["variant"] == name and "ms" in r] for name in order}
    means = {name: statistics.mean(r["ms"] for r in rows) for name, rows in rounds.items()}
    if data["phase"] == "generation":
        base, other = order
        ratio, delta = f"{other}_over_{base}_time", f"{other}_minus_{base}_ms"
        difference = means[other] - means[base]
        result = data["comparison"] = {"mean_ms": means, delta: difference, ratio: means[other] / means[base]}
        columns = (ratio, delta)
        nodes = sum(s["nodes"] for s in data["shapes"].values())
        note = f"{other} minus {base}: {difference:+.3f} ms on {nodes} vector products"
    else:
        speedup = means["system"] / means["coop8"]
        result = data["verdict"] = dict(mean_ms=means, speedup=speedup, over_scalar=means["scalar"] / means["coop8"],
                                        bar=BAR, passed=speedup >= BAR)
        columns = ("coop8_over_system", "coop8_over_scalar")
        note = f"Weighted product gain {speedup:.3f}× over Fedora, bar {BAR}×"
    with (run.RES / "products.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        fields = ("weight", "m", "n", "k", "nodes")
        writer.writerow(["name", *fields, *(f"{name}_{i}_us" for name in order for i in (1, 2)), *columns])
        for key, shape in data["shapes"].items():
            us = {name: [r["us"][key] for r in rows] for name, rows in rounds.items()}
            if data["phase"] == "generation":
                a, b = (statistics.mean(us[name]) for name in order)
                values = b / a, (b - a) * shape["nodes"] / 1000
            else:
                values = (sum(us[name]) / sum(us["coop8"]) for name in ("system", "scalar"))
            writer.writerow([key, *(shape[k] for k in fields), *(v for pair in us.values() for v in pair),
                             *(round(v, 4) for v in values)])
    run.save("products", data)
    print(json.dumps(result, indent=1))
    progress.note(note)


def main(label, option):
    parity.register("qwen38")
    generation = option in ("--barrier", "--q5")
    info, products, attention = selection("generation" if generation else "prompt", option == "--q5")
    run.RES = run.LAB / "results/b7" / label
    if generation:
        b7_profile.watched()
    run.RES.mkdir(parents=True)
    data = b7_profile.conditions(6 if generation else 0)
    data.update(info)
    if generation:
        arms = generation_arms(data, option == "--q5")
        phases = ("test", "perf1", "perf2")
    else:
        build = json.loads((b7.ROOT / "drivers.json").read_text())
        variants = {name: (settings, expected) for name, settings, expected in b7.variants(build)}
        arms = {name: variants[name] for name in ORDER}
        data.update(drivers=build, bar=BAR)
        phases = ("small", "test", "perf1", "perf2")
    data["order"] = list(arms)
    for phase in phases:
        inputs = products + attention if phase == "test" else products
        path = run.RES / ("check.ops" if phase == "test" else "products.ops")
        if phase in ("test", "perf1"):
            path.write_text("".join(f"{spec} {key}\n" for spec, key in inputs))
        for name in reversed(arms) if phase == "perf2" else arms:
            compare(data, arms, phase, name, inputs, path)
            if generation:
                progress.step()
    report(data)


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or not re.fullmatch(r"[\w-]+", sys.argv[1]) or sys.argv[2:] not in ([], ["--barrier"], ["--q5"]):
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
