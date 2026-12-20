#!/usr/bin/env bash
# Called by install.sh with the same two pinned shard records used by --models qwen4.
set -euo pipefail
umask 077
src=$(cd "$(dirname "$0")" && pwd)
root=${src%/*}
cache=$root/deps/wingsuit-assets
alias_dir=$HOME/models/Qwen4-Wingsuit
say() { printf 'a3i: Wingsuit: %s\n' "$*"; }
die() { say "$*" >&2; exit 1; }
[[ $# == 3 && ( $1 == 1 || $1 == update ) ]] || die 'use install.sh --wingsuit'
mode=$1
shift
if [[ $mode == update ]]; then
    # No unattended weight downloads, alias changes or speech startup.
    exec "$src/build.sh" "$root/deps/wingsuit/llamatalk"
fi

verify() {
    local digest
    [[ -f $1 && $(stat -Lc %s "$1") == "$2" ]] || die "missing or wrong size: $1"
    digest=$(sha256sum <"$1")
    [[ ${digest%% *} == "$3" ]] || die "wrong SHA-256: $1"
}

# Never merge an unrelated model or replace a user's weights. An install
# interrupted after publication can be rerun without modifying the alias.
shards=()
for record in "$@"; do
    read -r size hash rel <<<"$record"
    path=$HOME/models/$rel
    say "checking ${path##*/}"
    verify "$path" "$size" "$hash"
    shards+=("$path")
done
projector=mmproj-F16.gguf
projector_sha=3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6
if [[ -e $alias_dir || -L $alias_dir ]]; then
    [[ -d $alias_dir && ! -L $alias_dir ]] || die "unexpected path: $alias_dir"
    files=("$alias_dir"/*.gguf)
    (( ${#files[@]} == 3 )) || die "unexpected content in $alias_dir"
    for path in "${shards[@]}"; do
        [[ $alias_dir/${path##*/} -ef $path ]] || die "unexpected shard in $alias_dir"
    done
    verify "$alias_dir/$projector" 899283200 "$projector_sha"
fi

mkdir -p "$cache"
work=$(mktemp -d "$cache/.setup.XXXXXXXX")
staging=''
cleanup() {
    rm -rf -- "$work"
    if [[ -n $staging ]]; then rm -rf -- "$staging"; fi
}
trap cleanup EXIT

# A local source is a candidate, not a trust boundary. Pin even the bytes
# copied from an existing kit. Never write to llamatalk's shared directory.
asset() {
    local name=$1 size=$2 sha=$3 url=$4 local_file=${5:-}
    local dest=$cache/$name part=$cache/.$name.part
    say "checking $name"
    if [[ -e $dest || -L $dest ]]; then
        verify "$dest" "$size" "$sha"
        return
    fi
    [[ ! -L $part && ( ! -e $part || -f $part ) ]] || die "unexpected path: $part"
    if [[ -n $local_file && -f $local_file ]]; then
        cp --reflink=auto --remove-destination -- "$local_file" "$part"
    elif [[ ! -f $part || $(stat -c %s "$part") != "$size" ]]; then
        say "downloading $name"
        curl -q --fail --location --proto '=https' --progress-bar --continue-at - \
            --max-filesize "$size" --output "$part" "$url" || die "download failed: $name; rerun to resume"
    fi
    verify "$part" "$size" "$sha"
    mv -nT "$part" "$dest"
    [[ ! -e $part ]] || die "not replacing $dest"
}

# The published ARM64 kit supplies the exact CPU binaries used in the
# roundtrip. Its release predates the shared Python module, pinned separately.
kit=llamatalk-0.1.0-aarch64.tar.gz
rev=5816e2cfbf275bb739b5383836582bf86ee08998
sibling=${root%/*}/llamatalk
asset "$kit" 9040265 8b63145e1ebbc07d1fbb954a6b5916f794c0381dc131a5e54670bc6a43b8fedc \
    "https://github.com/mercurious/llamatalk/releases/download/v0.1.0/$kit" "$sibling/dist/$kit"
asset llamatalk.py 13501 ec18294cf5622d1c4a5f65da348debfb3bcd233bfe176bfcfd9e2a0c47f1f8df \
    "https://raw.githubusercontent.com/mercurious/llamatalk/$rev/llamatalk.py" "$sibling/llamatalk.py"
tar -xzf "$cache/$kit" -C "$work"
runtime=$work/llamatalk
cp "$cache/llamatalk.py" "$runtime/"
printf 'speech client %s\n' "$rev" >> "$runtime/BUILD.txt"
shared=$("$runtime/models.sh" path || true)
asr=https://huggingface.co/ggml-org/Qwen3-ASR-0.6B-GGUF/resolve/b98bf4381df3b400b929dcaff0dc83b6dafe221b
tts=https://huggingface.co/Serveurperso/pocket-tts-GGUF/resolve/b5a0115aee9658c110d747debb03edd548c4b9c7
while read -r base name size sha; do
    asset "$name" "$size" "$sha" "$base/$name" "${shared:+$shared/$name}"
done <<EOF
$asr Qwen3-ASR-0.6B-Q8_0.gguf 804749536 05c9e10cecb37f6fc0cac0e786195dba82f12c15021f0b8a09473dbf3b6f090d
$asr mmproj-Qwen3-ASR-0.6B-Q8_0.gguf 214392544 3b5e371a03e7d14bc1b5a66f38ff3c5eec3a99b3f96deb72b3814da9adafb16d
$tts pocket-tts-english_2026-09-Q8_0.gguf 138498080 1c91f8cd54efd089236737a338e998b9cd1bc9c3b1d6bc5bd038a99f2527deba
$tts pocket-tts-english_2026-09-voices.gguf 170216576 574ac6ad22991a8c94937da870a962b48dfcce2c1c33276785a3383d538404ff
EOF
LLAMATALK_MODELS=$cache "$runtime/models.sh" check asr tts
if [[ ! -d $alias_dir ]]; then
    asset "$projector" 899283200 "$projector_sha" \
        "https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/3260a77d6f04ad2a5b227b1915b6a1d148140fad/$projector"
    staging=$(mktemp -d "$HOME/models/.wingsuit.XXXXXXXX")
    ln -s "${shards[@]}" "$staging/"
    cp --reflink=auto "$cache/$projector" "$staging/"
    mv -nT "$staging" "$alias_dir"
    [[ ! -d $staging ]] || die "not replacing $alias_dir"
    staging=''
fi
"$src/build.sh" "$runtime"
