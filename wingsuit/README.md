# Wingsuit · Experimental

Push-to-talk guidance and pointer control for Plasma 6 on Wayland. **Not qualified on a live desktop.** No service, installation, model download or microphone at login. No Pi or omp access. The local model must already be loaded and support images. Busy means try again, not a queue; the idle check cannot reserve the slot.

## Installer

On the 64 GB Mac, run `./install.sh --local` from the current `~/a3i` checkout for an unreleased build. Answer **Y** to **Install Wingsuit?**. The installer adds Fedora dependencies, checks or fetches the two Qwen4 shards, stages a separate `Qwen4-Wingsuit` alias and builds the companion. Nothing starts listening. Load **Qwen4-Wingsuit** from the widget, then **Open Wingsuit**. The existing Qwen4 text entry remains text-only.

`deps/wingsuit-assets` holds verified speech assets and the cached projector. The installer can reuse files from `LLAMATALK_MODELS` or llamatalk's shared directory without changing either. The CPU kit is the pinned llamatalk v0.1.0 archive plus its separately pinned speech client. Before publication of that client, keep the matching `../llamatalk` checkout beside a3i. `uninstall.sh` removes the build and private cache with `deps`, not the router models or their links.

## Private build

Use a trusted [llamatalk](https://github.com/mercurious/llamatalk) checkout with its pinned ARM64 CPU outputs. Requires Bash, CMake, Qt 6 Quick and development files, KDE LayerShell QML, Python 3 with PyGObject and Pillow, GLib/Gio, AT-SPI, GStreamer (App, Video, PipeWire and videoconvert), KDE portals, libei 1.6, `pactl`, `parec` and `pacat`. From a3i:

```sh
T=$(mktemp -d)
(cd ../llamatalk && build/stage.sh "$T/llamatalk" build/work/b-llama/bin/llama-server build/work/b-pocket/tts-server)
wingsuit/build.sh "$T/llamatalk" "$T/app"
python3 -B wingsuit/check.py "$T/app"
"$T/app/a3i-wingsuit" --render "$T/views"
```

These checks need neither weights nor access to your desktop. Omitting the output directory builds `deps/wingsuit`; only that location under `~/a3i` enables **Open Wingsuit** in the widget. Close the companion before rebuilding. Run `a3i-wingsuit` from the output directory for the default governor (8088); `--preview` uses only the private governor (18735). Closing the widget does not end sharing.

Plasma needs the installed Wingsuit desktop entry to grant global shortcuts, even for command-line launches. The installer registers it for the current user. To repair the entry for an existing `deps/wingsuit` build, run `python3 -B wingsuit/register.py` and reopen Wingsuit. Allow a global **Stop** binding in the shortcut dialog; without one only guidance is available.

## Before sharing

The four speech assets must already pass `"$T/llamatalk/models.sh" check asr tts` in the shared directory or `LLAMATALK_MODELS`. Both CPU servers run only for the session, on loopback ports 8091 and 8093, separate from the model router. The default microphone must not be a monitor or loopback. English only.

For a private speech setup, use the bundled manifest. The `fetch` line downloads missing weights from Hugging Face; run it only with approval. To reuse existing files, link them by their manifest names in `$LLAMATALK_MODELS` first. Scope the helper’s directory pointer to the test, not the desktop. Keep the exported variable in the shell launching Wingsuit.

```sh
export LLAMATALK_MODELS="$T/speech"
XDG_CONFIG_HOME="$T/test-config" "$T/app/llamatalk/models.sh" fetch --dir "$LLAMATALK_MODELS" asr tts
"$T/app/llamatalk/models.sh" check asr tts
```

**Wingsuit shares this display with your local model. Spoken requests and replies can appear on the local dashboard. Conversation state may be saved when disk caching is on. This uses the model’s current slot.** Check the displayed cache limit. `autoload=false` does not disable observation or saving. The governor’s `--no-texts` setting still applies. Wingsuit does not write recordings, frames or transcripts. Choose a display without sensitive information.

- **Share display** permits guidance only. Hold **Ask** while speaking, then release. The outline is not a click. Move the strip to the other edge if it covers the control. Shortcut labels show what the portal actually bound.
- **Share and control** requires one display and a global Stop binding. **Hold to ask** still cannot act. **Hold to act** permits up to six steps in 120 seconds, only inside one identified active window. Only a unique accessible tab or explicit collapsed submenu expansion can proceed automatically. For other actions, inspect the outline, app, request and proposed effect. **Confirm once** expires after 30 seconds. Cancel if anything is wrong. Screen text and spoken yes cannot confirm. Credentials, permissions and security prompts are manual.
- **Stop** interrupts the task and audio, not a click already delivered or necessarily the server’s computation. Another hold starts a new turn. A visual click alone cannot establish success. **End sharing** closes the session. Lock, suspend and loss of the desktop session require fresh consent. Pixel changes, stale frames, inaccessible controls and ambiguous matches can stop a task even on a working desktop.

**Confirm once** checks the same active window, control, request and display mapping. Both named actions and image-only clicks require identical pixels in the marked area and a 160-logical-pixel border, clipped to the display. Changes farther away can go unnoticed. Cancel if the surrounding task or destination has changed.

**“Open the selected folder”** in Dolphin is a separate confirmed double-click on a double-click desktop. Select one ordinary folder in the file list. Wingsuit checks its accessible name and English folder type, rejects links and multiple selections, and shows the double-click explicitly. Check the outline before confirming: the click goes to its centre. A changed caption and the matching destination in the same file list are required for a verified result. No automatic retry.

Delegation needs the target application to expose its active window through desktop accessibility (AT-SPI). Plasma has no switch for it: at-spi2-core 2.62 starts its bus with `IsEnabled` false. The installer asks whether to turn it on; `wingsuit/accessibility.sh on` does it later, now and at each login (a drop-in for `at-spi-dbus-bus.service`), `off` undoes it and `status` shows it. This is a desktop-wide setting that lets other local accessibility clients inspect controls too. Wingsuit itself never turns it on, and the installer does so only on an answer at the terminal, never with `-y` or `--auto`. Apps started before it was turned on may need a restart. Focus the target window first; a global hold shortcut lets you keep focus there.

## Supervised acceptance only

No live acceptance or benchmark is implied by a successful build. Get separate approval before using hardware, model downloads or a live preview. For speech, run `python3 -B test/test_speech.py --roundtrip "$T/llamatalk"` from llamatalk separately on Asahi and ROCKNIX with the same payload. Record the outcomes independently.

**Asahi, 2026-12-20:** the bundled CPU speech runtime passed on aarch64 Linux `7.3.4-dpalt6.asahi.fc45.aarch64+16k`. The in-memory transcript contained “blue” and “button” before and after interrupting a separate speech stream. Neither port had a listener after exit. This does not test the microphone, speaker, vision, desktop control or ROCKNIX.

The two Qwen4 shards **do not include vision**. Leave `Qwen4-35B-A3B-GGUF` unchanged: short offload requires exactly two GGUFs. In a fresh temporary home `$P`, put absolute links to both `Qwen4-35B-A3B-UD-Q4_K_XL-0000{1,2}-of-00002.gguf` shards in `models/Qwen4-Wingsuit/` beside the [matching mmproj-F16.gguf](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/blob/3260a77d6f04ad2a5b227b1915b6a1d148140fad/mmproj-F16.gguf) (899283200 bytes, SHA-256 `3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6`). Ordinary pacing only. This projector passed the public Dashboard check on Asahi (../DOSSIER.md §4.118); live screen guidance and control remain unverified.

Use the 64 GB M1 Max with preemption, matching private continuity manifest, no competing worker or run, Reduce Motion on and both dashboards open in Tern. Do not bypass preview guards. Scope `HOME` to the preview alone:

```sh
HOME="$P" BENCH_GOVERNOR="$PWD/deps/b7/gov-continuity/release/a3i-governor" lab/a3i-preview --continuity
# In a second terminal with the same T:
curl -fsS -H 'Content-Type: application/json' -d '{"model":"Qwen4-Wingsuit"}' http://127.0.0.1:18735/models/load
# The load response accepts the request; it does not mean the worker is ready.
PYTHONPATH=lab python3 -B -c 'import b7_router as r; r.model_state(r.GOV, "Qwen4-Wingsuit", "loaded")'
python3 -B wingsuit/check.py "$T/app" --preview-image plasmoid/screenshots/popup-dark.png
```

Stop if the answer misses the second header icon. Only then try `"$T/app/a3i-wingsuit" --preview` on disposable tabs and a reversible checkbox. Require two verified tab selections and no checkbox change before one explicit confirmation. Check Cancel, motion, denial, Stop, takeover, a harmless visual target, fractional scale, second-display refusal and cleanup. Test widget launch only in a separate Plasma session. Stop on the first new GPU halt, fault, timeout or OOM. A benchmark needs its own approval (../DOSSIER.md §13.4–13.5).
