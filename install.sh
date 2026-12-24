#!/usr/bin/env bash
# a3i installer.
#
#   curl -fsSL https://raw.githubusercontent.com/mercurious/a3i/main/install.sh | bash
#
# In order: check the machine and the tools; clone the repository to ~/a3i, where the systemd
# units look; fetch any selected models; put the kernel argument on every boot entry; apply patch/ to
# a pinned llama.cpp; build llama-server and the governor; enable both user services, with
# less context on a Mac with less than 28 GB of RAM, and restart them; install the Plasma
# panel widget and the router configuration for omp and Pi. uninstall.sh takes it out again.
#
# main is the release: every merge into it is the new one. Run it again to update: it moves
# the checkout forward to origin's main and hands over to that revision's installer, which
# moves llama.cpp if the pin moved, applies patches that changed, builds afresh if the build
# recipe changed, and restarts the services on the new binaries and units. It only ever moves
# forward: a checkout on another branch, with local changes or with commits origin's main does
# not have is built as it is.
#
# a3i-update.timer runs it as `install.sh --auto` after login and daily: the same update,
# only when main has moved, without a question or a password, and with the restart held back
# until it interrupts nobody. An update that needs root (new packages, the kernel argument)
# is left for a run from a terminal. --no-auto-update turns the timer off.
set -euo pipefail

# The timer can fire before Plasma imports the login PATH. Keep the caller's
# tool choices first, but let both dependency checks and builds find local tools.
if [[ :$PATH: != *":$HOME/.local/bin:"* ]]; then
    export PATH="$PATH:$HOME/.local/bin"
fi

ARGS=("$@")

