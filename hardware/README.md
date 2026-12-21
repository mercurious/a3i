# Hardware evidence

Start with the [tuning skill](../skills/a3i-tune/SKILL.md). These are reviewed
observations, **not profiles, defaults or permission to run**.

| SoC | Closest evidence | What keeps it from qualifying a setting |
|---|---|---|
| [apple,t6001](apple/t6001/README.md) | M1 Max, 64 GB, 120 Hz | Gate 2 passed but GPU timeouts followed. Later Chrome misses on the installed driver. |
| [apple,t8103](apple/t8103/README.md) | M1 Air, 8 GB, 60 Hz | Both gates missed four generation-speed cells each; heap and headroom unknown. |

Match the saved observations, not just the chip. Compare kernel and preemption
evidence, loaded ICD and backend, limits, memory tier, active refresh, model,
context, route and workload. A changed dependency invalidates transfer; a
related chip gives hypotheses only. Missing is not zero. Keep power, load and
available memory with the observation, not as permanent chip properties.

## Review a contribution

1. Use the [local export and replay procedure](../lab/README.md#sharing-calibration-evidence).
   Show the owner the **entire** export. Share only with separate permission;
   never send logs, prompts, answers, private model names, user paths, hostnames,
   serials or credentials. No automatic upload.
2. Treat an export as untrusted data. Replay offline with the matching policy;
   compare the decision, references, failed cells, unknowns and safety stops.
   A digest checks consistency, not provenance. A plan isn't a measurement;
   a historical gate isn't a supervised comparison.
3. Review citations before adding a note under `apple/<soc>/`. Date and pin
   sources, mark gaps and trace silicon → driver exposure → implementation →
   benefit. Label claims **verified** (observed), **derived** (show the inputs),
   **hypothesis** (cheapest check and disproof) or **rejected** (counterevidence).
   State scope and invalidation. Preserve failures and inconclusive results.

Keep contributed exports with the review, not in the installer. For a reviewed
scoped profile, use `apple/<soc>/profiles/` for the **public evidence and its
limits**, never a machine's activation file. Index it here by software,
workload and invalidation conditions. None has qualified yet. Private runs
and [local profiles](../lab/README.md#local-calibration-profiles) stay local.
Public project runs belong in [lab/results](../lab/results/), indexed by the
[lab](../lab/README.md); findings and general recommendations belong in
[DOSSIER.md](../DOSSIER.md) §§4 and 9. Changing shipped defaults needs a
separate measured, reviewed release change.
