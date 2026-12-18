"""Install Shell 40–48 and Plasma 5.27 adapters in a staged package tree."""
import json
from pathlib import Path
import shutil
import sys

share = Path(sys.argv[1]) / 'usr/share'
shell = share / 'gnome-shell/extensions'
modern = shell / 'phone-link@altlinux.ru'
legacy = shell / 'phone-link-legacy@altlinux.ru'
legacy.mkdir(parents=True)
shutil.copytree('data/gnome', modern)
pattern = f"const phonePattern = /{Path('src/phone.pattern').read_text().strip()}/i;\n"
(modern / 'phones.mjs').write_text('export ' + pattern)
meta = json.loads((modern / 'metadata.json').read_text())
meta.update(uuid=legacy.name, name='Phone Link (GNOME 40–44)')
meta['shell-version'] = ['40', '41', '42', '43', '44']
(legacy / 'metadata.json').write_text(json.dumps(meta, indent=2))
source = (modern / 'extension.js').read_text()
body = source[source.index('const rings ='):].replace('export default class PhoneLink extends Extension', 'class PhoneLink')
(legacy / 'extension.js').write_text("""const {St, Clutter, Gio, GLib} = imports.gi;
const {main: Main, popupMenu: PopupMenu} = imports.ui;
function init() { return new PhoneLink(); }
""" + pattern + body)

plasma = share / 'plasma/plasmoids/ru.altlinux.phonelink'
ui = plasma / 'contents/ui'
ui.mkdir(parents=True)
shutil.copyfile('data/icons/phone-hotspot-symbolic.svg', ui / 'rings.svg')
shutil.copyfile(modern / 'phones.mjs', ui / 'phones.mjs')
meta = json.loads(Path('data/plasma/metadata.json').read_text())
del meta['X-Plasma-API-Minimum-Version']
meta.update({'X-Plasma-NotificationArea': 'true', 'X-Plasma-API': 'declarativeappletscript', 'X-Plasma-MainScript': 'ui/main.qml',
             'KPlugin': dict(meta['KPlugin'], ServiceTypes=['Plasma/Applet'])})
(plasma / 'metadata.json').write_text(json.dumps(meta, indent=2, ensure_ascii=False))
source = Path('data/plasma/contents/ui/main.qml').read_text()
body = source[source.index('    id: root'):].replace('!!target && !!target.model', '!!entry').replace('target.model.', 'entry.')
body = body.replace('property: "icon"', '''property: "icon"
            property var entry''')
body = body.replace('{target: row}', '{target: row, entry: networks.rowModel(row)}')
body = body.replace('Qt.alpha(parent.palette.highlight, 0.2)', 'parent.palette.midlight')
(ui / 'main.qml').write_text("""import QtQuick 2.15
import QtQml 2.15
import QtQuick.Controls 2.15 as Controls
import QtQuick.Layouts 1.15
import "phones.mjs" as Phones
import org.kde.plasma.core 2.0 as PlasmaCore
import org.kde.plasma.plasmoid 2.0
import ru.altlinux.phonelink 1.0

Item {
""" + body)
