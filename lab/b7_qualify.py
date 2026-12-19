#!/usr/bin/env python3
"""B7 correctness only: python3 b7_qualify.py LABEL (after b7-server --qualify).

With approval, both dashboards and an empty router. Check tails, views,
staging and every exported generation q5_K shape against CPU on both arms.
Then require matching greedy answers through EOS and the intended module
on every decode step. No timing comparison. Stop on any failed check.
"""
from collections import Counter
import gzip
import json
import re
import shutil
import socket
import sys

import b7
import b7_profile
import b7_turn
import bench
import gate1
import parity
import perop
import progress
import run
import spec

MODEL = b7_turn.MODEL
ROOT = b7.ROOT / "qualify"
PRIOR = run.LAB / "results/b7/qwen38-q5/products.json"
MODULE = "mul_mat_vec_q5_k_f32_f32"


def arms(data):
    settings, expected = b7_turn.arms()["coop8"]
    prior = json.loads(PRIOR.read_text())
    driver = prior["drivers"]["drivers"]["pr6"]
    if expected.get(driver["library"]) != driver["sha256"] or settings["VK_DRIVER_FILES"] != driver["icd"]:
        raise RuntimeError("not the §4.64 driver")
    b7_profile.overlay(data, expected, ROOT, "b7-qualify.patch", "bin/test-backend-ops", "bin/llama-server",
                       "bin/libllama-server-impl.so", "bin/libllama.so")
    modules = [line.replace("deps/b7/q5/", "deps/b7/qualify/") for line in prior["build"] if line.endswith(".spv")]
    if len(modules) != 2 or any(line not in data["build"] for line in modules):
        raise RuntimeError("q5_K shader binaries differ from §4.64")
    profile = perop.directory(MODEL) / "asahi.json"
    if run.sha256(profile) != prior["profile_sha256"] or run.sha256(perop.OPS / f"{MODEL}.ops") != prior["ops_sha256"]:
        raise RuntimeError("generation shapes differ from §4.64")
    data.update(driver=driver, prior_sha256=run.sha256(PRIOR))
    settings["lib"] = str(ROOT)
    return {"default": settings, "packed": dict(settings, GGML_VK_B7_Q5_PACKED="1")}, expected


