# Memories for omp, by a local model

Optional. omp saves each conversation's transcript by itself, as it goes and on quit. This service
reads what you typed in them, asks a model behind the governor what is worth keeping, and saves that
as memories in the same project, through omp. Foreground work goes first: a job waits while a model
is in use, and replaces a loaded model only after five minutes without requests.

## Set up

```sh
omp config set mnemopi.llmMode none      # omp keeps saving and recalling, and calls no model
ln -s ~/a3i/systemd/a3i-memory.service ~/.config/systemd/user/
systemctl --user daemon-reload && systemctl --user enable --now a3i-memory
```

Needs omp with `memory.backend: mnemopi` and per-project banks (its default), and the model the unit
names. `systemctl --user disable --now a3i-memory` and `omp config set mnemopi.llmMode smol` undo it.
Transcripts from before the first start are left alone.

## What is kept

The model sorts every statement: lasting facts, preferences, standing rules and dated events are
kept; one-off requests, questions and ideas, and passing status are not. A memory is an ordinary omp
memory with the source `a3i-memory`: `recall` finds it, `memory_edit` corrects or forgets it.

## When omp updates

Nothing of a3i runs inside your omp sessions or links to omp's code. The service relies on the
transcript rows, the `llmMode` setting and the documented `ctx.memory.save`, and tries all three on
every new omp binary before using it (about a second, in a throwaway home, without a model). If one
has changed it pauses: the panel says so, omp goes on saving and recalling, and the jobs wait for an
omp or a3i that fits. omp can trim a transcript once it is a day old, so a longer pause can lose the
memories of that day, not the conversation file.

`worker.py --qualify` tries the installed omp by hand. `journalctl --user -u a3i-memory` never holds
your words. `~/.local/state/a3i/memory.db` records which transcripts are done and holds an answer
only until it is saved.
