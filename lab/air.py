#!/usr/bin/env python3
"""Gate 2 on the MacBook Air (M1, 8 GB, 60 Hz panel), set for that machine.

    air.py [small|qwen ...]           gate2.py's run: results/air/gate2.json
    air.py turns [small|qwen ...]     gate2.py's request beside a scrolling Chrome, pacing off and the
                                      governor taking turns, three rounds: does generation through the
                                      governor run slower, or did the gate's order make it look so?
                                      results/air/gate2-decode-turns.json
    air.py budgets [qwen|small ...]   gate2.py's request beside a scrolling Chrome, pacing off and the
                                      governor at each of BUDGETS_US taking turns, three rounds: does
                                      8 ms cost the Air frames that 3 ms did not?
                                      results/air/gate2-budgets.json

Set here, so that the gates stay as they ran on the M1 Max:

- es2gears tops out at 60 FPS, so the probes run at 60 Hz and gate2.py's FPS bars are scaled to the
  panel: 105 and 110 of 120 become 52.5 and 55.
- cpuprobe's quantum is `cpuprobe calib 2` on the Air.
- The prompt corpus is the llama.cpp b13019 source in ../build-src, which install.sh clones; there is
  no Unsloth bundle on the Air.
- "small" is the M1 Max's file, gemma-4-E4B q4_0 (5.2 GB). "qwen" is Qwen3.5-4B Q4_K_M (3.0 GB) with
  the mid model's prompt and generation lengths; the mid model does not fit in 8 GB.
- HK_SYSMEM is 3/4 of RAM, as install.sh sets it for the service: under Honeykrisp's half neither
  model loads.
- `--lazy-mode on` for every server, as install.sh sets it for the service under 12 GB of RAM since
  12-21 (A3I_LAZY, DOSSIER.md section 4.168). The gates of 12-10 and 12-13 ran without it.
- The budget of the paced and governor rows is the shipped one, BUDGET_US (8 ms since 12-12), not
  gate2.py's 3 ms. The 12-10 run, at 3 ms and before the tile patch, is in results/air/2026-12-10/.

Stop a3i-llama first (`systemctl --user stop a3i-llama`); its model would take RAM the gate needs.
Pass: gate2.py's bars, FPS scaled. `turns` and `budgets` have none.
"""
import os
import statistics
import sys

import gate0
import gate1
import gate2
import gate2_policy
import lab_config
import run

inputs = lab_config.AIR_GATE
run.HZ = inputs["hz"]
run.QUANTUM_LOOPS = inputs["loops_2ms"]
run.LLAMA_DIR = run.LAB.parent / inputs["corpus_dir"]
run.RES = run.LAB / "results/air"
run.MODELS["qwen"] = run.MODELS["small"].parent / lab_config.AIR_QWEN
gate1.PROMPT_CHARS = {m: gate1.PROMPT_CHARS[k] for m, k in inputs["request_lengths"].items()}
gate1.DECODE_TOKENS = {m: gate1.DECODE_TOKENS[k] for m, k in inputs["request_lengths"].items()}
gate2.SHORT_TOKENS["qwen"] = gate2.SHORT_TOKENS["mid"]
gate2.BARS = gate2_policy.bars(run.HZ)
BUDGET_US = lab_config.ACTIVE_BUDGET_US  # importing bench would swap in parity.py's prompt corpus
gate2.PATTERN = (BUDGET_US, 0, 0)
gate2.ROWS = [(name, gate2.PATTERN if name == "paced" else pattern, stream) for name, pattern, stream in gate2.ROWS]
with open("/proc/meminfo") as f:
    MEM_KIB = int(next(line for line in f if line.startswith("MemTotal:")).split()[1])
os.environ.setdefault("HK_SYSMEM", str(lab_config.heap_request(MEM_KIB * 1024)))
os.environ.setdefault("LLAMA_ARG_CACHE_RAM", "3072")    # as install.sh sets it, DOSSIER.md section 4.195
gate1.SERVER_ARGS = {key: ["--lazy-mode", "on"] for key in gate1.PROMPT_CHARS}

