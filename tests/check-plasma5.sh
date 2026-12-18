#!/bin/bash
# Test the installed QML plugin offscreen with a Plasma NM 5.27-shaped delegate.
set -euo pipefail
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cd "$tmp"
ui=/usr/share/plasma/plasmoids/ru.altlinux.phonelink/contents/ui
cp "$ui"/{rings.svg,phones.mjs} .
sed -e '/org.kde.plasma/d' -e '/Plasmoid.status/d' -e 's/networks.phones/root.sample/g' -e '$d' "$ui/main.qml" > test.qml
cat >> test.qml <<'QML'
    width: 320
    height: 480
    property var sample: [{label:"Pixel",details:"82%",address:"00:11:22:33:44:55"}]
    ListView {
        id: list
        anchors.fill: parent
        property int currentVisibleButtonIndex: -1
        model: ListModel { ListElement { ssid: "Pixel" } }
        delegate: Item {
            property bool predictableWirelessPassword: false
            property string icon: "wifi"
            height: 44
            width: list.width
        }
    }
    Timer {
        interval: 1300
        running: true
        onTriggered: {
            if (list.headerItem && list.headerItem.height > 0 && list.currentItem.icon.indexOf("rings.svg") >= 0)
                console.log("phone header and rings OK")
            root.sample = []
            list.visible = false
            finish.start()
        }
    }
    Timer {
        id: finish
        interval: 800
        onTriggered: {
            if (!list.headerItem && list.currentItem.icon === "wifi")
                console.log("restore OK")
            Qt.quit()
        }
    }
}
QML
# ListModel requires lower-case role names. Plasma NM uses Ssid.
sed -i 's/entry.Ssid/entry.ssid/g' test.qml
export QT_SELECT=qt5 QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
timeout 10 qmlscene test.qml 2>&1 | tee result
grep -q 'phone header and rings OK' result
grep -q 'restore OK' result
