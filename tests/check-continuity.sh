#!/bin/bash
# Isolated buses only. No host Bluetooth or network configuration.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="${PYTHONPATH_PL:-$PWD/../src}"
export HOME=$(mktemp -d)
trap 'rm -rf "$HOME"' EXIT
export XDG_RUNTIME_DIR="$HOME" GSETTINGS_BACKEND=memory
unset DBUS_SYSTEM_BUS_ADDRESS DBUS_SESSION_BUS_ADDRESS
xvfb-run -a dbus-run-session -- bash -ec '
    export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
    unset DBUS_SESSION_BUS_ADDRESS
    python3 -m dbusmock -t networkmanager >"$HOME/nm" &
    python3 -m dbusmock -t bluez5 >"$HOME/bt" &
    timeout 10 gdbus wait --system org.bluez
    timeout 10 gdbus wait --system org.freedesktop.NetworkManager
    python3 wayland/networks.py
    dbus-run-session -- python3 check-continuity.py
    dbus-run-session -- python3 check-android.py
'
