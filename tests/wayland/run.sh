#!/bin/bash
# Run as a non-root user in a disposable ALT p11 test container.
set -euo pipefail
cd "$(dirname "$0")"
case ${1:-} in
    GNOME) size=800x600 ;;
    KDE) size=1024x768 ;;
    *) echo "Usage: bash run.sh GNOME|KDE" >&2; exit 2 ;;
esac
test "$UID" != 0
export XDG_CURRENT_DESKTOP=$1
output=$(mktemp -d)
export SCREEN_DIR="$output"
echo "Screenshots: $output"
HOME=$(mktemp -d)
export HOME
# Wait for settings writers to exit after the private session bus shuts down.
trap 'sleep 1; rm -rf "$HOME"' EXIT
export XDG_RUNTIME_DIR="$HOME/run" XDG_CONFIG_HOME="$HOME/.config"
export XDG_CACHE_HOME="$HOME/.cache" XDG_DATA_HOME="$HOME/.local/share"
mkdir -m 700 "$XDG_RUNTIME_DIR"
unset WAYLAND_DISPLAY DBUS_SYSTEM_BUS_ADDRESS DBUS_SESSION_BUS_ADDRESS
export LIBGL_ALWAYS_SOFTWARE=1 QT_QUICK_BACKEND=software GSETTINGS_BACKEND=keyfile
# Use independent, disposable buses for the fake system and desktop session.
xvfb-run -a -s "-screen 0 ${size}x24" dbus-run-session -- bash -ec '
    export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
    unset DBUS_SESSION_BUS_ADDRESS
    exec dbus-run-session -- bash session.sh
'
