#!/usr/bin/env python3
"""Throwaway: conversation turns through the lab governor for the slot cache smoke test."""
import json, sys, time, urllib.request

GOV = "http://127.0.0.1:18735"
GEMMA = "gemma-4-E4B_q4_0-it"
INKLING = "Inkling-2-Mini-GGUF"
TEXT = open("/home/dave/a3i/DOSSIER.md").read().split("### 4.33")[1].split("### 4.34")[0]
TEXT = (open("/home/dave/a3i/DOSSIER.md").read().split("## 12. Delivery plan")[1][:12000] + "\n\n" + TEXT)


def post(path, body=None, method="POST"):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(GOV + path, data=data, method=method, headers={"content-type": "application/json"})
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=900) as r:
        out = json.loads(r.read() or b"null")
    return out, time.monotonic() - t0


def chat(model, messages, max_tokens=96):
    out, wall = post("/v1/chat/completions", {"model": model, "messages": messages, "temperature": 0, "seed": 1,
                                              "max_tokens": max_tokens, "reasoning_effort": "none"})
    t = out.get("timings", {})
    reply = out["choices"][0]["message"]["content"]
    print(f"  {model}: wall {wall:.2f}s prompt_n {t.get('prompt_n')} cache_n {t.get('cache_n')} "
          f"prompt_ms {t.get('prompt_ms', 0):.0f} predicted_n {t.get('predicted_n')}", flush=True)
    return reply, wall, t


def convo():
    m = [{"role": "system", "content": "You are a terse assistant."},
         {"role": "user", "content": TEXT + "\n\nSummarize section 4.33 in two sentences."}]
    r1, *_ = chat(GEMMA, m)
    m += [{"role": "assistant", "content": r1}, {"role": "user", "content": "What was the time to first token after restore?"}]
    r2, *_ = chat(GEMMA, m)
    m += [{"role": "assistant", "content": r2}, {"role": "user", "content": "Name the three tables of that section."}]
    return m


def main():
    step = sys.argv[1]
    if step == "full":
        print("A-C: cold, warm, warm turn 3")
        m = convo()
        r3w, w3w, _ = chat(GEMMA, m)
        json.dump({"m": m, "r3w": r3w}, open("/tmp/a3i-slot-test/convo.json", "w"))
        print("D: switch to Inkling (saves gemma)")
        chat(INKLING, [{"role": "user", "content": "hi"}], 8)
        print("E: back to gemma, turn 3 restored")
        r3r, w3r, _ = chat(GEMMA, m)
        print("  restored reply == warm reply:", r3r == r3w)
        print("F: switch away, clear, back cold")
        chat(INKLING, [{"role": "user", "content": "hi"}], 8)
        print("  clear:", post("/a3i/slots", method="DELETE")[0])
        r3c, w3c, _ = chat(GEMMA, m)
        print("  cold reply == warm reply:", r3c == r3w)
    elif step == "t3":
        c = json.load(open("/tmp/a3i-slot-test/convo.json"))
        r, *_ = chat(GEMMA, c["m"])
        print("  reply == warm reply:", r == c["r3w"])
    elif step == "status":
        req = urllib.request.urlopen(GOV + "/a3i/status")
        print(json.loads(req.read())["slot_cache"])


main()
