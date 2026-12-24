#!/usr/bin/env bash
# a3i uninstaller.
#
#   ~/a3i/uninstall.sh [--yes] [--check] [--keep-packages]
#
# Stops and disables the two user services and the update timer, unlinks their units from
# ~/.config/systemd/user and removes the context drop-in install.sh wrote there, removes the
# Plasma panel widget and takes it off the panels, unchanged harness configs created by
# install.sh, its links to the a3i command and the Pi and omp extension, what install.sh
# built (build-src, build-a3i, lab/llama-paced, governor/target, deps), the lab's own
# build (build-a3i-clang, lab/llama-paced-clang), the
# pace control block, the router's preset file, the update state, the kernel
# argument if install.sh added it, and the packages install.sh installed. The checkout itself,
# ~/models and the lab results are left: delete the checkout when you are done with it.
#
# install.sh records what it did in .a3i-install.env next to this script. Without that
# record this works from what is on disk, and asks before anything outside the checkout.
set -euo pipefail

PREEMPT_BIT=$((1 << 48))             # compute preemption, of asahi.debug_flags
KERNEL_ARG="asahi.debug_flags=$PREEMPT_BIT"
UNITS=(a3i-llama.service a3i-governor.service a3i-update.timer a3i-update.service)
WIDGET_ID=io.github.mercurious.a3i
BUILT_PATHS=(build-src build-src.part build-a3i build-a3i-clang deps lab/llama-paced lab/llama-paced-clang
             governor/target)

KEEP_PACKAGES=0 YES=0 CHECK=0
left=0   # 1 once something the install record accounts for stays: the record stays with it
kernel_state=unknown
packages=''
SUDO_ASKED=0

say()  { printf 'a3i: %s\n' "$*"; }
warn() { printf 'a3i: warning: %s\n' "$*" >&2; }
die()  { printf 'a3i: error: %s\n' "$*" >&2; exit 1; }
step() { printf '\na3i: == %s\n' "$*"; }
have() { command -v "$1" >/dev/null 2>&1; }

usage() {
    cat <<'EOF'
usage: uninstall.sh [--dir DIR] [--keep-packages] [--yes] [--check]

  --dir DIR          the a3i checkout    (default: where this script is, else ~/a3i)
  --keep-packages    leave the packages installed by install.sh in place
  --yes              do not ask
  --check            say what would be removed, change nothing
EOF
}

ask() {
    if [ "$YES" = 1 ]; then
        return 0
    fi
    if [ "$CHECK" = 1 ]; then
        return 1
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

sudo_run() {
    if [ "$SUDO_ASKED" = 0 ]; then
        SUDO_ASKED=1
        if sudo -n true 2>/dev/null; then
            :
        elif [ -e /dev/tty ]; then
            sudo -v </dev/tty || die "sudo was refused"
        else
            die "sudo needs a password and there is no terminal to ask for it: run this from a terminal"
        fi
    fi
    sudo "$@"
}

state_get() {   # state_get <key>
    sed -n "s/^$1=//p" "$STATE" 2>/dev/null | head -1
}

self=${BASH_SOURCE[0]}
DIR=${A3I_DIR:-}
if [ -z "$DIR" ]; then
    DIR=$(cd -- "$(dirname -- "$self")" && pwd)
fi

while [ $# -gt 0 ]; do
    case "$1" in
        --dir)           DIR=$2; shift 2 ;;
        --keep-packages) KEEP_PACKAGES=1; shift ;;
        -y|--yes)        YES=1; shift ;;
        --check)         CHECK=1; shift ;;
        -h|--help)       usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done

DIR=$(realpath -m "$DIR")
STATE=$DIR/.a3i-install.env
UNIT_DIR=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user

# ---- what install.sh did --------------------------------------------------

if [ -f "$STATE" ]; then
    say "record: $STATE"
    recorded=$(state_get dir)
    if [ -n "$recorded" ] && [ -z "${A3I_DIR:-}" ]; then
        DIR=$(realpath -m "$recorded")
    fi
    recorded=$(state_get unit_dir)
    if [ -n "$recorded" ]; then
        UNIT_DIR=$recorded
    fi
    kernel_state=$(state_get kernel_arg)
    packages=$(state_get packages)
    [ -n "$kernel_state" ] || kernel_state=unknown
else
    say "no record at $STATE: working from what is on disk"
fi

step "Looking at $DIR"
if [ ! -d "$DIR" ] || [ ! -d "$DIR/systemd" ]; then
    # Piped to bash, or run from elsewhere: fall back to where install.sh puts the checkout.
    if [ "$DIR" != "$HOME/a3i" ] && [ -d "$HOME/a3i/systemd" ]; then
        DIR=$HOME/a3i
    fi
