#!/usr/bin/env python3
"""B7, after the 1.3x product gate: python3 b7_turn.py LABEL

Fedora vs PR cooperative, one all-GPU Qwen3.8 server at a time. Check an
uncached greedy answer through EOS with dispatch tracing before timing. New
servers without tracing for §4.57's 3,046 in / 192 out, twice clean and twice
beside scrolling Chrome. Primary: prompt t/s. Report generation and desktop
separately (5% speed, 118 FPS worst window, at most 1.1% late reading).
Keep the governor and dashboards open, router empty; results/b7/LABEL/.
"""
import json
import re
import sys
import time

import b7
import b7_profile
import bench
import gate0
import gate1
import parity
import perop
import progress
import run

MODEL = "qwen38"
ARMS = ("system", "coop8")
ROUNDS = 2
PRODUCTS = run.LAB / "results/b7/qwen38-products/products.json"


def arms():
    products = json.loads(PRODUCTS.read_text())
    if not products["verdict"]["passed"] or products["verdict"]["speedup"] < 1.3:
        sys.exit("B7: weighted product gate not met")
    tested = {r["variant"]: r["mapped"] for r in products["runs"] if r["phase"] == "test"}
    variants = {name: (v, expected) for name, v, expected in b7.variants(products["drivers"])}
    out = {}
    for name in ARMS:
        v, expected = variants[name]
        if expected != tested[name]:
            sys.exit(f"B7: {name} differs from the product comparison")
        _, setup = bench.variant(MODEL, f"{name}:setup=gpu,c=8192")
        out[name] = (dict(setup, **b7_profile.PACE, **v), expected)
    return out


def greedy(row):
    excerpt = parity.prompt_text(2300).split("- Create separate PRs")[0].rstrip()
    question = ("From the excerpt, list the three contributor levels in order on the first line. "
                "On the second line list the command names for checking perplexity, performance and "
                "backend consistency, in that order. Separate entries with commas. No other text.")
    chat = dict(messages=[dict(role="user", content=f"{excerpt}\n\n{question}")], reasoning_effort="none")
    prompt = run.http_json(gate1.URL + "/apply-template", chat)["prompt"]
    row["request"] = dict(prompt=prompt, temperature=0, seed=42, n_predict=96,
                          cache_prompt=False, return_tokens=True)
    reply = run.http_json(gate1.URL + "/completion", row["request"], timeout=120)
    row.update(tokens=reply["tokens"], text=reply["content"], stop_type=reply["stop_type"], timings=reply["timings"])
    progress.step()
    t = row["timings"]
    if t["cache_n"] or not row["text"].strip() or len(row["tokens"]) != t["predicted_n"] or row["stop_type"] != "eos":
        raise RuntimeError("greedy answer cached, incomplete or missing token IDs")


def paths(row, kind):
    text = (run.RES / f"gate1-{MODEL}-{kind}.log").read_text()
    row["shaders"] = sorted(set(re.findall(r"b7: dispatch (\S+) path=(\w+)", text)))
    products = {path for s, path in row["shaders"] if s.startswith("matmul_")}
    attention = {path for s, path in row["shaders"] if s.startswith("flash_attn_")}
    wanted = "coopmat" if row["variant"] == "coop8" else "scalar"
    if products != {wanted} or attention != {"scalar"} or "queue global priority LOW" not in text:
        raise RuntimeError(f"{kind}: wrong queue or dispatches: {row['shaders']}")
    print(kind, len(row["tokens"]), "tokens through EOS:", row["text"], flush=True)


def benchmark(data, row, srv):
    name = row["variant"]
    row.update(blocks={}, idle_power={})
    progress.note(f"{name}: warming up on the full prompt, not timed")
    parity.warm_up(MODEL)
    progress.step()
    b7_profile.check(data)
    for block, mode in parity.BLOCKS:
        with gate1.desktop(mode):
            row["idle_power"][block] = bench.idle_power()
            rounds = row["blocks"][block] = []
            for i in range(1, ROUNDS + 1):
                b7_profile.check(data)
                progress.note(f"{name} · {block} · {i}/{ROUNDS}: 3,046 uncached tokens in, 192 out")
                before = gate1.pace_read()
                r = bench.request(MODEL, srv.pid, run.PORT, row["spec"])
                r["paced_submits"] = gate1.pace_read()["submits"] - before["submits"]
                rounds.append(r)
                run.save("turn", data)
                progress.step()
                b7_profile.check(data)
                t = r["timings"]
                if (t["cache_n"], t["prompt_n"], t["predicted_n"]) != (0, 3046, 192) or not r["paced_submits"]:
                    raise RuntimeError(f"{name} {block}: not the paced uncached control: {t}")
                print(time.strftime("%T"), bench.line(name, f"{block}{i}", [r]), flush=True)
        print(time.strftime("%T"), bench.line(name, block, rounds), flush=True)


def arm(data, name, settings, expected, trace):
    kind = ("greedy-" if trace else "bench-") + name
    spec = dict(settings)
    if trace:
        spec["args"] = "--no-warmup+-lv+4"
    else:
        del spec["GGML_VK_B7_TRACE"]

    def measure(row):
        row.update(variant=name, spec=spec, mem_available_before_gb=bench.mem_available_gb())
        with bench.server(MODEL, kind, spec) as srv:
            try:
                row["mapped"] = b7_profile.mapped(srv.pid, expected)
                b7_profile.check(data)
                gate1.pace_set(bench.BUDGET_US, 0, gate1.PACE_HEAVY_GRAPHS)
                if trace:
                    greedy(row)
                else:
                    benchmark(data, row, srv)
            finally:
                if gate1.CTL.exists():
                    gate1.pace_set(0, 0, 0)
        if trace:
            paths(row, kind)

    print(time.strftime("%T"), kind, "loading", flush=True)
    b7_profile.capture(data, kind, "turn", measure)


def main(label):
    parity.register(MODEL)
    variants = arms()
    run.RES = run.LAB / "results/b7" / label
    run.RES.mkdir(parents=True)
    data = b7_profile.conditions(len(ARMS))
    progress.note("Qwen3.8: checking the GGUF before the greedy comparison")
    data.update(model=MODEL, files=parity.check_files(MODEL), machine=parity.machine(),
                corpus_sha256=run.sha256(parity.CORPUS), products_sha256=run.sha256(PRODUCTS))
    for name, settings in variants.items():
        arm(data, name, *settings, trace=True)
    a, b = data["runs"]
    data["agreement"] = (a["request"] == b["request"] and a["timings"]["prompt_n"] == b["timings"]["prompt_n"]
                         and a["tokens"] == b["tokens"] and a["text"] == b["text"])
    run.save("turn", data)
    if not data["agreement"]:
        sys.exit("B7: greedy answers differ; no timing")
    print("Greedy agreement:", len(a["tokens"]), "IDs; starting timed comparison", flush=True)
    progress.note("Greedy IDs match through EOS. Fresh servers, tracing off.")
    progress.plan(len(ARMS) * (1 + ROUNDS * len(parity.BLOCKS)))
    gate0.serve()
    for name, settings in variants.items():
        arm(data, name, *settings, trace=False)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"[\w-]+", sys.argv[1]):
        sys.exit(__doc__)
    main(sys.argv[1])
