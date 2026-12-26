# MiLE: Model-in-the-Loop Engineering

The **resident model** (the local model that works in the environment) has a feedback loop with the
**builder model** (the agent that changes that environment). The builder gives the resident a command
line onto its own environment, parameters and telemetry, so that its feedback is informed. The builder
checks that feedback and builds from it; the owner decides.

It is worth doing because the resident meets problems that neither the owner nor the builder foresaw.

## The builder's part

1. **Give it eyes.** A small, read-only command that prints a few lines of plain text: here `a3i`,
   `a3i size PATH`, `a3i health` and `a3i boot` (`bin/a3i`), over the governor's `/a3i/requests` and
   `/a3i/status` and the system's own files. A check that could not run says so; it never reads as ok.
   This is beside its ordinary tools, `read` and `bash`, not in place of them.
2. **Make sure it looks.** A command that is only mentioned goes unused. Put the instruction where the
   harness describes its tools (`harnesses/pi/a3i.js`), then watch what the model types first.
3. **Give it real work**, with a test of done that does not depend on its own report. The brief says
   what is wanted, where to look, and what counts as done. If the work is about a project, include a
   map of it in a few lines.
4. **Interview it.** What got in the way? What could you not see? What would have changed your next
   action? What would prove your proposal wrong? Ask before naming your own solution. Have it use its
   tools before it answers; an opinion given without looking is a guess.
5. **Check every claim** against logs, source and outcomes. Return the corrections and ask again.
6. **Change one thing**, on the owner's word, and repeat the same work. Record failures too.
7. **Close the loop.** Tell the resident what was checked, decided and built from its feedback. It
   starts each session without that, so put it in the next brief.

## Limits

- The resident has a voice in the design. It is never the judge of its own performance, and never makes
  a standing rule: one turned a single approval into a permission (§16.22).
- Its account of a gap is a lead, not a finding. It also invents commands and causes (§16.24, §16.25).
- A check that must not be skipped belongs in code, not in an instruction (§16.23, §16.25).
- Interviews and trials are runs: they need the owner's go (`AGENTS.md`).

## What it has surfaced here

| Resident | What came out | What was built |
|---|---|---|
| Gemma-4-E4B, 8 GB Air | It could not see its own window or a folder's size; `ls -R` had cost 17,950 tokens (§16.24) | `a3i`, `a3i size`, a cap on tool results in Pi |
| Gemma-4-E4B, as sysop | It reported a check that had failed to run as passed, and blamed other programs for its own memory (§16.25) | `a3i health`, a memory line in `a3i` |
| Qwen4-35B-A3B, memory writer | "Yes, push it" means nothing without the assistant's turn before it (§16.22) | The worker shows it that turn (§16.23) |
| Gemma-4-E4B, reviewing this page | Nothing here said what a brief holds or what carries over between sessions (§16.35) | Step 7, and the brief in step 3 |

`§` means `DOSSIER.md`. Method and measure in full: §16.1. Every experiment: §16.2 onward.