TURNS_ROUNDS = 3
TURNS_WAYS = [("off", (0, 0, 0)), ("governor", None)]


def turns(models):
    save_as = "gate2-decode-turns"
    gate0.serve()
    out = {"rounds": TURNS_ROUNDS, "block": "scroll", "models": {}}
    for model_key in models:
        body = {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]),
                "n_predict": gate1.DECODE_TOKENS[model_key], "ignore_eos": True, "cache_prompt": False}
        m = out["models"][model_key] = {name: {"prefill": [], "decode": []} for name, _ in TURNS_WAYS}
        with gate1.server(model_key, save_as, {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True):
            gate1.pace_set(*gate2.PATTERN)
            gate2.complete(run.PORT, {**body, "n_predict": 1}, False)  # learns the costs of each node
            with gate1.desktop("scroll"):
                for _ in range(TURNS_ROUNDS):
                    for name, pattern in TURNS_WAYS:
                        with gate2.route(pattern, save_as) as port:
                            timings, _ = gate2.complete(port, body, False)
                        m[name]["prefill"].append(round(timings["prompt_per_second"], 2))
                        m[name]["decode"].append(round(timings["predicted_per_second"], 2))
                        print(model_key, name, m[name]["decode"][-1], flush=True)
                        run.save(save_as, out)
        for name, r in m.items():
            print(f"{model_key} {name:9s} decode median {statistics.median(r['decode']):.2f} {r['decode']}", flush=True)
    run.save(save_as, out)


BUDGETS_US = [3000, 8000]  # gate2.py's and the shipped one


def budgets(models):
    save_as = "gate2-budgets"
    ways = [("off", (0, 0, 0), None), *((f"governor {b // 1000} ms", None, b) for b in BUDGETS_US)]
    gate0.serve()
    out = {"rounds": TURNS_ROUNDS, "block": "scroll", "budgets_us": BUDGETS_US, "models": {}}
    for model_key in models:
        m = out["models"][model_key] = {name: [] for name, _, _ in ways}
        with gate1.server(model_key, save_as, {"GGML_VK_QUEUE_PRIORITY_LOW": "1"}, paced=True) as srv:
            gate1.pace_set(*gate2.PATTERN)
            gate2.complete(run.PORT, {"prompt": run.prompt_text(gate1.PROMPT_CHARS[model_key]), "n_predict": 1,
                                      "cache_prompt": False}, False)  # learns the costs of each node
            with gate1.desktop("scroll"):
                for _ in range(TURNS_ROUNDS):
                    for name, pattern, budget_us in ways:
                        if budget_us:
                            gate2.PATTERN = (budget_us, 0, 0)  # the governor's --budget-us
                        with gate2.route(pattern, save_as) as port:
                            r = gate2.request(model_key, srv, port, False)
                        m[name].append(r)
                        gate2.show(name, r, {})
                        run.save(save_as, out)
        print(f"\n== {model_key} / scroll, {TURNS_ROUNDS} rounds", flush=True)
        for name, rs in m.items():
            cols = []
            for phase in ("prefill", "decode"):
                worst = [min(r[phase]["gears_fps_windows"], default=0.0) for r in rs]
                cols.append(f"{phase} {statistics.median(r[phase]['tok_s'] for r in rs):6.1f} t/s, worst FPS "
                            + ", ".join(f"{w:.0f}" for w in worst))
            print(f"{name:16s} " + " | ".join(cols), flush=True)
    gate2.PATTERN = (BUDGET_US, 0, 0)
    run.save(save_as, out)


def main():
    args = sys.argv[1:]
    if args[:1] == ["turns"]:
        turns(args[1:] or list(gate1.PROMPT_CHARS))
        return
    if args[:1] == ["budgets"]:
        budgets(args[1:] or ["qwen"])
        return
    sys.argv = ["gate2.py", *(args or gate1.PROMPT_CHARS)]
    gate2.main()


if __name__ == "__main__":
    main()
