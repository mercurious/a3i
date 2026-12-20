#!/usr/bin/env bash
# Build beside a private copy of the CPU runtime. Never replace a foreign tree.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
die() { echo "a3i: $*" >&2; exit 1; }
(( $# == 1 || $# == 2 )) || die 'usage: wingsuit/build.sh RUNTIME [OUT]'
runtime=$(realpath -e "$1")
target=${2:-$src/../deps/wingsuit}
[[ ! -L $target ]] || die 'output must not be a link'
out=$(realpath -m "$target")
# An unattended rebuild reads the installed kit before swapping the owned tree.
[[ $out != / && ( $runtime/ != "$out/"* || $runtime == "$out/llamatalk" ) &&
    $src/ != "$out/"* && $out/ != "$runtime/"* ]] || die 'overlapping directories'
if [[ -e $out ]]; then
    [[ -d $out ]] || die 'not a directory'
    if [[ -n $(ls -A "$out") ]]; then
        [[ -f $out/.wingsuit && ! -L $out/.wingsuit && $(<"$out/.wingsuit") == a3i-wingsuit-v1 && -x $out/a3i-wingsuit ]] || die 'not a Wingsuit build'
    fi
fi
files=(bin/llama-server bin/tts-server models.sh models.txt llamatalk.py BUILD.txt VERSION LICENSE THIRD_PARTY.md README.md)
for file in "${files[@]}"; do
    [[ -s $runtime/$file && -f $runtime/$file && ! -L $runtime/$file ]] || die "missing regular file: $file"
done
for file in bin/llama-server bin/tts-server models.sh; do
    [[ -x $runtime/$file ]] || die "not executable: $file"
done
for file in bin/llama-server bin/tts-server; do
    LC_ALL=C readelf -h "$runtime/$file" | grep -E 'Machine: +AArch64' >/dev/null || die "not ARM64: $file"
done
bash -n "$runtime/models.sh"
grep -aFq 6c7a87f "$runtime/bin/llama-server" || die 'unexpected ASR binary'
grep -aFq e621509 "$runtime/bin/tts-server" && grep -aFq PT_THREADS "$runtime/bin/tts-server" || die 'unexpected TTS binary'
grep -Fxq 'llama.cpp 6c7a87f7e5e5cd75b8a641c3471f2dee84a6ed17 (unpatched, CPU only)' "$runtime/BUILD.txt" || die 'incompatible llama.cpp'
grep -Fxq 'pockettts.cpp e6215096f35cdb4c81c6be452ce7b31225fed8ff (+ pockettts-pt-threads.patch)' "$runtime/BUILD.txt" || die 'incompatible pockettts.cpp'
python3 -IB - "$runtime" <<'PY'
import ast, pathlib, sys
root = pathlib.Path(sys.argv[1])
module = ast.parse((root / 'llamatalk.py').read_text())
names = {n.name: n for n in module.body if hasattr(n, 'name')}
if not {'Speech', 'SpeechCancelled', 'SpeechError', 'local_speech'} <= names.keys() or not {'cancel', 'transcribe', 'speak'} <= {n.name for n in names['Speech'].body if hasattr(n, 'name')}:
    sys.exit('incompatible speech client')
if 'cancel_event' not in {arg.arg for arg in names['local_speech'].args.kwonlyargs}:
    sys.exit('speech startup is not interruptible')
rows = [s.split() for s in (root / 'models.txt').read_text().splitlines() if s.strip()]
if sorted((r[0], r[-1]) for r in rows if r[0] in ('asr', 'tts')) != [
        ('asr', 'Qwen3-ASR-0.6B-Q8_0.gguf'), ('asr', 'mmproj-Qwen3-ASR-0.6B-Q8_0.gguf'),
        ('tts', 'pocket-tts-english_2026-09-Q8_0.gguf'), ('tts', 'pocket-tts-english_2026-09-voices.gguf')]:
    sys.exit('incompatible speech manifest')
PY
mkdir -p "$(dirname "$out")"
work=$(mktemp -d "$out.build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cmake -S "$src" -B "$work/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$work/build" --target a3i-wingsuit
app=$work/app
mkdir -p "$app/llamatalk/bin"
for file in "${files[@]}"; do cp "$runtime/$file" "$app/llamatalk/$file"; done
cp "$work/build/a3i-wingsuit" "$src"/{Wingsuit.qml,controller.py,audio.py,model.py,policy.py,pointer.py,desktop.py,turn.py} "$app/"
echo a3i-wingsuit-v1 > "$app/.wingsuit"
if [[ -d $out ]]; then mv -T "$out" "$work/old"; fi
if ! mv -T "$app" "$out"; then
    if [[ -d $work/old ]]; then mv -T "$work/old" "$out"; fi
    exit 1
fi