PREEMPT_BIT=$((1 << 48))             # compute preemption, of asahi.debug_flags
KERNEL_ARG="asahi.debug_flags=$PREEMPT_BIT"
REPO=${A3I_REPO:-https://github.com/mercurious/a3i}
REF=${A3I_REF:-main}                 # the branch an installation follows
DIR=${A3I_DIR:-$HOME/a3i}
LLAMA_REPO=${A3I_LLAMA_REPO:-https://github.com/ggml-org/llama.cpp}
LLAMA_REF=${A3I_LLAMA_REF:-b13019}   # the tag patch/ applies to
LLAMA_SRC=${A3I_LLAMA_SRC:-}         # build from this llama.cpp tree instead of fetching one
TOKEN=${A3I_TOKEN:-}
MODELS=${A3I_MODELS:-}
# Downloads refused by the user. A handover's A3I_MODELS=none is only "do not ask again".
NO_MODELS=0
if [ "$MODELS" = none ] && [ -z "${A3I_REEXEC:-}" ]; then
    NO_MODELS=1
fi
WINGSUIT=${A3I_WINGSUIT:-}
LOCAL=${A3I_LOCAL:-0}
SLOT_CACHE=${A3I_SLOT_CACHE_GB:-}    # empty: leave the setting as it is
RAW_URL=${A3I_RAW_URL:-https://raw.githubusercontent.com/${REPO#*://}/main/install.sh}
AUTO_UPDATE=${A3I_AUTO_UPDATE:-}     # empty: leave the timer as it is (on for a new install)
QUIET_S=${A3I_QUIET_S:-600}          # --auto: seconds nobody is at the desktop before a restart
UPDATE_STATE=${XDG_STATE_HOME:-$HOME/.local/state}/a3i/update
UPDATE_FROM=${A3I_UPDATE_FROM:-}     # the commit this update started from
RELEASE=''                           # the commit being installed, once known

DO_DEPS=1 DO_KERNEL=1 DO_BUILD=1 DO_SERVICES=1 DO_WIDGET=1 CHECK=0 YES=0 AUTO=0
DIED=''
DO_HARNESSES=${A3I_HARNESSES:-1}
declare -A harness_sha=([omp]='' [pi]='' [pi_models]='')
NEEDPKG=()          # packages missing now; those installed here are recorded for uninstall
git_auth=()
SUDO_ASKED=0
CARGO=''

say()  { printf 'a3i: %s\n' "$*"; }
warn() { printf 'a3i: warning: %s\n' "$*" >&2; }
die()  { DIED=$*; printf 'a3i: error: %s\n' "$*" >&2; exit 1; }
step() { printf '\na3i: == %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

# Once a run, at a terminal: not under --auto (the journal) nor after a handover to a newer
# installer, which would print it a second time.
banner() {
    [ "$AUTO" = 0 ] && [ -z "${A3I_REEXEC:-}" ] && [ -t 1 ] || return 0
    cat <<'EOF'

        _____  _
  __ _ |___ / (_)
 / _` |  |_ \ | |
| (_| | ___) || |
 \__,_||____/ |_|

local LLMs on Asahi, without freezing the desktop
EOF
}

usage() {
    cat <<'EOF'
usage: install.sh [--ref BRANCH] [--dir DIR] [--token TOKEN] [--llama-ref TAG]
                  [--llama-src DIR] [--models LIST | --no-models]
                  [--local] [--wingsuit | --no-wingsuit]
                  [--no-deps] [--no-kernel] [--no-build]
                  [--slot-cache GB] [--no-services] [--no-widget] [--no-harnesses]
                  [--auto-update | --no-auto-update] [--check] [-y] [--auto]

  --ref BRANCH     repository branch to follow (default main, the release)
  --dir DIR        where the repository goes          (default ~/a3i)
  --token TOKEN    GitHub token, for a private repository, or $A3I_TOKEN
  --llama-ref TAG  llama.cpp to patch                    (default b13019)
  --llama-src DIR  build from this llama.cpp tree instead of fetching one
  --models LIST    download gemma,inkling,qwen4,qwen38 (comma-separated;
                   also A3I_MODELS). Only models offered for this RAM.
  --no-models      skip model selection and downloads (also A3I_MODELS=none)
  --local          use the existing a3i checkout without updating it (A3I_LOCAL=1)
  --wingsuit       install experimental voice and screen guidance, including
                   Qwen4 and speech assets (64 GB+, also A3I_WINGSUIT=1)
  --no-wingsuit    skip the offer, leaving an existing build alone (A3I_WINGSUIT=0)
  --no-deps        do not install packages with dnf
  --no-kernel      do not touch the kernel command line
  --no-build       skip compilation and the automatic model prompt
  --slot-cache GB  keep up to GB GiB of saved conversations on disk, so one that
                   returns to a model after a switch or restart reads only what
                   is new; 0 turns it off (also A3I_SLOT_CACHE_GB). Off unless
                   given; an update keeps the setting.
  --no-services    do not enable or start the systemd user services
  --no-widget      do not install the Plasma panel widget
  --no-harnesses   skip omp and Pi configuration (also A3I_HARNESSES=0)
  --no-auto-update do not update to a newer main by itself (a3i-update.timer;
                   also A3I_AUTO_UPDATE=0). On unless given; an update keeps
                   the setting. --auto-update turns it on again.
  --check          say what is missing and what would be done, change nothing
  -y, --yes        do not ask; no model download unless explicitly selected
  --auto           what a3i-update.timer runs: update only when main moved,
                   never ask or use sudo, restart once nobody is at the desktop
EOF
}

ask() {
    if [ "$AUTO" = 1 ]; then
        return 1
    fi
    if [ "$YES" = 1 ]; then
        return 0
    fi
    if [ ! -e /dev/tty ]; then
        warn "no terminal to ask on: not doing it"
        return 1
    fi
    printf 'a3i: %s [y/N] ' "$1"
    local a
    read -r a </dev/tty 2>/dev/null || return 1
    case "$a" in [yY]*) return 0 ;; *) return 1 ;; esac
}

# sudo -v reads the password from the terminal: through `curl | bash` stdin is the script.
sudo_run() {
    if [ "$SUDO_ASKED" = 0 ]; then
        SUDO_ASKED=1
        if sudo -n true 2>/dev/null; then
            :
        elif [ -e /dev/tty ]; then
            sudo -v </dev/tty || die "sudo was refused"
        else
            die "sudo needs a password and there is no terminal to ask for it:
    curl -fsSL $RAW_URL -o install.sh && bash install.sh"
        fi
    fi
    sudo "$@"
}

find_cargo() {
    if have cargo; then
        CARGO=$(command -v cargo)
    elif [ -x "$HOME/.cargo/bin/cargo" ]; then
        CARGO=$HOME/.cargo/bin/cargo
    else
        CARGO=''
    fi
}

add_pkg() {   # add_pkg <what it is for> <package> ...
    local what=$1 pkg seen added=0
    shift
    for pkg in "$@"; do
        seen=0
        for old in ${NEEDPKG[@]+"${NEEDPKG[@]}"}; do
            if [ "$old" = "$pkg" ]; then
                seen=1
                break
            fi
        done
        if [ "$seen" = 0 ]; then
            NEEDPKG+=("$pkg")
            added=1
        fi
    done
    if [ "$added" = 1 ]; then
        say "missing: $what (${NEEDPKG[*]})"
    fi
}
have_cmd()  { have "$1" || add_pkg "$1" "$2"; }
have_file() { ls $1 >/dev/null 2>&1 || add_pkg "$1" "$2"; }   # $1 unquoted: globs allowed

while [ $# -gt 0 ]; do
    case "$1" in
        --ref)         REF=$2; shift 2 ;;
        --dir)         DIR=$2; shift 2 ;;
        --token)       TOKEN=$2; shift 2 ;;
        --llama-ref)   LLAMA_REF=$2; shift 2 ;;
        --llama-src)   LLAMA_SRC=$2; shift 2 ;;
        --models)      [ -n "${2:-}" ] || die "--models needs a comma-separated list"
                       MODELS=$2; shift 2 ;;
        --no-models)   MODELS=none NO_MODELS=1; shift ;;
        --local)       LOCAL=1; shift ;;
        --wingsuit)    WINGSUIT=1; shift ;;
        --no-wingsuit) WINGSUIT=0; shift ;;
        --no-deps)     DO_DEPS=0; shift ;;
        --no-kernel)   DO_KERNEL=0; shift ;;
        --no-build)    DO_BUILD=0; shift ;;
        --slot-cache)  [ -n "${2:-}" ] || die "--slot-cache needs GiB, 0 for off"
                       SLOT_CACHE=$2; shift 2 ;;
        --no-services) DO_SERVICES=0; shift ;;
        --no-widget)   DO_WIDGET=0; shift ;;
        --no-harnesses) DO_HARNESSES=0; shift ;;
        --auto-update) AUTO_UPDATE=1; shift ;;
        --no-auto-update) AUTO_UPDATE=0; shift ;;
        --auto)        AUTO=1; shift ;;
        --check)       CHECK=1; shift ;;
        -y|--yes)      YES=1; shift ;;
        -h|--help)     usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

case "$LOCAL" in
    0) ;;
    1) [ "$AUTO" = 0 ] || die "--local cannot run with --auto" ;;
    *) die "A3I_LOCAL takes 0 or 1" ;;
esac
case "$WINGSUIT" in
    ''|0|1) ;;
    *) die "A3I_WINGSUIT takes 0 or 1" ;;
esac
case "$SLOT_CACHE" in
    ''|0|[1-9]|[1-9][0-9]|[1-9][0-9][0-9]|[1-9][0-9][0-9][0-9]) ;;
    *) die "--slot-cache takes GiB, a whole number from 0 to 9999" ;;
esac
case "$AUTO_UPDATE" in
    ''|0|1) ;;
    *) die "A3I_AUTO_UPDATE takes 0 or 1" ;;
esac
# Unattended: no model downloads, no new harness configs, no kernel argument (it needs sudo),
# and the timer stays as the user set it.
if [ "$AUTO" = 1 ]; then
    [ "$CHECK" = 0 ] || die "--auto and --check do not go together"
    MODELS=none DO_HARNESSES=0 DO_KERNEL=0 YES=0 AUTO_UPDATE=''
fi

DIR=$(realpath -m "$DIR")
STATE=$DIR/.a3i-install.env
UNITS=(a3i-llama.service a3i-governor.service)
WIDGET_ID=io.github.mercurious.a3i
UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
find_cargo
if [ -n "$TOKEN" ]; then
    git_auth=(-c "http.extraHeader=authorization: bearer $TOKEN")
fi
# An installer from when releases were tags hands over with one: they all live on main.
case "$REF" in v[0-9]*) REF=main ;; esac

# ---- the update -----------------------------------------------------------

# What the panel widget shows (its frame turns orange while state is applying with the run
# alive, or needs-permission): state current, applying, waiting, needs-permission,
# failed or skipped; the commit being installed; the one installed before; why, if it did
# not go through; the pid of the run, which says whether it is still going; and, only while
# llama-server compiles, the percentage of its build steps done.
update_state() {   # update_state <state> [reason] [progress]
    local release=${RELEASE:-$(git -C "$DIR" rev-parse --short HEAD 2>/dev/null || echo)}
    mkdir -p "${UPDATE_STATE%/*}"
    printf 'state=%s\nrelease=%s\nfrom=%s\nreason=%s\npid=%s\nat=%s\nprogress=%s\n' "$1" "$release" \
        "$UPDATE_FROM" "${2:-}" "$$" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "${3:-}" >"$UPDATE_STATE.tmp"
    mv -f "$UPDATE_STATE.tmp" "$UPDATE_STATE"
}

# Passes ninja's output on and keeps the update state at the share of its steps done. The
# shader generator is a ninja of its own inside the build, with a few steps: only the longest
# count seen is the build's. On a terminal the steps stay on one line, as ninja has them.
build_progress() {
    local line percent last=-1 total=0 open=0 width=80
    if [ -t 1 ]; then
        width=$(tput cols 2>/dev/null || echo 80)
    fi
    while IFS= read -r line || [ -n "$line" ]; do
        if [[ "$line" =~ ^\[([0-9]+)/([0-9]+)\]\  ]]; then
            if [[ "$line" != *'Re-checking globbed'* ]] && (( BASH_REMATCH[2] >= total && BASH_REMATCH[2] > 0 )); then
                total=${BASH_REMATCH[2]}
                percent=$(( 100 * BASH_REMATCH[1] / total ))
                if [ "$percent" != "$last" ]; then
                    last=$percent
                    update_state applying '' "$percent"
                fi
            fi
            if [ -t 1 ]; then
                printf '\r\033[K%s' "${line:0:width-1}"
                open=1
                continue
            fi
        fi
        if [ "$open" = 1 ]; then
            printf '\n'
            open=0
        fi
        printf '%s\n' "$line"
    done
    if [ "$open" = 1 ]; then
        printf '\n'
    fi
}

# Once the machine starts to change, a run that fails says so, and the widget shows it red.
on_exit() {
    local status=$?
    if [ "$status" != 0 ]; then
        update_state failed "${DIED:-install.sh stopped with status $status}"
    fi
}

# Something only root can do: put the checkout back where the timer found it, so the
# services keep running what they were built from, and leave it to a run from a terminal.
needs_permission() {
    if [ -n "${A3I_OLD_HEAD:-}" ]; then
        git -C "$DIR" checkout -q -B "$REF" "$A3I_OLD_HEAD"
        say "$DIR back at $UPDATE_FROM"
    fi
    update_state needs-permission "$1"
    say "$RELEASE needs $1, which takes sudo: run $DIR/install.sh from a terminal"
    exit 0
}

# Why the checkout stays where it is, or nothing. It only moves forward along origin's $REF,
# so it never leaves a commit behind or takes over someone's branch or edits. Fetches $REF
# into FETCH_HEAD; the installer's shallow clone fetches just enough history to tell.
stays() {
    local origin branch since=()
    origin=$(git -C "$DIR" remote get-url origin 2>/dev/null || echo)
    if [ "${origin%.git}" != "${REPO%.git}" ]; then
        echo "comes from $origin, not $REPO"
    elif [ -n "$(git -C "$DIR" status --porcelain --untracked-files=no)" ]; then
        echo "has local changes"
    elif branch=$(git -C "$DIR" symbolic-ref -q --short HEAD) && [ "$branch" != "$REF" ]; then
        echo "is on branch $branch"
    else
        if [ "$(git -C "$DIR" rev-parse --is-shallow-repository)" = true ]; then
            since=(--shallow-since="$(git -C "$DIR" log -1 --format=%cI HEAD)")
        fi
        if ! git ${git_auth[@]+"${git_auth[@]}"} -C "$DIR" fetch -q ${since[@]+"${since[@]}"} origin "$REF"; then
            echo "could not fetch $REF from $REPO"
        elif ! git -C "$DIR" merge-base --is-ancestor HEAD FETCH_HEAD; then
            echo "has commits $REF at $REPO does not"
        fi
    fi
}

banner

# Decided before anything changes: move the checkout forward (MOVE=1, to RELEASE), or install
# it as it is (LOCAL=1). Under --auto, a checkout that stays is no update at all.
MOVE=0
if [ "$LOCAL" = 0 ] && git -C "$DIR" rev-parse --git-dir >/dev/null 2>&1; then
    why=$(stays)
    if [ -n "$why" ]; then
        if [ "$AUTO" = 1 ]; then
            say "no update: $DIR $why"
            update_state skipped "$DIR $why"
            exit 0
        fi
        say "$DIR $why: installing it as it is"
        LOCAL=1
    else
        MOVE=1
        RELEASE=$(git -C "$DIR" rev-parse --short FETCH_HEAD)
        TARGET=$(git -C "$DIR" rev-parse FETCH_HEAD)
        UPDATE_FROM=${UPDATE_FROM:-$(git -C "$DIR" rev-parse --short HEAD)}
    fi
elif [ "$AUTO" = 1 ]; then
    say "no update: $DIR is not a git checkout"
    update_state skipped "$DIR is not a git checkout"
    exit 0
fi
if [ "$LOCAL" = 1 ]; then
    [ -f "$DIR/install.sh" ] || die "--local needs an a3i checkout in $DIR"
    RELEASE=$(git -C "$DIR" rev-parse --short HEAD 2>/dev/null || echo local)
fi
if [ "$AUTO" = 1 ] && [ -z "${A3I_REEXEC:-}" ]; then
    # A checkout moved forward by hand (a pull) has its source but not its build.
    installed=$(sed -n 's/^ref=//p' "$STATE" 2>/dev/null || true)
    if [ "$TARGET" = "$(git -C "$DIR" rev-parse HEAD)" ]; then
        if [ -z "$installed" ] \
            || [ "$(git -C "$DIR" rev-parse -q --verify "$installed^{commit}" || echo)" = "$TARGET" ]; then
            say "$RELEASE is the newest"
            update_state current
            exit 0
        fi
        UPDATE_FROM=$installed
    fi
    say "updating from $UPDATE_FROM to $RELEASE"
    update_state applying
    trap on_exit EXIT
fi

# ---- the machine ----------------------------------------------------------

mem_kib=$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)
if [ "$AUTO" = 1 ]; then
    WINGSUIT=0
    if [ -f "$DIR/deps/wingsuit/.wingsuit" ] && grep -qx 'wingsuit=1' "$STATE" 2>/dev/null; then
        WINGSUIT=update
    fi
elif [ "$WINGSUIT" = 1 ]; then
    [ "$DO_BUILD" = 1 ] && [ "$NO_MODELS" = 0 ] || die "--wingsuit needs builds and model downloads"
elif [ -z "$WINGSUIT" ]; then
    WINGSUIT=0
    if (( mem_kib < 56 * 1048576 )); then
        say "Wingsuit (experimental) needs a 64 GB Mac for Qwen4: not offered on this one"
    elif [ "$YES" = 0 ] && [ "$CHECK" = 0 ] && [ "$DO_BUILD" = 1 ] && [ "$NO_MODELS" = 0 ] \
        && { : </dev/tty; } 2>/dev/null; then
        printf '\n  ▦  a3i\n\n'
        say "Wingsuit · Experimental — push-to-talk guidance and confirmed desktop actions."
        say "Downloads missing speech and vision files (2.2 GB) and Qwen4 (36.2 GB if absent)."
        say "No microphone or screen access at install or login."
        if ask "Install Wingsuit?"; then
            WINGSUIT=1
        fi
    fi
    export A3I_WINGSUIT=$WINGSUIT
fi

step "Checking the machine"

if [ "$(uname -m)" != aarch64 ]; then
    die "a3i is for an Apple Silicon Mac under Asahi Linux; this machine is $(uname -m)"
fi
asahi=0
if grep -qa apple /sys/firmware/devicetree/base/compatible 2>/dev/null \
   || grep -q '^asahi ' /proc/modules 2>/dev/null || uname -r | grep -q asahi; then
    asahi=1
fi
if [ "$asahi" = 0 ]; then
    die "no Asahi GPU driver here (apple device tree, asahi module); a3i paces ggml-vulkan on it"
fi

os_id=''
if [ -r /etc/os-release ]; then
    os_id=$(. /etc/os-release; printf '%s' "${ID:-}")
fi
if [ "$os_id" != fedora ] && [ "$DO_DEPS" = 1 ]; then
    warn "not Fedora: the package step assumes dnf (--no-deps to skip it)"
fi

# debug_flags FILE: the last asahi.debug_flags on the kernel command line in FILE, in decimal;
# nothing if there is none. systemd/a3i-preempt reads it the same way: change both together.
debug_flags() {
    local words=() arg value=''
    read -ra words 2>/dev/null < "$1" || true
    for arg in ${words[@]+"${words[@]}"}; do
        case $arg in
            asahi.debug_flags=*) value=${arg#*=} ;;
        esac
    done
    if [[ $value =~ ^(0[xX][0-9a-fA-F]{1,16}|0|[1-9][0-9]{0,19})$ ]]; then
        printf '%u\n' "$((value))"
    fi
}
preempt_on() {
    local flags
    flags=$(debug_flags "$1")
    [ -n "$flags" ] && (( flags & PREEMPT_BIT ))
}

# a3i-llama runs systemd/a3i-preempt as its ExecCondition, so without bit 48 of
# asahi.debug_flags the service stays stopped rather than stuttering the desktop (DOSSIER.md
# 4.9). The number is shared: other bits may be set beside it (bit 18 logs the GPU firmware's
# statistics), so the bit is tested and, where it is missing, added to the bits that are
# there. The running kernel says whether the service can start now; /etc/kernel/cmdline
# whether it still can after a reboot. The boot entries are root's to read, and grubby --args
# writes them and that file together.
on_cmdline=0
if preempt_on /proc/cmdline; then
    on_cmdline=1
fi
on_boot=$on_cmdline
if [ -r /etc/kernel/cmdline ]; then
    on_boot=0
    if preempt_on /etc/kernel/cmdline; then
        on_boot=1
    fi
fi
# What to write: the flags of the command line that lacks the bit, with the bit.
lacking=''
if [ "$on_cmdline" = 0 ]; then
    lacking=$(debug_flags /proc/cmdline)
elif [ "$on_boot" = 0 ]; then
    lacking=$(debug_flags /etc/kernel/cmdline)
fi
want_arg=$(printf 'asahi.debug_flags=%u' "$(( ${lacking:-0} | PREEMPT_BIT ))")
if [ "$on_cmdline" = 0 ] && [ "$AUTO" = 1 ]; then
    say "kernel: $want_arg is not on the command line; an update does not add it"
elif [ "$on_cmdline" = 0 ]; then
    warn "kernel: $want_arg is not on the command line"
elif [ "$on_boot" = 0 ]; then
    warn "kernel: compute preemption is on in the running kernel but not in /etc/kernel/cmdline: gone after a reboot"
else
    say "kernel: compute preemption on"
fi

# What an earlier run of this script recorded, if anything: the argument stays marked as
# ours across a reboot, so uninstall still takes it out.
prev_kernel_state=''
prev_packages=''
# uninstall.sh keeps the record while anything it accounts for stays (the kernel argument, the
# packages), so that it is still known as a3i's; its own record, written after, says that what
# the record describes is gone. Then this is a new install, which offers the models.
installed=0
if [ -f "$STATE" ] && ! [ "$STATE.uninstalled" -nt "$STATE" ]; then
    installed=1
fi
if [ -f "$STATE" ]; then
    if [ "$installed" = 1 ]; then
        say "earlier install recorded in $STATE"
    else
        say "earlier install recorded in $STATE, uninstalled since"
    fi
    prev_kernel_state=$(sed -n 's/^kernel_arg=//p' "$STATE")
    prev_packages=$(sed -n 's/^packages=//p' "$STATE")
    for key in "${!harness_sha[@]}"; do
        harness_sha[$key]=$(sed -n "s/^harness_$key=//p" "$STATE")
    done
fi
# The argument was there when a3i was installed and this release does not find it on the boot
# entries: a release that asks for another one, or it was taken out. Either way it takes root.
if [ "$AUTO" = 1 ] && [ "$on_boot" = 0 ] \
    && { [ "$prev_kernel_state" = present ] || [ "$prev_kernel_state" = added ]; }; then
    needs_permission "the kernel argument $want_arg"
fi

# The unit's 65,536 tokens of context assume RAM to spare. The GPU's heap is half of RAM: 3.7
# GiB on 8 GB, where Qwen3.5-4B Q4_K_M at 65,536 wants about 4.9 GiB. Under 28 GB a drop-in
# lowers it to 32,768; 32 GB and more keep the unit as it is. Under 12 GB it was 16,384 until
# 12-21: the 8 GB Air then read 32,574 tokens with Gemma-4-E4B, the desktop's frames held, at a
# capacity that reserves 512 MiB more than this one (DOSSIER.md 4.171).
# Honeykrisp refuses one process's GPU allocations beyond that heap (ErrorOutOfDeviceMemory):
# on 8 GB neither Qwen3.5-4B nor Gemma-4-E4B fits under 3.7 GiB even at 16,384, and both do at
# 3/4 of RAM. So the drop-in also sets the heap to 3/4 of RAM, NVK's default (HK_SYSMEM, bytes).
# Under 12 GB it also has llama.cpp read a model's lookup tables from its file by the row
# (A3I_LAZY=1, --lazy-mode on). Gemma-4-E4B's per-layer table is 2.2 of its 5.2 GB: loaded whole
# on the 8 GB Air it went to swap, 3 GB written at every load (DOSSIER.md 4.168).
# And it keeps llama-server's cache of earlier prompts to 3 GiB, not 8: on 8 GB that cache lives
# in the 8 GB of swap, and an evening of conversations took 4.8 GB of it (DOSSIER.md 4.195).
CTX=''
LAZY=''
CACHE_RAM=''
if [ "$mem_kib" -lt $((28 * 1048576)) ]; then
    CTX=32768
fi
if [ "$mem_kib" -lt $((12 * 1048576)) ]; then
    LAZY=1
    CACHE_RAM=3072
fi
HEAP=$(( mem_kib * 1024 * 3 / 4 / 1048576 * 1048576 ))
CONTEXT_CONF=$UNIT_DIR/a3i-llama.service.d/a3i-context.conf
SLOT_CONF=$UNIT_DIR/a3i-governor.service.d/a3i-slot-cache.conf
CALIBRATION=${UPDATE_STATE%/*}/calibration/activation.json
if [ -n "$CTX" ]; then
    say "memory: $(( (mem_kib + 524288) / 1048576 )) GiB, so $CTX tokens of context per model and a $(( HEAP / 1048576 )) MiB GPU heap${LAZY:+, lookup tables read from the model file}"
else
    say "memory: $(( (mem_kib + 524288) / 1048576 )) GiB, so 65536 tokens of context per model"
fi

# ---- optional models ------------------------------------------------------

# The text weights in lab/parity.py, at immutable Hugging Face revisions.
# Each file is: bytes, SHA-256, router path relative to ~/models. MemTotal
# excludes reserved memory (7.3 GiB on the 8 GB Air, DOSSIER.md 4.14).
model_info() {
    case "$1" in
        gemma)
            model_min=7
            model_label='Gemma-4-E4B q4_0'
            model_base=google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/4b4a2c1d584be7264f87aac328a1bc739ce81b6c
            model_files=(
                '5154941280 676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee gemma-4-E4B_q4_0-it.gguf'
            ) ;;
        inkling)
            model_min=28
            model_label='Inkling-2-Mini UD-Q4_K_XL'
            model_base=unsloth/Inkling-2-Mini-GGUF/resolve/8078d149286eec7193795413b9e0643da6d11fa1
            model_files=(
                '17629760736 e64276656f072e9b2197a61723667cbdb71da66a716ffd966e572c21088f3cd3 Inkling-2-Mini-GGUF/Inkling-2-Mini-UD-Q4_K_XL.gguf'
            ) ;;
        qwen4)
            model_min=56
            model_label='Qwen4-35B-A3B UD-Q4_K_XL (two files)'
            model_base=unsloth/Qwen4-35B-A3B-GGUF/resolve/3260a77d6f04ad2a5b227b1915b6a1d148140fad/UD-Q4_K_XL
            model_files=(
                '24719106144 df7f699db92f4950ec820c89925eb40d912ea6a4c3f0388610b37ffe8a9421e6 Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf'
                '11520258240 419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4 Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf'
            ) ;;
        qwen38)
            model_min=56
            model_label='Qwen3.8-27B UD-Q4_K_XL'
            model_base=unsloth/Qwen3.8-27B-GGUF/resolve/4af51b3542f775b0a8e4b310bfb3f17e01c306c9
            model_files=(
                '17659407264 2a5f3565f39cf885103da591182c1266da64745737b42b452fd3e675369f1211 Qwen3.8-27B-GGUF/Qwen3.8-27B-UD-Q4_K_XL.gguf'
            ) ;;
        *) die "unknown model '$1': use gemma, inkling, qwen4, qwen38 or none" ;;
    esac
}

gb() { LC_ALL=C awk -v bytes="$1" 'BEGIN { printf "%.1f GB", bytes / 1e9 }'; }

choose_models() {
    local id file total offered=0
    step "Optional text models from Hugging Face for this Mac"
    for id in gemma inkling qwen4 qwen38; do
        model_info "$id"
        if (( mem_kib >= model_min * 1048576 )); then
            total=0
            for file in "${model_files[@]}"; do
                total=$(( total + ${file%% *} ))
            done
            say "  $id: $model_label, $(gb "$total")"
            offered=1
        fi
    done
    if [ "$offered" = 0 ]; then
        say "no recommended model for this much RAM"
    elif [ "$CHECK" = 1 ]; then
        say "no download by default; use --models LIST to check a selection"
    else
        printf 'a3i: names separated by commas, or Enter to skip [none]: '
        read -r MODELS || MODELS=none
    fi
    MODELS=${MODELS:-none}
}

# Read from the terminal, never from the script piped into bash. An update,
# --yes or a machine with GGUFs already in place needs an explicit selection.
if [ -z "$MODELS" ]; then
    MODELS=none
    if [ "$CHECK" = 1 ]; then
        choose_models
    elif [ "$YES" = 0 ] && [ "$DO_BUILD" = 1 ] && [ "$installed" = 0 ] \
        && ! compgen -G "$HOME/models/*.gguf" >/dev/null \
        && ! compgen -G "$HOME/models/*/*.gguf" >/dev/null \
        && { exec 3</dev/tty; } 2>/dev/null; then
        choose_models <&3
        exec 3<&-
    fi
    export A3I_MODELS=$MODELS   # do not ask again after the updater hands over
fi

if [ "$WINGSUIT" = 1 ]; then
    case ",$MODELS," in
        ,none,) MODELS=qwen4 ;;
        *,qwen4,*) ;;
        *) MODELS=$MODELS,qwen4 ;;
    esac
    export A3I_MODELS=$MODELS
    say "Wingsuit: include Qwen4, a separate Qwen4-Wingsuit vision alias and local CPU speech"
fi

# One router directory names one model. Do not mix another quantisation
# with its shards, but allow a vision projector beside the text weights.
check_model_dir() {
    local dir=$1 path file
    for path in "$dir"/*.gguf; do
        [ -e "$path" ] || continue
        [[ "${path##*/}" = mmproj-*.gguf ]] && continue
        for file in "${model_files[@]}"; do
            [ "$path" != "$HOME/models/${file##* }" ] || continue 2
        done
        die "$dir already contains another model ($path); use a separate directory"
    done
}

# --check must find the filesystem without creating either the model
# directory or a new checkout. --dir need not be on the home filesystem.
existing_directory() {
    local path=$1
    while [ ! -d "$path" ]; do
        [ ! -e "$path" ] && [ ! -L "$path" ] || die "not a directory: $path"
        path=${path%/*}
        path=${path:-/}
    done
    printf '%s\n' "$path"
}

# Check the whole selection before fetching the first shard. A resumed
# transfer needs only the missing bytes on its destination filesystem.
downloads=()
plan_models() {
    local id file size rel dest part have_bytes dir dev avail reserve build_dev=''
    local -a ids
    local -A need=() dirs=() seen=()
    [[ "$MODELS" =~ ^[a-z0-9]+(,[a-z0-9]+)*$ ]] || die "use --models gemma,inkling,qwen4,qwen38 or --no-models"
    IFS=, read -ra ids <<<"$MODELS"
    for id in "${ids[@]}"; do
        model_info "$id"
        [ -z "${seen[$id]:-}" ] || continue
        seen[$id]=1
        if (( mem_kib < model_min * 1048576 )); then
            die "$id needs at least $model_min GiB visible RAM; use a smaller model or --no-models"
        fi
        rel=${model_files[0]##* }
        if [[ "$rel" = */* ]]; then
            check_model_dir "$HOME/models/${rel%/*}"
        fi
        for file in "${model_files[@]}"; do
            read -r size _ rel <<<"$file"
            dest=$HOME/models/$rel
            dir=${dest%/*}
            part=$dir/.${dest##*/}.part
            if [ -e "$dest" ] || [ -L "$dest" ]; then
                if [ ! -f "$dest" ] || [ "$(stat -Lc %s "$dest")" != "$size" ]; then
                    die "$dest exists but is not the expected size; move it aside or omit $id"
                fi
                say "$dest already present; left alone"
                continue
            fi
            have_bytes=0
            if [ -e "$part" ] || [ -L "$part" ]; then
                [ -f "$part" ] && [ ! -L "$part" ] || die "not a regular download: $part"
                have_bytes=$(stat -c %s "$part")
                (( have_bytes <= size )) || die "$part is too large; move it aside to start over"
            fi
            say "$rel: $(gb "$size"), $(gb "$((size - have_bytes))") to download"
            downloads+=("$model_base $file")
            dir=$(existing_directory "$dir")
            dev=$(stat -Lc %d "$dir")
            dirs[$dev]=$dir
            need[$dev]=$(( ${need[$dev]:-0} + size - have_bytes ))
        done
    done
    if [ "$WINGSUIT" = 1 ]; then
        # Speech files must never be discovered as models by the router.
        dir=$(existing_directory "$DIR/deps/wingsuit-assets")
        dev=$(stat -Lc %d "$dir")
        dirs[$dev]=$dir
        need[$dev]=$(( ${need[$dev]:-0} + 2300000000 ))
        dir=$(existing_directory "$HOME/models/Qwen4-Wingsuit")
        dev=$(stat -Lc %d "$dir")
        dirs[$dev]=$dir
        need[$dev]=$(( ${need[$dev]:-0} + 899283200 ))
        say "Wingsuit: reserve 2.3 GB for private assets and build, 0.9 GB for the router projector"
    fi
    if { [ ${#downloads[@]} -gt 0 ] || [ "$WINGSUIT" = 1 ]; } && [ "$DO_BUILD" = 1 ] && [ ! -d "$DIR/build-a3i" ]; then
        dir=$(existing_directory "$DIR")
        build_dev=$(stat -Lc %d "$dir")
    fi
    for dev in "${!need[@]}"; do
        dir=${dirs[$dev]}
        avail=$(df -PB1 "$dir" | awk 'NR==2 {print $4}')
        reserve=0
        if [ "$dev" = "$build_dev" ]; then
            reserve=$((6 * 1073741824))
        fi
        say "$dir: $(gb "${need[$dev]}") for models, $(gb "$reserve") for build, $(gb "$avail") free"
        if (( avail < need[$dev] + reserve )); then
            die "not enough space on $dir; select fewer models or use --no-models"
        fi
    done
}

if [ "$MODELS" != none ]; then
    plan_models
fi

# Leave interrupted downloads out of the router and keep them for curl -C -.
# Publish only after every file verifies, with the first shard of a set last.
fetch_models() {
    local item base size sha rel dest part digest i
    local -a ready=()
    for item in "${downloads[@]}"; do
        read -r base size sha rel <<<"$item"
        dest=$HOME/models/$rel
        part=${dest%/*}/.${dest##*/}.part
        mkdir -p "${dest%/*}"
        if [ ! -f "$part" ] || [ "$(stat -c %s "$part")" != "$size" ]; then
            say "fetching $rel; to resume, rerun with --models $MODELS"
            curl -q --fail --location --proto '=https' --progress-bar --continue-at - \
                --max-filesize "$size" --output "$part" "https://huggingface.co/$base/${dest##*/}" \
                || die "download failed; rerun with --models $MODELS to resume"
        fi
        [ "$(stat -c %s "$part")" = "$size" ] || die "short download: $part; rerun with --models $MODELS"
        say "checking SHA-256 of $rel"
        digest=$(sha256sum <"$part")
        [ "${digest%% *}" = "$sha" ] || die "wrong SHA-256: move $part aside and retry"
        ready+=("$dest")
    done
    for (( i=${#ready[@]}-1; i>=0; i-- )); do
        dest=${ready[i]}
        part=${dest%/*}/.${dest##*/}.part
        mv -nT "$part" "$dest"
        [ ! -e "$part" ] || die "not replacing $dest; verified download left at $part"
        say "installed $dest"
    done
}

# ---- dependencies ---------------------------------------------------------

step "Dependencies"

have_cmd git   git
have_cmd curl  curl
have_cmd tar   tar
have_cmd patch patch
have_cmd rsync rsync
have_cmd cmake cmake
have_cmd ninja ninja-build
if ! have g++ && ! have c++; then
    add_pkg 'the C++ compiler' gcc-c++
fi
# llama-server is built with clang on LLVM's OpenMP: a model with its weights in RAM generates
# on the CPU, and the gcc build did that at 57-72% of the speed (DOSSIER.md 4.16).
have_cmd clang clang
have_file /usr/lib64/libomp.so libomp-devel
have_cmd glslc glslc
have_file /usr/include/vulkan/vulkan.h vulkan-headers
have_file /usr/lib64/libvulkan.so      vulkan-loader-devel

# ggml-vulkan wants find_package(SPIRV-Headers CONFIG): either the Fedora package or a
# deps/prefix made by hand (README "Build").
if ! ls /usr/share/cmake/SPIRV-Headers/SPIRV-HeadersConfig.cmake >/dev/null 2>&1 \
 && ! ls "$DIR/deps/prefix/share/cmake/SPIRV-Headers/SPIRV-HeadersConfig.cmake" >/dev/null 2>&1; then
    add_pkg 'SPIRV-Headers cmake config' spirv-headers-devel
fi

if [ -z "$CARGO" ]; then
    add_pkg 'the Rust toolchain' rust cargo
fi

if [ "$WINGSUIT" != 0 ]; then
    for pkg in qt6-qtdeclarative-devel qt6-qtwayland layer-shell-qt xdg-desktop-portal-kde kf6-kconfig \
        python3-gobject-base python3-pillow at-spi2-core pipewire-gstreamer \
        gstreamer1-plugins-base libei pulseaudio-utils binutils; do
        rpm -q "$pkg" >/dev/null 2>&1 || add_pkg Wingsuit "$pkg"
    done
fi

if [ ${#NEEDPKG[@]} -gt 0 ]; then
    if [ "$AUTO" = 1 ]; then
        needs_permission "packages: ${NEEDPKG[*]}"
    elif [ "$CHECK" = 1 ]; then
        say "would run: sudo dnf install -y ${NEEDPKG[*]}"
    elif [ "$DO_DEPS" = 0 ]; then
        die "missing packages and --no-deps: sudo dnf install -y ${NEEDPKG[*]}"
    elif ! have dnf; then
        die "no dnf here; install these by hand: ${NEEDPKG[*]}"
    else
        sudo_run dnf install -y -- "${NEEDPKG[@]}"
    fi
fi

find_cargo
if [ -z "$CARGO" ] && [ "$CHECK" = 0 ]; then
    die "cargo is still missing after the package step"
fi

free_gib=$(df -Pk "$HOME" | awk 'NR==2 {printf "%.1f", $4/1048576}')
if awk -v f="$free_gib" 'BEGIN { exit !(f < 6) }'; then
    warn "$free_gib GiB free on $HOME: the llama.cpp build wants about 6"
fi

# ---- harnesses ------------------------------------------------------------

# Never link a file that may later contain credentials back into the checkout.
# Install only a missing config: an existing file belongs to the user, even if
# it contains no llama.cpp entry. omp also reads models.yaml and legacy JSON.
# Pi's first start writes an auth.json of just `{}`: it holds nothing, so it is
# replaced as if missing.
empty_json() {
    [ -f "$1" ] && [ ! -L "$1" ] && [ "$(tr -d ' \t\r\n' <"$1")" = '{}' ]
}

install_harness() {
    local agent=$1 name=$2 key=${3:-$1} dir=$HOME/.$1/agent src=$DIR/harnesses/$1/$2 file
    if [ ! -d "$dir" ] && ! have "$agent"; then
        say "$agent not found; its configuration is in $src"
        return
    fi
    local files=("$dir/$name")
    if [ "$agent" = omp ]; then
        files+=("$dir/models.yaml" "$dir/models.json")
    fi
    local replace=0
    for file in "${files[@]}"; do
        if [ "$file" = "$dir/$name" ] && empty_json "$file"; then
            replace=1
        elif [ -e "$file" ] || [ -L "$file" ]; then
            say "$file left alone; see $src for the llama.cpp entry"
            return
        fi
    done
    if [ "$CHECK" = 1 ]; then
        say "would install $src as $dir/$name"
        return
    fi
    if [ ! -f "$src" ]; then
        warn "no $src in this checkout: $agent configuration skipped"
        return
    fi
    # Publish a complete, private copy without replacing a concurrent login.
    (
        umask 077
        mkdir -p "$dir"
        tmp=$(mktemp "$dir/.a3i.XXXXXXXX")
        trap 'rm -f "$tmp"' EXIT
        cat "$src" >"$tmp"
        if [ "$replace" = 1 ]; then
            # Recheck: a login since the first look must survive.
            empty_json "$dir/$name" || exit 1
            mv -T "$tmp" "$dir/$name"
        else
            ln -T "$tmp" "$dir/$name"
        fi
    ) || { say "$dir/$name changed meanwhile; left alone"; return; }
    harness_sha[$key]=$(sha256sum <"$src" | cut -d' ' -f1)
    if [ "$replace" = 1 ]; then
        say "installed $dir/$name in place of Pi's empty one"
    else
        say "installed $dir/$name"
    fi
}

# Links into the checkout, so an update brings the new version: only for files of a3i's own that
# nothing else writes to. Somebody else's file or link of that name stays.
link_own() {   # link_own <path in the checkout> <link>
    local src=$DIR/$1 link=$2
    if { [ -e "$link" ] || [ -L "$link" ]; } && [ "$(readlink "$link")" != "$src" ]; then
        say "$link left alone: it is not a3i's; see $src"
    elif [ "$CHECK" = 1 ]; then
        say "would link $link to $src"
    elif [ ! -f "$src" ]; then
        warn "no $src in this checkout: not linked"
    else
        mkdir -p "${link%/*}"
        ln -sfn "$src" "$link"
        say "linked $link"
    fi
}

install_harnesses() {
    link_own bin/a3i "$HOME/.local/bin/a3i"
    if [ "$DO_HARNESSES" = 1 ]; then
        if [ -d "$HOME/.pi/agent" ] || have pi; then
            link_own harnesses/pi/a3i.js "$HOME/.pi/agent/extensions/a3i.js"
        fi
        if [ -d "$HOME/.omp/agent" ] || have omp; then
            link_own harnesses/pi/a3i.js "$HOME/.omp/agent/extensions/a3i.js"
        fi
        install_harness omp models.yml
        install_harness pi auth.json
        install_harness pi models.json pi_models
    else
        say "harness configuration skipped"
    fi
}

# ---- what would happen ----------------------------------------------------

if [ "$CHECK" = 1 ]; then
    step "Would do"
    if [ "$on_cmdline" = 0 ] || [ "$on_boot" = 0 ]; then
        if [ "$DO_KERNEL" = 0 ]; then
            say "kernel argument left alone (--no-kernel); a3i-llama stays stopped without it"
        elif ! have grubby; then
            say "no grubby: put $want_arg on the boot entries yourself"
        else
            say "ask, then: sudo grubby --update-kernel=ALL --args='$want_arg'"
        fi
    fi
    if [ "$LOCAL" = 1 ]; then
        say "use $DIR at $RELEASE as it is"
    elif [ "$MOVE" = 1 ]; then
        say "move $DIR forward to $REF at $RELEASE; if it changed, go on with its own install.sh"
    else
        say "clone $REPO ($REF) into $DIR"
    fi
    if [ "$WINGSUIT" = 1 ]; then
        say "verify the Qwen4 shards, projector and four speech assets; build $DIR/deps/wingsuit"
        say "register Wingsuit with Plasma for global shortcuts"
        say "ask whether to turn desktop accessibility on for Hold to act (wingsuit/accessibility.sh)"
    fi
    if [ "$AUTO_UPDATE" = 0 ]; then
        say "auto-update off: disable a3i-update.timer"
    elif [ "$AUTO_UPDATE" = 1 ] || [ ! -L "$UNIT_DIR/a3i-update.timer" ]; then
        say "auto-update on: enable a3i-update.timer (after login and daily)"
    else
        say "auto-update: as set before"
    fi
    if [ -n "$LLAMA_SRC" ]; then
        say "patch the llama.cpp tree at $LLAMA_SRC"
    else
        say "patch llama.cpp $LLAMA_REF"
    fi
    if [ "$DO_BUILD" = 1 ]; then
        say "build llama-server and a3i-governor, afresh if the build recipe changed"
    else
        say "build skipped (--no-build)"
    fi
    if [ "$DO_SERVICES" = 0 ]; then
        say "services skipped (--no-services)"
    elif [ "$DIR" = "$HOME/a3i" ]; then
        say "link, enable and restart ${UNITS[*]} in $UNIT_DIR"
        if [ -f "$CALIBRATION" ]; then
            say "revalidate the local calibration; use normal settings if it no longer matches"
        fi
        if [ -n "$CTX" ]; then
            say "write $CONTEXT_CONF: A3I_CTX=$CTX, HK_SYSMEM=$HEAP${LAZY:+, A3I_LAZY=1}${CACHE_RAM:+, LLAMA_ARG_CACHE_RAM=$CACHE_RAM}"
        fi
        if [ "$SLOT_CACHE" = 0 ]; then
            say "slot cache off: remove $SLOT_CONF"
        elif [ -n "$SLOT_CACHE" ]; then
            say "write $SLOT_CONF: A3I_SLOT_CACHE_GB=$SLOT_CACHE"
        fi
    else
        say "services skipped: the units name %h/a3i, and --dir is $DIR"
    fi
    if [ "$DO_WIDGET" = 1 ]; then
        say "install the panel widget $WIDGET_ID; the first time, put it at the right end of the panel"
        say "restart Plasma Shell if the running one predates the installed widget"
    else
        say "widget skipped (--no-widget)"
    fi
    install_harnesses
    exit 0
fi

# ---- the repository -------------------------------------------------------

# From here on the machine changes: the widget shows it orange, and red if the run fails.
trap on_exit EXIT
if [ "$AUTO" = 0 ]; then
    update_state applying
fi

# The units name %h/a3i, so another --dir means services that cannot find the binaries.
if [ "$DIR" != "$HOME/a3i" ] && [ "$DO_SERVICES" = 1 ]; then
    warn "the units in systemd/ name %h/a3i, so the services are skipped for --dir $DIR"
    DO_SERVICES=0
fi

step "Repository at $DIR"
if [ "$LOCAL" = 1 ]; then
    say "using $DIR at $RELEASE as it is"
elif [ "$MOVE" = 1 ]; then
    say "moving forward to $REF at $RELEASE"
    old_head=$(git -C "$DIR" rev-parse HEAD)
    git -C "$DIR" checkout -q -B "$REF" "$TARGET"
    # Nothing but the package step has changed the machine so far. The rest belongs to the
    # revision now checked out: its installer knows what its units and its build need.
    new_head=$(git -C "$DIR" rev-parse HEAD)
    if [ "$new_head" != "$old_head" ] && [ "${A3I_REEXEC:-}" != "$new_head" ]; then
        say "a3i changed: going on with the installer of $(git -C "$DIR" rev-parse --short HEAD)"
        A3I_REEXEC=$new_head A3I_OLD_HEAD=${A3I_OLD_HEAD:-$old_head} A3I_UPDATE_FROM=$UPDATE_FROM \
            A3I_REF=$REF A3I_PKGS_INSTALLED="${A3I_PKGS_INSTALLED:-} ${NEEDPKG[*]-}" \
            exec bash "$DIR/install.sh" ${ARGS[@]+"${ARGS[@]}"}
    fi
elif [ -e "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
    say "using the $DIR already there (not a git clone)"
else
    mkdir -p "$(dirname "$DIR")"
    say "cloning $REPO at $REF"
    git ${git_auth[@]+"${git_auth[@]}"} clone --depth 1 --branch "$REF" "$REPO" "$DIR"
fi

for d in patch governor systemd; do
    if [ ! -d "$DIR/$d" ]; then
        die "$DIR has no $d/: is $REF an a3i branch?"
    fi
done

if [ ${#downloads[@]} -gt 0 ]; then
    step "Model downloads"
    fetch_models
fi

if [ "$WINGSUIT" != 0 ]; then
    step "Wingsuit · Experimental"
    model_info qwen4
    "$DIR/wingsuit/setup.sh" "$WINGSUIT" "${model_files[@]}"
    python3 -B "$DIR/wingsuit/register.py"
    # Desktop-wide, so only on an answer given at the terminal: never with -y or --auto.
    if [ "$WINGSUIT" = 1 ] && [ ! -f "$UNIT_DIR/at-spi-dbus-bus.service.d/a3i-wingsuit.conf" ]; then
        say "Hold to act needs desktop accessibility (AT-SPI), which Plasma leaves off."
        say "While it is on, any local accessibility client can read the controls of your windows."
        if [ "$YES" = 0 ] && ask "Turn desktop accessibility on, now and at each login?"; then
            "$DIR/wingsuit/accessibility.sh" on
        else
            say "accessibility left off; $DIR/wingsuit/accessibility.sh on turns it on later"
        fi
    fi
fi

# ---- the kernel argument --------------------------------------------------

kernel_state=present
reboot_needed=0
if [ "$on_cmdline" != 1 ] || [ "$on_boot" != 1 ]; then
    step "Kernel command line"
    without="a3i-llama stays stopped without it"
    question="add $want_arg to every boot entry?"
    if [ "$want_arg" != "$KERNEL_ARG" ]; then
        question="asahi.debug_flags=$lacking is set already; set $want_arg on every boot entry (those bits, and compute preemption)?"
    fi
    if [ "$on_cmdline" != 1 ]; then
        kernel_state=absent
    else
        without="a3i-llama runs now, and stays stopped after the next reboot"
    fi
    if [ "$DO_KERNEL" = 0 ]; then
        say "left alone (--no-kernel); $without"
    elif ! have grubby; then
        warn "no grubby: put $want_arg on the boot entries yourself"
    elif ask "$question"; then
        sudo_run grubby --update-kernel=ALL --args="$want_arg"
        kernel_state=added
        if [ "$on_cmdline" != 1 ]; then
            reboot_needed=1
            say "on every boot entry, and in /etc/kernel/cmdline for later kernels; it takes effect at the next boot"
        else
            say "on every boot entry, and in /etc/kernel/cmdline for later kernels; the running kernel has it already"
        fi
    else
        say "not added; $without"
    fi
fi
# An earlier run added it and it is on the command line now: still ours.
if [ "$kernel_state" = present ] && [ "$prev_kernel_state" = added ]; then
    kernel_state=added
fi

# ---- llama.cpp ------------------------------------------------------------

SRC=$DIR/build-src
BUILT=$DIR/build-a3i
RESTART=1                                # 0: this update changes nothing the services run
RESTART_DUE=$BUILT/.a3i-restart-due      # there from new binaries until the restart onto them
own_clone=0   # 1: build-src is this script's clone of $LLAMA_REPO, so it may be reset

step "llama.cpp $LLAMA_REF"
if [ -n "$LLAMA_SRC" ]; then
    if [ ! -d "$LLAMA_SRC" ]; then
        die "--llama-src $LLAMA_SRC is not a directory"
    fi
    SRC=$(realpath "$LLAMA_SRC")
    if [ "$SRC" = "$DIR/build-src" ]; then
        die "cannot use $DIR/build-src both as --llama-src and as the fetched tree"
    fi
    say "building from $SRC"
elif [ -d "$SRC/.git" ] && [ "$(git -C "$SRC" describe --tags --exact-match HEAD 2>/dev/null || echo)" = "$LLAMA_REF" ]; then
    own_clone=1
    say "already at $SRC ($LLAMA_REF)"
elif [ -d "$SRC/.git" ] && [ "$(git -C "$SRC" remote get-url origin 2>/dev/null || echo)" = "$LLAMA_REPO" ]; then
    # This script's clone at another tag: the pin moved. The old tag's patches go with it.
    own_clone=1
    say "moving $SRC to $LLAMA_REF"
    git ${git_auth[@]+"${git_auth[@]}"} -C "$SRC" fetch --depth 1 origin "refs/tags/$LLAMA_REF:refs/tags/$LLAMA_REF"
    git -C "$SRC" checkout -qf "$LLAMA_REF"
    git -C "$SRC" clean -fdq
elif [ -f "$SRC/CMakeLists.txt" ]; then
    # Left from an earlier hand build, a copy of some tree: kept, and the patch step below says
    # whether it fits, instead of this step deleting a tree whose version it cannot read.
    say "keeping the existing $SRC; the patch step checks it"
else
    # Into build-src.part, then renamed: an interrupted clone leaves no build-src that the
    # tag check above would take for a whole tree.
    rm -rf "$SRC" "$SRC.part"
    say "fetching $LLAMA_REPO at $LLAMA_REF"
    git ${git_auth[@]+"${git_auth[@]}"} clone --depth 1 --branch "$LLAMA_REF" "$LLAMA_REPO" "$SRC.part"
    mv "$SRC.part" "$SRC"
    own_clone=1
fi

# ---- build ----------------------------------------------------------------

# Applies each patch, or finds it applied. Returns 1 at the first that is neither, which is a
# tree of another version, or one that holds an earlier version of the patch.
apply_patches() {
    local p name
    for p in "$DIR/patch/ggml-vulkan-pace.patch" "$DIR/patch/ggml-vulkan-low-priority.patch" \
        "$DIR/patch/ggml-vulkan-honeykrisp-tiles.patch" "$DIR/patch/llama-server-cache.patch" \
        "$DIR/patch/ggml-cpu-arm.patch"; do
        if [ ! -f "$p" ]; then
            die "missing $p"
        fi
        name=$(basename "$p")
        if patch -p1 -N --dry-run -d "$SRC" -i "$p" >/dev/null 2>&1; then
            patch -p1 -N -d "$SRC" -i "$p" >/dev/null
            say "$name: applied to $SRC"
        elif patch -p1 -R --dry-run -d "$SRC" -i "$p" >/dev/null 2>&1; then
            say "$name: already applied to $SRC"
        else
            failed=$name
            return 1
        fi
    done
}

# --auto restarts the services, which unloads the model and ends a running request. It waits
# for a moment that costs nobody anything: no model loaded, or one at rest with nobody at the
# desktop (the governor's idle, which counts input and inhibitors such as a video) for QUIET_S
# seconds in a row.
wait_quiet() {
    local quiet=0 id status slots
    update_state waiting
    say "waiting for no model, or for nobody at the desktop for $QUIET_S s"
    while :; do
        # No router or no governor: nothing to interrupt, or nothing working to keep.
        id=$(curl -sf --max-time 5 http://127.0.0.1:8080/models | sed 's/{"id":"/\n/g' \
            | grep -E '"status":\{"value":"(loaded|sleeping|loading|downloading)"' | cut -d'"' -f1 | head -n 1) || true
        [ -n "$id" ] || break
        status=$(curl -sf --max-time 5 http://127.0.0.1:8088/a3i/status) || break
        slots=$(curl -sf --max-time 5 -G --data-urlencode "model=$id" --data autoload=false \
            http://127.0.0.1:8088/slots) || slots=''
        if [[ "$status" == *'"desktop":"idle"'* ]] && [[ "$slots" != *'"is_processing":true'* ]]; then
            quiet=$(( quiet + 30 ))
            [ "$quiet" -lt "$QUIET_S" ] || break
        else
            quiet=0
        fi
        sleep 30
    done
    say "restarting now"
    update_state applying
}

build_governor() {
    ( cd "$DIR/governor" && "$CARGO" build --release ) || die "the governor did not build"
    if [ ! -x "$DIR/governor/target/release/a3i-governor" ]; then
        die "the build left no a3i-governor"
    fi
}

# The drop-in with this machine's memory settings.
context_conf() {
    printf '# Written by a3i install.sh for this machine'"'"'s RAM; uninstall.sh removes it.\n[Service]\nEnvironment=A3I_CTX=%s\nEnvironment=HK_SYSMEM=%s\n%s%s' \
        "$CTX" "$HEAP" "${LAZY:+$'Environment=A3I_LAZY=1\n'}" "${CACHE_RAM:+Environment=LLAMA_ARG_CACHE_RAM=$CACHE_RAM$'\n'}"
}

# Whether the services already run all that this release would restart them for: the server's
# binaries, the governor, their units, the scripts those start and the memory settings. A
# release of the README, the lab or the widget leaves them, and the loaded model, alone.
# Anything that cannot be told counts as changed, and so does a local calibration, which the
# router checks against the new release when it starts. A new thing the services read when they
# start belongs in here.
services_current() {
    local ref out governor before
    [ ! -e "$RESTART_DUE" ] && [ ! -f "$CALIBRATION" ] || return 1
    out=$(rsync -aniO --delete "$BUILT/bin/" "$DIR/lab/llama-paced/bin/" 2>&1) && [ -z "$out" ] || return 1
    ref=$(sed -n 's/^ref=//p' "$STATE" 2>/dev/null) && [ -n "$ref" ] || return 1
    git -C "$DIR" diff --quiet "$ref" HEAD -- governor ':(exclude)governor/*.md' \
        systemd/a3i-llama.service systemd/a3i-governor.service \
        systemd/a3i-presets systemd/a3i-preempt 2>/dev/null || return 1
    if [ -n "$CTX" ]; then
        context_conf | cmp -s - "$CONTEXT_CONF" || return 1
    fi
    # The same source can still make another binary: a new compiler, or a build of local edits.
    governor=$DIR/governor/target/release/a3i-governor
    before=$(stat -c '%i %Y' "$governor" 2>/dev/null) || return 1
    build_governor
    if [ "$(stat -c '%i %Y' "$governor")" != "$before" ]; then
        touch "$RESTART_DUE"
        return 1
    fi
}

step "Patches"
failed=''
if ! apply_patches; then
    # The tree holds what an earlier revision of patch/ made of it. In this script's own clone
    # that is put back to the tag and patched again; a tree from elsewhere is not touched.
    if [ "$own_clone" = 1 ]; then
        say "$failed changed since $SRC was patched: back to $LLAMA_REF, and again"
        git -C "$SRC" checkout -qf HEAD
        git -C "$SRC" clean -fdq
        failed=''
        apply_patches || true
    fi
    if [ -n "$failed" ]; then
        die "$failed does not apply to $SRC. a3i's patches are for llama.cpp $LLAMA_REF:
    --llama-ref for a version they do fit, or --llama-src for a tree already patched"
    fi
fi

if [ "$DO_BUILD" = 1 ]; then
    step "llama-server (this takes a while)"
    # The CPU backend is a library per ARM feature level, and the server loads the one that
    # fits the machine: the build DOSSIER.md 4.16 measured.
    cmake_args=(-G Ninja -DCMAKE_BUILD_TYPE=Release
        -DCMAKE_C_COMPILER=clang -DCMAKE_CXX_COMPILER=clang++
        -DGGML_VULKAN=ON -DGGML_OPENMP=ON -DGGML_NATIVE=OFF
        -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON
        -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF
        -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_APP=OFF)
    if [ -e "$DIR/deps/prefix/share/cmake/SPIRV-Headers/SPIRV-HeadersConfig.cmake" ]; then
        cmake_args+=(-DCMAKE_PREFIX_PATH="$DIR/deps/prefix")
    fi
    # cmake keeps the compiler and the kind of libraries a build directory began with, so a
    # directory configured another way (an earlier revision's, a hand build's) is not reused.
    recipe="$SRC ${cmake_args[*]}"
    if [ -e "$BUILT" ] && [ "$(cat "$BUILT/.a3i-recipe" 2>/dev/null || true)" != "$recipe" ]; then
        say "the build recipe changed: building $BUILT afresh"
        rm -rf "$BUILT"
    fi
    cmake -S "$SRC" -B "$BUILT" "${cmake_args[@]}"
    printf '%s\n' "$recipe" >"$BUILT/.a3i-recipe"
    NINJA_STATUS='[%f/%t] ' cmake --build "$BUILT" --target llama-server 2>&1 | build_progress
    update_state applying
    # The router starts a llama-server from lab/llama-paced/bin for each model it loads, so new
    # binaries there would meet the old router. An update puts them there when it restarts.
    if [ "$AUTO" = 1 ]; then
        if services_current; then
            RESTART=0
            say "nothing the services run has changed: they keep running, and so does a loaded model"
        else
            wait_quiet
        fi
    fi
    if [ "$RESTART" = 1 ]; then
        touch "$RESTART_DUE"
        mkdir -p "$DIR/lab/llama-paced/bin"
        rsync -a --delete "$BUILT/bin/" "$DIR/lab/llama-paced/bin/"
        if [ ! -x "$DIR/lab/llama-paced/bin/llama-server" ]; then
            die "the build left no llama-server in $DIR/lab/llama-paced/bin"
        fi

        step "a3i-governor"
        build_governor
    fi
else
    say "build skipped (--no-build)"
fi

# ---- models, services -----------------------------------------------------

mkdir -p "$HOME/models"
if [ -z "$(ls -A "$HOME/models" 2>/dev/null)" ]; then
    warn "nothing under ~/models yet: a GGUF file, or a directory holding a model and its mmproj-*.gguf"
fi

services=none
if [ "$AUTO" = 1 ]; then
    services=$(sed -n 's/^services=//p' "$STATE" 2>/dev/null || true)
fi
if [ "$DO_SERVICES" = 1 ]; then
    step "Services"
    # Auto-update is on for a new install and for one from before it existed; after that the
    # timer's state is the setting, which the panel widget's settings switch too.
    if [ -z "$AUTO_UPDATE" ] && [ "$AUTO" = 0 ]; then
        AUTO_UPDATE=1
        if [ -L "$UNIT_DIR/a3i-update.timer" ] && ! systemctl --user -q is-enabled a3i-update.timer 2>/dev/null; then
            AUTO_UPDATE=0
        fi
    fi
    mkdir -p "$UNIT_DIR"
    for u in "${UNITS[@]}" a3i-update.service a3i-update.timer; do
        ln -sfn "$DIR/systemd/$u" "$UNIT_DIR/$u"
    done
    if [ -n "$CTX" ]; then
        mkdir -p "${CONTEXT_CONF%/*}"
        context_conf >"$CONTEXT_CONF"
        say "context: $CTX tokens per model, GPU heap $(( HEAP / 1048576 )) MiB${LAZY:+, lookup tables read from the model file}${CACHE_RAM:+, up to $CACHE_RAM MiB of earlier prompts} ($CONTEXT_CONF)"
    fi
    # The same script the panel widget's switch runs; the restart below brings it into effect.
    if [ -n "$SLOT_CACHE" ]; then
        "$DIR/systemd/a3i-slot-cache" --write-only "$SLOT_CACHE"
    fi
    if [ "$SLOT_CACHE" = 0 ]; then
        say "slot cache: off; saved slots stay in ~/.cache/a3i/slots until curl -X DELETE http://127.0.0.1:8088/a3i/slots or rm"
    elif [ -n "$SLOT_CACHE" ]; then
        say "slot cache: up to $SLOT_CACHE GiB in ~/.cache/a3i/slots ($SLOT_CONF)"
    elif [ -f "$SLOT_CONF" ]; then
        say "slot cache: as set before ($SLOT_CONF)"
    fi
    if [ -f "$CALIBRATION" ]; then
        say "revalidating the local calibration against this build"
        if ! python3 -B "$DIR/lab/calibrate.py" revalidate; then
            warn "calibration did not validate; the router checks again at startup and skips mismatches. Use calibrate.py rollback to remove it"
        fi
    fi
    if ! systemctl --user daemon-reload 2>/dev/null; then
        warn "no systemd user session to reach: run this inside the desktop session"
        warn "  systemctl --user enable --now ${UNITS[*]}"
    else
        # With the argument newly added it is not in effect yet, so starting now would only
        # let the units fail their Condition: enable, and they come up at the next login.
        # Otherwise restart, not start: services running since before this run still have the
        # old binaries and units, and the loaded model goes with the restart. An update by
        # itself leaves stopped or disabled services as the user left them.
        if [ "$AUTO_UPDATE" = 1 ]; then
            if systemctl --user enable --now a3i-update.timer; then
                say "auto-update: on (after login and daily; --no-auto-update or the widget's settings turn it off)"
            else
                warn "systemctl --user failed: systemctl --user enable --now a3i-update.timer"
            fi
        elif [ "$AUTO_UPDATE" = 0 ]; then
            systemctl --user disable --now a3i-update.timer 2>/dev/null || true
            say "auto-update: off (--auto-update or the widget's settings turn it on)"
        fi
        if [ "$RESTART" = 0 ]; then
            say "services left running"
        elif [ "$AUTO" = 1 ]; then
            if systemctl --user try-restart "${UNITS[@]}"; then
                rm -f "$RESTART_DUE"
            else
                warn "systemctl --user failed: systemctl --user restart ${UNITS[*]}"
            fi
        elif ! systemctl --user enable "${UNITS[@]}"; then
            warn "systemctl --user failed: systemctl --user enable --now ${UNITS[*]}"
        elif [ "$reboot_needed" = 1 ]; then
            services=enabled
            say "enabled: both start at the next login, after the reboot"
        elif [ "$on_cmdline" = 0 ]; then
            services=enabled
            say "enabled; a3i-llama stays stopped until the kernel argument is there"
        elif systemctl --user restart "${UNITS[@]}"; then
            services=enabled
            rm -f "$RESTART_DUE"
        else
            warn "systemctl --user failed: systemctl --user restart ${UNITS[*]}"
        fi
    fi
    if [ "$services" = enabled ] && [ "$reboot_needed" = 0 ] && [ "$on_cmdline" = 1 ]; then
        say "waiting for the router on 127.0.0.1:8080"
        if curl -sf -o /dev/null --retry 60 --retry-delay 1 --retry-all-errors http://127.0.0.1:8080/health; then
            say "llama-server answers; the governor is on http://127.0.0.1:8088"
        else
            warn "no answer within 60 s: systemctl --user status a3i-llama"
        fi
    fi
fi

# ---- the panel widget -----------------------------------------------------
# Puts one instance at the end of the panel that holds the system tray, or of the first panel:
# on the default bottom panel, the lower right corner, after the clock and Peek at Desktop (a
# widget added without a point goes last). Through Plasma's scripting interface, so the running
# shell shows it and saves it in its layout. Prints tray, panel, present (an instance is on a
# panel or the desktop already), none (no panel), or nothing without a Plasma session to reach.
place_widget() {
    have gdbus || return 0
    gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell \
        --method org.kde.PlasmaShell.evaluateScript "
var id = '$WIDGET_ID', all = panels(), n = 0, p = null, where = 'panel';
all.concat(desktops()).forEach(function (c) { n += c.widgets(id).length; });
all.forEach(function (c) {
    if (!p && c.widgets('org.kde.plasma.systemtray').length) { p = c; where = 'tray'; }
});
if (!p && all.length) { p = all[0]; }
if (n > 0) {
    print('present');
} else if (!p) {
    print('none');
} else {
    p.addWidget(id);
    print(where);
}" 2>/dev/null | grep -o 'tray\|panel\|present\|none' | head -n 1 || true
}

# A running Plasma keeps the widget it loaded, and an old widget beside a new governor and units
# shows them wrong. So whenever the installed package is newer than the running shell (this run
# or an earlier one put it there), the shell restarts, in --auto too: the panel blinks for a
# second. The update service is its own unit, so the shell's restart does not stop the run.
refresh_plasma() {
    local pid age newest started
    pid=$(pgrep -o -u "$USER" -x plasmashell) || return 0
    age=$(ps -o etimes= -p "$pid") || return 0
    newest=$(find "${XDG_DATA_HOME:-$HOME/.local/share}/plasma/plasmoids/$WIDGET_ID" \
        -printf '%C@\n' 2>/dev/null | sort -n | tail -n 1)
    newest=${newest%.*}
    started=$(( $(date +%s) - age ))
    [ -n "$newest" ] && [ "$newest" -ge "$started" ] || return 0
    if systemctl --user restart plasma-plasmashell; then
        say "restarted Plasma Shell: the panel shows the updated widget"
    else
        warn "could not restart Plasma Shell: the panel shows the updated widget after the next login"
    fi
}

# It uses no paths, so it goes in whatever --dir is.
widget=none
if [ "$DO_WIDGET" = 1 ]; then
    step "Panel widget"
    if ! have kpackagetool6; then
        warn "no kpackagetool6: not Plasma 6, widget skipped"
    elif [ ! -d "$DIR/plasmoid/package" ]; then
        warn "$DIR has no plasmoid/package: widget skipped"
    else
        act=--install
        if kpackagetool6 --type Plasma/Applet --show "$WIDGET_ID" >/dev/null 2>&1; then
            act=--upgrade
            # An unchanged package is left as it is, so its files' age still tells refresh_plasma
            # whether the running shell has loaded it.
            if diff -rq "$DIR/plasmoid/package" \
                "${XDG_DATA_HOME:-$HOME/.local/share}/plasma/plasmoids/$WIDGET_ID" >/dev/null 2>&1; then
                act=none
            fi
        fi
        if [ "$act" = none ] || kpackagetool6 --type Plasma/Applet "$act" "$DIR/plasmoid/package" >/dev/null; then
            widget=installed
            # Only when the package is new: an update leaves the panels as the user keeps them,
            # a widget taken off included.
            placed=''
            if [ "$act" = --install ]; then
                placed=$(place_widget)
            fi
            case "$placed" in
                tray)    say "widget installed and put at the right end of the panel, after the clock" ;;
                panel)   say "widget installed and put at the end of the panel" ;;
                present) say "widget installed; already on a panel" ;;
                *)       say "widget installed: right-click the panel, Add Widgets…, search for a3i" ;;
            esac
            refresh_plasma
        else
            warn "kpackagetool6 $act failed: widget not installed"
        fi
    fi
fi

step "Harnesses"
install_harnesses

# ---- record ---------------------------------------------------------------

# What uninstall.sh reads: what this put where, and whether the kernel argument came with it.
# The packages are those of every run: an update installs few or none, and uninstall still
# has to know what the first run brought.
# shellcheck disable=SC2086  # the lists are split into words on purpose
packages=$(printf '%s\n' $prev_packages ${A3I_PKGS_INSTALLED:-} ${NEEDPKG[@]+"${NEEDPKG[@]}"} \
    | awk 'NF && !seen[$0]++' | paste -sd' ' -)
umask 077
{
    printf 'a3i_state_version=1\n'
    printf 'installed_at=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    printf 'dir=%s\n'          "$DIR"
    printf 'ref=%s\n'          "$(git -C "$DIR" rev-parse --short HEAD 2>/dev/null || echo "$REF")"
    printf 'llama_src=%s\n'    "$SRC"
    printf 'built=%s\n'        "$BUILT"
    printf 'kernel_arg=%s\n'   "$kernel_state"
    printf 'services=%s\n'     "$services"
    printf 'widget=%s\n'       "$widget"
    if [ "$WINGSUIT" != 0 ] || { [ "$installed" = 1 ] && [ -f "$DIR/deps/wingsuit/.wingsuit" ]; }; then
        printf 'wingsuit=1\n'
    fi
    for key in "${!harness_sha[@]}"; do
        printf 'harness_%s=%s\n' "$key" "${harness_sha[$key]}"
    done
    printf 'unit_dir=%s\n'     "$UNIT_DIR"
    printf 'packages=%s\n'     "$packages"
} >"$STATE"

update_state current

step "Done"
say "record: $STATE (uninstall.sh reads it)"
if [ "$WINGSUIT" = 1 ]; then
    say "Wingsuit: load Qwen4-Wingsuit in the widget, then Open Wingsuit"
    say "or run $DIR/deps/wingsuit/a3i-wingsuit after loading the model"
fi
say "models: GGUF files under ~/models, then systemctl --user restart a3i-llama"
say "use port 8088, not 8080: the governor is what loosens the pace for an idle desktop"
say "  curl -s http://127.0.0.1:8088/v1/models"
say "uninstall: $DIR/uninstall.sh"
if [ "$reboot_needed" = 1 ]; then
    say "reboot to put the kernel argument to work"
fi
