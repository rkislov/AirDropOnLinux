#!/bin/bash
# Test the installed application under private system/session buses and Xvfb.
set -euo pipefail
cd "$(dirname "$0")"
home=$(mktemp -d)
trap 'rm -rf "$home"' EXIT
export HOME=$home XDG_CONFIG_HOME=$home/config XDG_RUNTIME_DIR=$home/run
mkdir -m 700 "$XDG_RUNTIME_DIR"
xvfb-run -a dbus-run-session -- bash -ec '
    export DBUS_SYSTEM_BUS_ADDRESS=$DBUS_SESSION_BUS_ADDRESS
    unset DBUS_SESSION_BUS_ADDRESS
    python3 -m dbusmock -t networkmanager >"$HOME/nm" &
    timeout 10 gdbus wait --system org.freedesktop.NetworkManager
    exec dbus-run-session -- bash -es
' <<'TEST'
python3 -m dbusmock -t notification_daemon >"$HOME/notifications" &
timeout 10 gdbus wait --session org.freedesktop.Notifications
alt-phone-link --watch &
pid=$!
trap 'kill "$pid" 2>/dev/null || true' EXIT
timeout 10 gdbus wait --session ru.altlinux.PhoneLink
sleep 1
python3 wayland/networks.py
sleep 2
grep 'Notify ' "$HOME/notifications" | grep iPhone | grep 'Pixel 9'
if grep 'Notify .*Home Wi-Fi' "$HOME/notifications"; then exit 1; fi
python3 - <<'PY'
import dbus
import dbusmock

mock = dbus.Interface(dbus.SystemBus().get_object(
    "org.freedesktop.NetworkManager", "/org/freedesktop"), dbusmock.MOCK_IFACE)
dev = mock.AddWiFiDevice("wifi1", "wlan1", 30)
mock.AddAccessPoint(dev, "dup", "Pixel 9", "02:00:00:01:00:00", 2, 2412, 54000, 50, 0)
PY
sleep 2
test "$(grep -c 'Notify ' "$HOME/notifications")" = 1
kill -0 "$pid"
# The desktop action must reach the running watcher without opening GTK.
alt-phone-link --tether 02:00:00:00:01:99
sleep 1
grep 'Notify .*Ошибка подключения' "$HOME/notifications"
TEST
