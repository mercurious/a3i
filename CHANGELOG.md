# Changelog

What changed for someone running a3i, newest first. Measurements and their rationale are in
`DOSSIER.md`; `./install.sh` (or the install line in `README.md`) brings an installation up to
the newest entry.

## 2026-12-11

### Added

- **Updating.** Running `install.sh` again updates an installation: it moves `~/a3i` to the
  newest revision, goes on with that revision's installer, re-applies patches that changed,
  rebuilds from scratch when the way `llama-server` is built changed, and restarts both
  services. A checkout with local changes is built as it is.
- **Large models keep their weights in RAM.** For a model of 12 GiB or more the GPU reads the
  prompt and the CPU writes the answer; smaller models stay all on the GPU. On the M1 Max this
  read the prompt at 158% (Inkling-2-Mini, 17.6 GB) and 148% (Qwen4-35B-A3B, 36 GB) of the
  earlier speed, with generation at 106% and 95%, at the same frame rate (`DOSSIER.md` §4.16).
  `A3I_HYBRID_MIN_GB` in `systemd/a3i-llama.service` moves the line; 0 turns it off. Such a
  model does not have to fit the GPU's heap of half of RAM: Qwen4-35B-A3B runs under the
  service on 64 GB.
- `lab/parity.py hybrid` and `hybrid-clang`: the measurements behind that, beside the macOS
  comparison of §4.15.

### Changed

- `llama-server` is built with clang and LLVM's OpenMP, with a CPU backend per ARM feature
  level. The installer adds the packages `clang` and `libomp-devel`.
- The services are restarted at the end of every `install.sh` run, which unloads the loaded
  model.
- `install.sh` clones the repository before it asks about the kernel argument.

### Fixed

- A second `install.sh` run no longer forgets which packages the first one installed, so
  `uninstall.sh` still removes them.

### Updating from before this entry

Use the install line from `README.md`, or run `~/a3i/install.sh` twice: the copy on disk
finishes its first run with the old steps.
