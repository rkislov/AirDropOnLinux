import QtQuick
import QtQuick.Controls as Controls
import "phones.mjs" as Phones
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import ru.altlinux.phonelink 1.0

PlasmoidItem {
    id: root
    Plasmoid.status: PlasmaCore.Types.HiddenStatus

    NetworkRows { id: networks }
    Component {
        id: phoneHeader
        Column {
            width: ListView.view ? ListView.view.width : 0
            Repeater {
                model: networks.phones
                delegate: Controls.ItemDelegate {
                    required property var modelData
                    width: parent.width
                    padding: 8
                    icon.width: 22
                    icon.height: 22
                    background: Rectangle {
                        color: parent.down ? parent.palette.highlight :
                            parent.hovered ? Qt.alpha(parent.palette.highlight, 0.2) : "transparent"
                        radius: 4
                    }
                    icon.source: Qt.resolvedUrl("rings.svg")
                    text: modelData.label
                    onClicked: networks.connectPhone(modelData.address)
                }
            }
            Component.onCompleted: Qt.callLater(() => {
                if (ListView.view)
                    ListView.view.positionViewAtBeginning()
            })
        }
    }
    Binding {
        target: networks.networkList
        property: "header"
        value: phoneHeader
        when: !!networks.networkList && networks.phones.length > 0
        restoreMode: Binding.RestoreBindingOrValue
    }
    property var overrides: []
    Component {
        id: overrideIcon
        Binding {
            property: "icon"
            value: Qt.resolvedUrl("rings.svg")
            when: !!target && !!target.model && (target.model.Uuid
                ? networks.marked.includes(target.model.Uuid)
                : Phones.phonePattern.test(target.model.Ssid || ""))
            restoreMode: Binding.RestoreBindingOrValue
        }
    }
    Timer {
        interval: 400
        running: true
        repeat: true
        onTriggered: {
            const rows = networks.visibleRows()
            const active = []
            for (const binding of root.overrides) {
                if (binding.target && rows.includes(binding.target))
                    active.push(binding)
                else
                    binding.destroy()
            }
            for (const row of rows) {
                if (!active.some(b => b.target === row))
                    active.push(overrideIcon.createObject(root, {target: row}))
            }
            root.overrides = active
        }
    }
}
