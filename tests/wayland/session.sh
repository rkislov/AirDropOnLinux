#!/bin/bash
set -euo pipefail
test -n "${SCREEN_DIR:-}" && test -n "${DBUS_SYSTEM_BUS_ADDRESS:-}" || exit 2
export XDG_SESSION_TYPE=wayland
export PYTHONPATH=/usr/lib/alt-phone-link
python3 -m dbusmock -t networkmanager >"$HOME/mock.log" 2>&1 &
mock=$!
trap 'kill "$mock" ${shell_pid:-} ${compositor:-} 2>/dev/null || true' EXIT
timeout 10 gdbus wait --system org.freedesktop.NetworkManager
python3 networks.py
if [[ ${BLUETOOTH_TEST:-0} == 1 ]]; then
    python3 -m dbusmock -t bluez5 >"$HOME/bluez.log" 2>&1 &
    timeout 10 gdbus wait --system org.bluez
    python3 phones.py
    alt-phone-link --phones
    mkdir "$HOME/bin"
    cat > "$HOME/bin/nmcli" <<'STUB'
#!/bin/sh
echo "$@" >> "$SCREEN_DIR/commands"
STUB
    chmod +x "$HOME/bin/nmcli"
    export PATH="$HOME/bin:$PATH"
fi
if [[ $XDG_CURRENT_DESKTOP == GNOME ]]; then
    alt-phone-link --enable-icons
    gnome-shell --wayland --nested --wayland-display=wayland-test &
else
    # Nested KWin needs no real-time scheduling capability inside Docker.
    cp /usr/bin/kwin_wayland "$HOME/kwin_wayland"
    "$HOME/kwin_wayland" --x11-display "$DISPLAY" --width 1024 --height 768 --socket wayland-test &
fi
compositor=$!
export WAYLAND_DISPLAY=wayland-test
for i in {1..100}; do
    [[ -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" ]] && break
    kill -0 "$compositor"
    sleep .1
done
test -S "$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY"
export GDK_BACKEND=wayland QT_QPA_PLATFORM=wayland
dbus-update-activation-environment WAYLAND_DISPLAY XDG_SESSION_TYPE GDK_BACKEND QT_QPA_PLATFORM
if [[ $XDG_CURRENT_DESKTOP == GNOME ]]; then
    timeout 15 gdbus wait --session org.gnome.Shell
    sleep 2
    gnome-extensions info phone-link@altlinux.ru | grep ACTIVE
else
    plasmashell &
    shell_pid=$!
    timeout 15 gdbus wait --session org.kde.plasmashell
    sleep 4
    # Some nested displays have no active panel. Use a standard tray on the
    # disposable desktop so plasma-nm opens its normal network popup.
    qdbus-qt6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript \
        'desktops()[0].addWidget("org.kde.plasma.systemtray", 600, 650, 350, 60)'
    sleep 2
fi
python3 check-window.py

# Drive the nested compositor through the outer Xvfb display only.
open_networks() {
    if [[ $XDG_CURRENT_DESKTOP == GNOME ]]; then
        xdotool mousemove 749 16 click 1 sleep .6 mousemove 569 130 click 1
    else
        xdotool mousemove 715 688 sleep .3 click 1
    fi
    xdotool mousemove 205 539
    sleep 1.5
    GDK_BACKEND=x11 python3 capture.py "$SCREEN_DIR/$1.png"
}

xdotool key Escape sleep .6
open_networks marked
if [[ ${BLUETOOTH_TEST:-0} == 1 ]]; then
    sleep 4
    GDK_BACKEND=x11 python3 capture.py "$SCREEN_DIR/phones.png"
    test ! -f "$SCREEN_DIR/commands"
    if [[ $XDG_CURRENT_DESKTOP == GNOME ]]; then
        xdotool mousemove 515 289 sleep .3 click 1
    else
        xdotool mousemove 654 129 sleep .3 click 1
    fi
    sleep 2
    cat "$SCREEN_DIR/commands"
    grep -F 'bluetooth.bdaddr 02:00:00:00:01:01 bluetooth.type panu autoconnect no' "$SCREEN_DIR/commands"
    grep -F 'connection up uuid' "$SCREEN_DIR/commands"
    exit 0
fi
xdotool key Escape sleep .4 key Escape sleep .6
python3 networks.py --unmark-pixel
test "$(alt-phone-link --hotspots | wc -l)" = 1
open_networks unmarked
python3 check-menu.py
timeout 15 gdbus call --session -d io.github.nozwock.Packet \
    -o /io/github/nozwock/Packet/Share -m org.gtk.Actions.List | grep send-files
