"""One held microphone or one streaming reply. Public calls and callbacks run on GLib."""

import contextlib
import json
import re
import select
import signal
import subprocess
import threading
import time

from gi.repository import GLib
from llamatalk import SpeechError


_MISSED = "I didn’t catch that"
_MIC = "Check your default microphone and try again"
_RAW = ("--raw", "--format=s16le", "--channels=1", "--latency-msec=50")


def _pactl(*args):
    return subprocess.run(("pactl", *args), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, check=True, timeout=2).stdout


def _microphone():
    name = _pactl("get-default-source").decode().strip()
    return _select_microphone(name, json.loads(_pactl("--format=json", "list", "sources")))


def _select_microphone(name, sources):
    for source in sources:
        if not name or source["name"] != name:
            continue
        props = source["properties"]
        # pactl can report the monitored sink's name in monitor_source
        # (empty for microphones), rather than a monitor_of_sink index.
        media = props.get("media.class")
        if media is not None and media not in ("Audio/Source", "Audio/Source/Virtual"):
            break
        if not media and "monitor_source" not in source and "monitor_of_sink" not in source:
            break
        if source["mute"] or any(source.get(key) not in (None, "", "n/a", 0xffffffff)
                                 for key in ("monitor_source", "monitor_of_sink")):
            break
        # PipeWire loopbacks may expose themselves as ordinary sources, not sink monitors.
        labels = (name, source["description"], source["driver"], props.get("device.class", ""),
                  props.get("node.name", ""), props.get("node.description", ""),
                  props.get("device.name", ""), props.get("alsa.card_name", ""))
        if re.search(r"monitor|loop[ ._-]*back|stereo[ ._-]*mix", " ".join(labels), re.I):
            break
        return name, source["index"], props.get("object.serial")
    raise OSError(_MIC)


def _audible(pcm):
    # At least two 20 ms windows above about -50 dBFS, discounting DC offset.
    samples = memoryview(pcm).cast("h")  # little-endian Asahi
    loud = 0
    for start in range(0, len(samples) - 319, 320):
        block = samples[start:start + 320]
        if 320 * sum(x * x for x in block) - sum(block) ** 2 >= (320 * 100) ** 2:
            loud += 1
            if loud == 2:
                return True
    return False


class Audio:
    def __init__(self, speech):
        self.speech = speech
        self._lock = threading.Lock()
        self._turn = None
        self._held = False
        self._proc = None
        self._closed = False

    def cancel(self):
        with self._lock:
            if self._turn is None:
                return
            self._turn.set()
            self._turn = None
            self._held = False
            if self._proc is not None:
                self._proc.kill()  # never drain queued playback on interruption
                self._proc = None
        self.speech.cancel()

    def close(self):
        self._closed = True
        self.cancel()

    def down(self, listening, failed, result):
        if self._closed or self._held:
            return
        self.cancel()
        self._turn = threading.Event()
        self._held = True
        threading.Thread(target=self._record, args=(self._turn, listening, failed, result)).start()

    def up(self):
        with self._lock:
            if self._held:
                self._held = False
                if self._proc is not None:
                    self._proc.kill()

    def speak(self, text, done):
        if self._closed:
            return
        self.cancel()
        self._turn = threading.Event()
        threading.Thread(target=self._play, args=(self._turn, text, done)).start()

    def _notify(self, turn, callback, *args, first_sample=False):
        def deliver():
            if self._turn is turn and (not first_sample or self._held):
                if not first_sample:
                    self._held = False
                    self._turn = None
                callback(*args)
            return GLib.SOURCE_REMOVE

        GLib.idle_add(deliver)

    @contextlib.contextmanager
    def _device(self, turn, command, recording=False):
        # Serialize admission with release/Stop. All pipe traffic and waits are off-loop.
        with self._lock:
            if turn.is_set() or (recording and not self._held):
                raise InterruptedError
            self._proc = proc = subprocess.Popen(
                command, stdin=subprocess.DEVNULL if recording else subprocess.PIPE,
                stdout=subprocess.PIPE if recording else subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, bufsize=0)
        with proc:
            try:
                yield proc
            finally:
                proc.kill()
                with self._lock:
                    if self._proc is proc:
                        self._proc = None

    def _record(self, turn, listening, failed, result):
        pcm = bytearray()
        try:
            source = _microphone()
            command = ("parec", *_RAW, "--rate=16000", f"--device={source[0]}",
                       "--property=node.dont-reconnect=true", "--property=node.dont-move=true")
            with self._device(turn, command, recording=True) as proc:
                last_sample = time.monotonic()
                while True:
                    if not select.select([proc.stdout], [], [], 1 if pcm else 5)[0]:
                        raise OSError(_MIC)
                    chunk = proc.stdout.read(3200)
                    if not chunk:
                        break
                    last_sample = time.monotonic()
                    if not pcm:
                        self._notify(turn, listening, first_sample=True)
                    pcm.extend(chunk)
                    if len(pcm) >= 30 * 32000:
                        raise OSError(_MIC)
                # Release must not turn a disconnected or stalled stream into a request.
                if (proc.wait(timeout=1) != -signal.SIGKILL or self._held or turn.is_set()
                        or (pcm and time.monotonic() - last_sample >= 0.5)):
                    raise OSError(_MIC)
            if len(pcm) < 11200 or len(pcm) % 2 or not _audible(pcm):
                self._notify(turn, failed, _MISSED)
                return
            if turn.is_set() or _microphone() != source:
                raise OSError(_MIC)
        except InterruptedError:
            self._notify(turn, failed, _MISSED)
            return
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            self._notify(turn, failed, _MIC)
            return
        try:
            text = self.speech.transcribe(pcm, language="en", cancel_event=turn)
        except SpeechError:
            self._notify(turn, failed, "Couldn’t transcribe that")
            return
        self._notify(turn, result if text else failed, text or _MISSED)

    def _play(self, turn, text, done):
        try:
            with contextlib.closing(self.speech.speak(text, cancel_event=turn)) as chunks:
                chunk = next(chunks, None)
                if chunk is None:
                    return
                with self._device(turn, ("pacat", *_RAW, "--rate=24000")) as proc:
                    # The pipe provides backpressure. Never queue a second chunk in memory.
                    while chunk is not None:
                        pending = memoryview(chunk)
                        while pending:
                            if turn.is_set():
                                return
                            pending = pending[proc.stdin.write(pending):]
                        chunk = next(chunks, None)
                    proc.stdin.close()
                    proc.wait(timeout=5)
        except (OSError, subprocess.SubprocessError, SpeechError):
            pass  # the validated on-screen reply stands even without audio
        finally:
            self._notify(turn, done)
