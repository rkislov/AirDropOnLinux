#!/bin/bash
# Isolated rendering fixtures. No Bluetooth query or change to the user's network.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
base=/usr/share/plasma/plasmoids/ru.altlinux.phonelink/contents/ui
cp "$base"/{rings.svg,phones.mjs} "$tmp/"
{
    sed '/^import org.kde/d; s/^PlasmoidItem {/Window { visible: true; width: 340; height: 160/; /Plasmoid.status/d; s/model: networks.phones/model: [{label:"Pixel · Wi-Fi",details:"Заряд 73%   Сигнал 3\/4"}]/; $d' "$base/main.qml"
    cat <<'QML'
    ListView {
        id: fixture
        anchors.fill: parent
        header: phoneHeader
    }
    Timer {
        interval: 600
        running: true
        onTriggered: {
            const row = fixture.headerItem.children[0]
            const labels = row.contentItem.children[1].children
            if (labels[0].text !== "Pixel · Wi-Fi" ||
                labels[1].text !== "Заряд 73%   Сигнал 3/4" ||
                !labels[1].visible || labels[1].truncated || row.height < 30) {
                console.error("Incorrect phone details")
                Qt.exit(1)
            } else {
                console.log("KDE phone menu details OK")
                Qt.exit(0)
            }
        }
    }
}
QML
} >"$tmp/status.qml"
QT_QPA_PLATFORM=offscreen timeout 10 qml-qt6 "$tmp/status.qml"
{
    sed '/^import /d; s/export default class/class/' /usr/share/gnome-shell/extensions/phone-link@altlinux.ru/extension.js
    cat <<'JS'
let items = [];
class Widget {
    constructor(props) { Object.assign(this,props); this.children=[]; }
    add_child(child) { this.children.push(child); }
    connect() {}
}
const St = {Label: Widget, Icon: Widget, BoxLayout: Widget};
const Clutter = {Orientation:{VERTICAL:1}, ActorAlign:{CENTER:1}};
const PopupMenu = {PopupBaseMenuItem: Widget, PopupSeparatorMenuItem: Widget};
const GLib = {timeout_add_seconds: () => 1};
const Gio = {SubprocessFlags:{},Subprocess:{new: () => ({
    communicate_utf8_async: (a,b,done) => done({
        communicate_utf8_finish: () => [true, JSON.stringify([{label:'Pixel · Wi-Fi',
            details:'Заряд 73%   Сигнал 3/4', state:'wifi'}])], get_successful: () => true
    })
})}};
const link = new PhoneLink();
link._phones = {removeAll: () => {}, addMenuItem: item => items.push(item)};
link._load(link._generation, '--refresh');
if (items[0].children[1].children[1].text !== 'Заряд 73%   Сигнал 3/4' ||
    items[0].children[0].icon_name !== 'phone-hotspot-symbolic') throw Error('missing details');
print('GNOME phone menu details OK');
JS
} | sed '1i const Extension = class {};' >"$tmp/status.js"
gjs "$tmp/status.js"
