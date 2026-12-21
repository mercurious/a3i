#!/usr/bin/env bash
# Desktop accessibility (AT-SPI) for Wingsuit's Hold to act: on | off | status.
#
# at-spi2-core 2.62 starts its bus with org.a11y.Status.IsEnabled false, and nothing
# in Plasma sets it. `on` sets it now and adds a drop-in that sets it each time the
# bus starts (login, crash, D-Bus activation); `off` removes the drop-in and clears it.
# It is desktop-wide: any local accessibility client can read controls while it is on.
set -euo pipefail

say() { printf 'a3i: Wingsuit: %s\n' "$*"; }

dropin_dir=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/at-spi-dbus-bus.service.d
conf=$dropin_dir/a3i-wingsuit.conf

live() {
    gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus \
        --method org.freedesktop.DBus.Properties."$@" 2>/dev/null
}

case "${1:-}" in
    on)
        mkdir -p "$dropin_dir"
        cat >"$conf" <<'EOF'
# a3i Wingsuit (wingsuit/accessibility.sh): desktop accessibility on whenever the
# accessibility bus starts, for Hold to act. `accessibility.sh off` removes this file.
[Service]
ExecStartPost=-/usr/bin/gdbus call --session --dest org.a11y.Bus --object-path /org/a11y/bus --method org.freedesktop.DBus.Properties.Set org.a11y.Status IsEnabled '<true>'
EOF
        systemctl --user daemon-reload
        if live Set org.a11y.Status IsEnabled '<true>' >/dev/null; then
            say "desktop accessibility on, now and at each login ($conf)"
        else
            say "wrote $conf; no accessibility bus to reach now, it is turned on when the bus starts"
        fi
        say "apps opened before now may need a restart before Hold to act sees them"
        ;;
    off)
        if [ -f "$conf" ]; then
            rm -f "$conf"
            rmdir "$dropin_dir" 2>/dev/null || true
            systemctl --user daemon-reload
            say "removed $conf"
        fi
        live Set org.a11y.Status IsEnabled '<false>' >/dev/null || true
        say "desktop accessibility off"
        ;;
    status)
        if [ -f "$conf" ]; then at_login=on; else at_login='not set by a3i'; fi
        now=$(live Get org.a11y.Status IsEnabled | tr -d '()<>,') || now=unreachable
        say "at login: $at_login; now: ${now:-unreachable}"
        ;;
    *)
        printf 'usage: %s on | off | status\n' "${0##*/}" >&2
        exit 2
        ;;
esac