fi
if [ ! -d "$DIR" ]; then
    die "$DIR is not there (use --dir)"
fi
if [ ! -d "$DIR/systemd" ] || [ ! -d "$DIR/governor" ]; then
    die "$DIR has no systemd/ and governor/: not an a3i checkout (use --dir)"
fi

# The bit, not the argument's text: other debug bits may share the number (systemd/a3i-preempt).
on_cmdline=0
running_flags=''
if [ -x "$DIR/systemd/a3i-preempt" ]; then
    running_flags=$("$DIR/systemd/a3i-preempt" --flags)
    if "$DIR/systemd/a3i-preempt"; then
        on_cmdline=1
    fi
elif grep -q "$KERNEL_ARG" /proc/cmdline; then
    on_cmdline=1
    running_flags=$PREEMPT_BIT
fi

# ---- services -------------------------------------------------------------

step "Services"
linked=()
for u in "${UNITS[@]}"; do
    # -L as well as -e: a link left dangling by a moved checkout is a3i's too.
    if [ -e "$UNIT_DIR/$u" ] || [ -L "$UNIT_DIR/$u" ] \
       || [ -e "$UNIT_DIR/graphical-session.target.wants/$u" ] || [ -L "$UNIT_DIR/graphical-session.target.wants/$u" ] \
       || [ -L "$UNIT_DIR/timers.target.wants/$u" ] \
       || [ -e "$UNIT_DIR/$u.d/a3i-context.conf" ] || [ -e "$UNIT_DIR/$u.d/a3i-slot-cache.conf" ] \
       || [ -e "$UNIT_DIR/$u.d/a3i-calibration.conf" ]; then
        linked+=("$u")
    fi
done
services=kept
if [ ${#linked[@]} -gt 0 ]; then
    if ask "stop and disable ${linked[*]}, and take their units out of $UNIT_DIR?"; then
        services=removed
        if systemctl --user disable --now "${UNITS[@]}" 2>/dev/null; then
            say "stopped and disabled"
        else
            warn "systemctl --user could not do it: no user session, or already stopped"
        fi
        state_dir=${XDG_STATE_HOME:-$HOME/.local/state}/a3i
        if [ -f "$state_dir/calibration/activation.json" ]; then
            python3 -B "$DIR/lab/calibration_install.py" uninstall "$UNIT_DIR" \
                || die "could not undo the local calibration; kept its recovery record"
        fi
        systemctl --user daemon-reload 2>/dev/null || true
        for u in "${linked[@]}"; do
            for link in "$UNIT_DIR/$u" "$UNIT_DIR/graphical-session.target.wants/$u" "$UNIT_DIR/timers.target.wants/$u"; do
                [ -L "$link" ] || continue
                case "$(readlink -f "$link" 2>/dev/null)" in
                    "$DIR/systemd/$u")
                        rm -f "$link"
                        say "removed $link"
                        ;;
                    *)
                        warn "$link points at $(readlink "$link"), not into $DIR: left alone"
                        ;;
                esac
            done
            for conf in a3i-context.conf a3i-slot-cache.conf; do
                if [ -f "$UNIT_DIR/$u.d/$conf" ]; then
                    rm -f "$UNIT_DIR/$u.d/$conf"
                    rmdir "$UNIT_DIR/$u.d" 2>/dev/null || true
                    say "removed $UNIT_DIR/$u.d/$conf"
                fi
            done
        done
        # Saved conversations: private, and of no use without the models' servers.
        slots=${XDG_CACHE_HOME:-$HOME/.cache}/a3i
        if [ -d "$slots/slots" ]; then
            rm -rf -- "$slots/slots"
            rmdir "$slots" 2>/dev/null || true
            say "removed $slots/slots (the governor's saved slots)"
        fi
        if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -e "$XDG_RUNTIME_DIR/a3i-pace" ]; then
            rm -f "$XDG_RUNTIME_DIR/a3i-pace"
            say "removed $XDG_RUNTIME_DIR/a3i-pace (the pace control block)"
        fi
        if [ -n "${XDG_RUNTIME_DIR:-}" ] && [ -e "$XDG_RUNTIME_DIR/a3i-models.ini" ]; then
            rm -f "$XDG_RUNTIME_DIR/a3i-models.ini"
            say "removed $XDG_RUNTIME_DIR/a3i-models.ini (the router's preset file)"
        fi
        if [ -d "$state_dir" ]; then
            rm -rf -- "$state_dir"
            say "removed $state_dir (the update state)"
        fi
    elif [ "$CHECK" = 1 ]; then
        say "would stop, disable and unlink ${linked[*]}"
    else
        say "services left as they are"
        left=1
    fi