def cases():
    """The test-file grammar uses byte strides. Only the extra offsets follow the name."""
    inputs, layouts, generation = [], {}, Counter()

    def edge(name, m, k, *, n=1, batches=1, planes=1, gap=0, row_gap=0, plane_gap=0,
             offsets=(0, 0), packed=True, staged=False):
        # b13019 MUL_MAT (28), q5_K (13, 176 bytes / 256 elements) × f32 (0).
        a = 176 * (k // 256)
        batch = k * n + gap
        plane = batch * batches + plane_gap
        inputs.append(f"28 0 {m} {n} {batches} {planes} 0 2 13 {k} {m} 1 1 176 {a} {a*m} {a*m} "
                      f"0 {k} {n} {batches} {planes} 4 {4*(k+row_gap)} {4*batch} {4*plane} "
                      f"{name} {offsets[0]} {offsets[1]}\n")
        layouts[name] = dict(m=m, cols=n, batches=batches*planes, packed=packed, staged=staged,
                             stride=k if staged else batch)

    edge("one-block", 65, 256)
    edge("odd-rows", 65, 512)
    edge("odd-blocks", 66, 768)
    edge("offset-both-tails", 65, 768, offsets=(176, 16))
    edge("padded-vec4", 65, 768, batches=3, gap=4, offsets=(0, 32))
    edge("padded-vec2", 65, 768, batches=3, gap=2, offsets=(0, 16), packed=False)
    edge("odd-stride", 65, 768, batches=3, gap=1, staged=True)
    edge("copy-row", 65, 768, batches=3, gap=2, row_gap=2, staged=True)
    edge("copy-plane", 65, 768, batches=2, planes=2, plane_gap=2, staged=True)
    edge("two-columns", 65, 768, n=2, packed=False)

    # Also include the four V projections below the per-op timing threshold.
    profile = json.loads((perop.directory(MODEL) / "asahi.json").read_text())["models"][MODEL]
    lines = perop.ops_text(MODEL).splitlines()
    for i, (line, r) in enumerate(zip(lines, profile["rows"], strict=True)):
        if not r["generation_nodes"] or r.get("op") != "MUL_MAT" or perop.group(r) != "MUL_MAT q5_K":
            continue
        op, name, _, count = perop.parse(line)
        key = f"{name}#{i}"
        m, n = map(int, op.split()[2:4])
        if count != r["generation_nodes"] or n != 1:
            raise RuntimeError(f"unexpected exported product {key}")
        generation[(m+1)//2] += count
        layouts[key] = dict(m=m, cols=n, batches=1, packed=True)
        inputs.append(f"{op} {key}\n")
    if sum(generation.values()) != 199:
        raise RuntimeError("expected 199 q5_K dispatches per generation graph")
    return inputs, layouts, generation


def dispatches(text):
    for name, desc in re.findall(r"b7: dispatch (mul_mat_vec_q5_k\S*) ([^\n]+)", text):
        match = re.fullmatch(r"path=scalar threads=32 rows=2 cols=(\d+) grid=(\d+)x(\d+)x1", desc)
        if not match or name not in (MODULE, MODULE + "_packed"):
            raise RuntimeError(f"unexpected q5_K module or specialization: {name} {desc}")
        yield name.endswith("_packed"), *map(int, match.groups())


def check_layouts(text, layouts, packed):
    calls = list(dispatches(text))
    batches = iter(re.findall(r"b7: activation offset=(\d+) stride=(\d+) staged=(\d+)", text))
    if len(calls) != len(layouts) or "queue global priority LOW" not in text:
        raise RuntimeError("missing q5_K dispatch or LOW queue")
    for (key, case), call in zip(layouts.items(), calls):
        if call != (packed and case["packed"], case["cols"], (case["m"]+1)//2, case["batches"]):
            raise RuntimeError(f"{key}: unexpected module or grid {call}")
        if case["batches"] > 1:
            offset, stride, staged = map(int, next(batches, ()))
            if offset % 16 or (staged and offset) or (stride, staged) != (case["stride"], case["staged"]):
                raise RuntimeError(f"{key}: activation offset {offset}, stride {stride}, staged {staged}")
    if next(batches, None):
        raise RuntimeError("unexpected extra batch trace")
    return dict(zip(layouts, calls))


def check_decode(text, generation, tokens, packed):
    # A short prompt tail is not a decode. Each later sample follows one graph.
    parts = re.split(r"b7: sample (\d+)", text)
    if list(map(int, parts[1::2])) != list(range(1, tokens+1)) or tokens < 2:
        raise RuntimeError("missing or out-of-order sample boundaries")
    if any(used for used, cols, _, _ in dispatches(parts[0]) if cols > 1):
        raise RuntimeError("packed module used for a multi-column prompt")
    expected = Counter({(packed, 1, grid, 1): count for grid, count in generation.items()})
    for i, part in enumerate(parts[2:-1:2], 2):
        if Counter(dispatches(part)) != expected:
            raise RuntimeError(f"wrong q5_K dispatches before sample {i}")
    return (tokens-1)*sum(generation.values())


def backend(data, row, settings, expected, layouts):
    env = {k: v for k, v in settings.items() if k.isupper()}
    env.update(LD_LIBRARY_PATH=str(ROOT / "bin"), TEST_ARG_PARALLEL_WORKERS="1")
    row["env"] = env
    log = run.RES / f"{row['name']}.log"
    b7_profile.backend_ops(data, row, "test", run.RES / "check.ops", list(layouts), log, env, expected, ROOT / "bin")
    verdicts = re.findall(r"^  MUL_MAT\(name=([^,]+),.*\): OK$", perop.ANSI.sub("", log.read_text()), re.M)
    if verdicts != list(layouts):
        raise RuntimeError(f"missing CPU agreement: {log}")
    row["dispatch"] = check_layouts(log.with_suffix(".stderr").read_text(), layouts, "GGML_VK_B7_Q5_PACKED" in env)
    progress.step()
    print(row["name"], len(verdicts), "CPU matches with expected layouts", flush=True)


def greedy(data, row, settings, expected, generation):
    kind = row["name"]
    row.update(variant="coop8", spec=dict(settings, args="--no-warmup+-lv+4", GGML_VK_PACE_BUDGET_US="0"))
    # gate1.server creates a new lab control file. Do not take over another server's.
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", run.PORT))
    with bench.server(MODEL, kind, row["spec"]) as srv:
        row["mapped"] = b7_profile.mapped(srv.pid, expected)
        b7_profile.watched()
        b7_profile.check(data)
        try:
            gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
            b7_turn.greedy(row)
        finally:
            gate1.pace_set(0, 0, 0)
    b7_turn.paths(row, kind)
    log = run.RES / f"gate1-{MODEL}-{kind}.log"
    row["decode_q5"] = check_decode(log.read_text(), generation, len(row["tokens"]), "GGML_VK_B7_Q5_PACKED" in settings)
    with log.open("rb") as src, gzip.open(str(log) + ".gz", "xb") as dst:
        shutil.copyfileobj(src, dst)
    log.unlink()


def main(label):
    parity.register(MODEL)
    b7_profile.watched()
    run.RES = run.LAB / "results/b7" / label
    run.RES.mkdir(parents=True)
    data = b7_profile.conditions(4)
    variants, expected = arms(data)
    inputs, layouts, generation = cases()
    (run.RES / "check.ops").write_text("".join(inputs))
    data.update(model=MODEL, layouts=layouts, generation_grids=generation, machine=parity.machine())
    for phase, fn, checks in (("layouts", backend, layouts), ("greedy", greedy, generation)):
        if phase == "greedy":
            progress.note("Both layout checks passed. Checking the Qwen3.8 GGUF before greedy agreement.")
            data["files"] = parity.check_files(MODEL)
        for name, settings in variants.items():
            b7_profile.watched()
            b7_profile.check(data)
            b7_profile.capture(data, f"{phase}-{name}", "qualify", lambda row: fn(data, row, settings, expected, checks))
    a, b = data["runs"][-2:]
    pos = spec.first_difference(a["tokens"], b["tokens"])
    data["first_difference"] = None if pos is None else dict(index=pos, default=a["tokens"][pos:pos+1], packed=b["tokens"][pos:pos+1])
    data["agreement"] = (a["request"] == b["request"] and a["timings"]["prompt_n"] == b["timings"]["prompt_n"]
                         and pos is None and a["text"] == b["text"])
    run.save("qualify", data)
    if not data["agreement"]:
        sys.exit(f"B7: greedy mismatch; first token difference: {data['first_difference']}")
    print(f"Greedy agreement through EOS: {len(a['tokens'])} IDs, {b['decode_q5']} packed decode dispatches")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[\w-]+", sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
