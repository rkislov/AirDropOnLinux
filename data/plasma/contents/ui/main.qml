import QtQuick
import "phones.mjs" as Phones
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import ru.altlinux.phonelink 1.0

PlasmoidItem {
    id: root
    Plasmoid.status: PlasmaCore.Types.HiddenStatus

    NetworkRows { id: networks }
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