else
    say "nothing of a3i linked in $UNIT_DIR"
fi

# ---- the panel widget -----------------------------------------------------

# Removing the package leaves each instance on a panel or the desktop in place, an error box
# until it is taken off by hand. Plasma's scripting interface takes them off at once, in the
# running shell and in its saved layout. Prints how many there were, or nothing without Plasma.
plasma_widgets() {   # plasma_widgets count|remove
    local act=''
    if [ "$1" = remove ]; then
        act='w.remove();'
    fi
    have gdbus || return 0
    gdbus call --session --dest org.kde.plasmashell --object-path /PlasmaShell \
        --method org.kde.PlasmaShell.evaluateScript \
        "var n = 0; panels().concat(desktops()).forEach(function (c) { c.widgets('$WIDGET_ID').forEach(function (w) { n++; $act }); }); print(n);" \
        2>/dev/null | grep -o '[0-9][0-9]*' | head -n 1 || true
}

widget=kept
if have kpackagetool6 && kpackagetool6 --type Plasma/Applet --show "$WIDGET_ID" >/dev/null 2>&1; then
    if ask "remove the panel widget $WIDGET_ID?"; then
        shown=$(plasma_widgets remove)
        kpackagetool6 --type Plasma/Applet --remove "$WIDGET_ID"
        widget=removed
        if [ -n "$shown" ]; then
            say "removed the panel widget, and took $shown instance(s) of it off the panels and the desktop"
        else
            say "removed the panel widget; no Plasma session to reach, so an instance still on a panel shows an error until it is taken off"
        fi
    elif [ "$CHECK" = 1 ]; then
        shown=$(plasma_widgets count)
        say "would remove the panel widget $WIDGET_ID${shown:+, and take $shown instance(s) of it off the panels and the desktop}"
    else
        say "panel widget left installed"
        left=1
    fi
else
    say "no a3i panel widget installed"
fi

# ---- desktop accessibility (Wingsuit) -------------------------------------

# Only the drop-in wingsuit/accessibility.sh writes; the running bus keeps its state
# until it next starts.
a11y_conf=$UNIT_DIR/at-spi-dbus-bus.service.d/a3i-wingsuit.conf
if [ -f "$a11y_conf" ]; then
    if ask "remove $a11y_conf (desktop accessibility on at each login, for Wingsuit)?"; then
        rm -f "$a11y_conf"
        rmdir "${a11y_conf%/*}" 2>/dev/null || true
        systemctl --user daemon-reload 2>/dev/null || true
        say "removed $a11y_conf"
    elif [ "$CHECK" = 1 ]; then
        say "would remove $a11y_conf"
    else
        say "desktop accessibility drop-in left in place"
        left=1
    fi
fi

# ---- harnesses ------------------------------------------------------------

# A later login can add credentials to Pi's auth.json. Only remove a regular
# file whose contents still match the template we actually installed.
remove_harness() {
    local path=$HOME/.$1/agent/$2 expected
    [ -f "$STATE" ] && [ -e "$path" ] || return 0
    expected=$(state_get "harness_${3:-$1}")
    [ -n "$expected" ] || return 0
    # Check after the question: the harness can save a login while we wait.
    if [ "$CHECK" = 0 ] && ! ask "remove $path if still unchanged?"; then
        left=1
    elif [ -L "$path" ] || [ ! -f "$path" ] || [ "$(sha256sum <"$path" | cut -d' ' -f1)" != "$expected" ]; then
        say "$path changed since installation: left alone"
    elif [ "$CHECK" = 1 ]; then
        say "would remove $path"
    else
        rm -f "$path"
        say "removed $path"
    fi
}

remove_harness omp models.yml
remove_harness pi auth.json
remove_harness pi models.json pi_models

