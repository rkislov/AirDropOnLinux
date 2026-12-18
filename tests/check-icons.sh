#!/bin/bash
# Run in a disposable ALT container with NetworkManager, gjs and Qt 6.
set -eu
uuid=$(cat /proc/sys/kernel/random/uuid)
nmcli con add type wifi con-name "Phone-$uuid" ssid "Phone-${uuid:0:8}" ifname '*' autoconnect no connection.uuid "$uuid"
temp=$(mktemp -d)
trap 'nmcli con delete uuid "$uuid"; rm -rf "$temp"' EXIT
export PYTHONPATH=/usr/lib/alt-phone-link
python3 -c "from network import tag_hotspot; tag_hotspot('$uuid', True)"
alt-phone-link --hotspots | grep -Fx "$uuid"
{
    sed 's/^export //' /usr/share/gnome-shell/extensions/phone-link@altlinux.ru/phones.mjs
    echo 'const Extension = class {};'
    sed '/^import /d; s/export default class/class/' data/gnome/extension.js
    cat <<JS
const client = imports.gi.NM.Client.new(null);
const profile = client.get_connection_by_uuid('$uuid');
const network = {icon_name:'wifi', _accessPoints: new Set([{connection_valid: c => c === profile}])};
const row = {_signalIcon: {icon_name: 'wifi'}};
const device = {_device: {get_available_connections: () => [profile]}, _networkItems:new Map([[network,row]])};
const link = new PhoneLink();
link._panel = {_network:{_wirelessToggle:{_items:new Map([[1,device]])}}};
link._refresh();
if (row._signalIcon.icon_name !== rings) throw Error('missing rings');
link._refresh(true);
if (row._signalIcon.icon_name !== 'wifi') throw Error('missing wifi');
JS
} > "$temp/test.js"
gjs "$temp/test.js"
cp /usr/share/plasma/plasmoids/ru.altlinux.phonelink/contents/ui/phones.mjs "$temp/"
{
    sed '/^import org.kde/d; s/^PlasmoidItem {/Window { visible: true; width: 400; height: 300/; /Plasmoid.status/d; $d' data/plasma/contents/ui/main.qml
    cat <<QML
    Item {
        id: row
        property bool predictableWirelessPassword: false
        property var model: ({Uuid: "$uuid", ConnectionIcon: "wifi"})
        property string icon: model.ConnectionIcon
    }
    Timer {
        interval: 1800
        running: true
        onTriggered: {
            if (!row.icon.endsWith("/rings.svg")) {
                console.error("Expected rings, got", row.icon)
                Qt.exit(1)
                return
            }
            row.model = {Uuid: "", ConnectionIcon: "wifi-new"}
            Qt.callLater(() => Qt.exit(row.icon === "wifi-new" ? 0 : 1))
        }
    }
}
QML
} > "$temp/test.qml"
QT_QPA_PLATFORM=offscreen timeout 10 qml-qt6 "$temp/test.qml"
python3 -c "from network import tag_hotspot; tag_hotspot('$uuid', False)"
if alt-phone-link --hotspots | grep -Fx "$uuid"; then exit 1; fi