# The command and the Pi and omp extension are links into the checkout.
for link in "$HOME/.local/bin/a3i:bin/a3i" "$HOME/.pi/agent/extensions/a3i.js:harnesses/pi/a3i.js" \
    "$HOME/.omp/agent/extensions/a3i.js:harnesses/pi/a3i.js"; do
    src=$DIR/${link##*:} link=${link%:*}
    [ -L "$link" ] && [ "$(readlink "$link")" = "$src" ] || continue
    if [ "$CHECK" = 1 ]; then
        say "would remove $link"
    else
        rm -f "$link"
        say "removed $link"
    fi
done

# ---- the kernel argument --------------------------------------------------

if [ "$kernel_state" = added ] && [ "$on_cmdline" = 1 ] && [ "$running_flags" != "$PREEMPT_BIT" ]; then
    # Something else has set bits beside a3i's since: the argument is no longer a3i's to remove.
    step "Kernel command line"
    say "asahi.debug_flags=$running_flags has other bits beside compute preemption: left alone"
    say "to take only a3i's bit out: sudo grubby --update-kernel=ALL --args='$(printf 'asahi.debug_flags=%u' "$((running_flags & ~PREEMPT_BIT))")'"
    left=1
elif [ "$kernel_state" = added ] && [ "$on_cmdline" = 1 ]; then
    step "Kernel command line"
    if ask "take $KERNEL_ARG out of every boot entry?"; then
        if have grubby; then
            sudo_run grubby --update-kernel=ALL --remove-args="$KERNEL_ARG"
            say "taken out of the boot entries; it takes effect at the next boot"
            kernel_state=removed
        else
            warn "no grubby here: take it out yourself"
            say "  sudo grubby --update-kernel=ALL --remove-args='$KERNEL_ARG'"
            left=1
        fi
    else
        say "left on the boot entries"
        left=1
    fi
    # /etc/kernel/cmdline is what later kernels boot with on this machine.
    if [ -e /etc/kernel/cmdline ] && grep -q "$KERNEL_ARG" /etc/kernel/cmdline; then
        if ask "take it out of /etc/kernel/cmdline too?"; then
            sudo_run sed -i "s/ $KERNEL_ARG//" /etc/kernel/cmdline
            say "taken out of /etc/kernel/cmdline"
        else
            say "left in /etc/kernel/cmdline: the next kernel will boot paced anyway"
            left=1
        fi
    fi
elif [ "$kernel_state" = added ]; then
    say "install.sh added $KERNEL_ARG, but it is not on the running kernel's command line"
    left=1
elif [ "$kernel_state" = unknown ]; then
    say "no record of whether $KERNEL_ARG came from install.sh: the kernel is left alone."
    say "to take it out: sudo grubby --update-kernel=ALL --remove-args='$KERNEL_ARG'"
fi

# ---- what was built -------------------------------------------------------

step "Build outputs under $DIR"
targets=()
for t in "${BUILT_PATHS[@]}"; do
    if [ -e "$DIR/$t" ]; then
        targets+=("$DIR/$t")
    fi
done
if [ ${#targets[@]} -gt 0 ]; then
    for t in "${targets[@]}"; do
        say "$t"
    done
    if ask "remove these?"; then
        desktop=io.github.mercurious.a3i.Wingsuit.desktop
        launcher=${XDG_DATA_HOME:-$HOME/.local/share}/applications/$desktop
        if [ -L "$launcher" ] && [ "$(readlink "$launcher")" = "$DIR/deps/$desktop" ]; then
            rm -- "$launcher"
        fi
        rm -rf -- "${targets[@]}"
        say "removed"
    elif [ "$CHECK" = 1 ]; then
        say "would remove ${#targets[@]} path(s)"
    else
        say "left in place"
    fi
else
    say "nothing built here"
fi

# ---- packages -------------------------------------------------------------

if [ -n "${packages// /}" ] && [ "$KEEP_PACKAGES" = 0 ]; then
    step "Packages install.sh installed"
    say "$packages"
    if ask "remove them?"; then
        # shellcheck disable=SC2086
        sudo_run dnf remove -y -- $packages
    elif [ "$CHECK" = 1 ]; then
        say "would run: sudo dnf remove -y -- $packages"
    else
        say "left installed"
        left=1
    fi
elif [ -n "${packages// /}" ]; then
    left=1
fi

# ---- what is left ---------------------------------------------------------

if [ -d "$HOME/models" ]; then
    say "~/models left alone: the GGUF files are yours"
fi

if [ "$CHECK" = 0 ]; then
    umask 077
    {
        printf 'a3i_state_version=1\n'
        printf 'uninstalled_at=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
        printf 'dir=%s\n'           "$DIR"
        printf 'kernel_arg=%s\n'    "$kernel_state"
        printf 'services=%s\n'      "$services"
        printf 'widget=%s\n'        "$widget"
        printf 'unit_dir=%s\n'      "$UNIT_DIR"
        printf 'packages=%s\n'      "$packages"
    } >"$STATE.uninstalled"
    say "record of this run: $STATE.uninstalled"
    # Left behind, the install record would still say installed, and the next install.sh
    # would take its kernel_arg for its own.
    if [ "$left" = 0 ] && [ -f "$STATE" ]; then
        rm -f "$STATE"
        say "removed the install record $STATE: nothing it accounts for is left"
    fi
fi

step "Done"
say "the checkout stays: $DIR (README, DOSSIER.md, lab results). rm -rf it when you are done with them"
