// Run with node tests/check-shell.cjs <staging-root>. Plain objects model private Shell menu APIs.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = process.argv[2] + '/usr/share/gnome-shell/extensions/';
for (const version of [40, 43, 46, 48]) {
    const legacy = version < 45;
    const dir = path + (legacy ? 'phone-link-legacy' : 'phone-link') + '@altlinux.ru/';
    const read = name => fs.readFileSync(dir + name, 'utf8');
    assert(JSON.parse(read('metadata.json'))['shell-version'].includes(String(version)));
    class Menu {
        constructor() {this.items = [];}
        connect(signal, fn) { this.open = fn; return 1; }
        disconnect() {}
        addMenuItem(item) { this.items.push(item); }
        removeAll() { this.items = []; }
        add_child(item) {this.items.push(item);}
        destroy() {}
    }
    const menu = new Menu(), wifi = new Menu();
    const row = {_signalIcon: {icon_name:'wifi'}, _sync(){this._signalIcon.icon_name = 'wifi';}};
    const network = {ssidText:'Pixel', name:'Pixel', connections:[], item:row, icon_name:'wifi'};
    const device = {item:{menu:wifi}, _dialog:{_networks:[network]}, _networkItems:new Map([[network,row]])};
    const panel = {menu, _network: version < 43 ? {_devices:{wireless:{devices:[device]}}}
        : {_wirelessToggle:{menu:wifi, _items:new Map([[1, device]])}}};
    const Main = {panel:{statusArea:{[version < 43 ? 'aggregateMenu':'quickSettings']:panel}}};
    const PopupMenu = {PopupMenuSection:Menu, PopupBaseMenuItem:Menu, PopupSeparatorMenuItem:Menu};
    const calls = [];
    const Gio = {SubprocessFlags:{}, Subprocess:{new(args){
        calls.push(args);
        return {communicate_utf8_async(a,b,done){done(this);}, get_successful(){return true;},
            communicate_utf8_finish(){return [true, JSON.stringify([{address:'test',label:'Pixel',details:'82%'}])];}};
    }}};
    const St = {BoxLayout:Menu, Icon:class {constructor(o){Object.assign(this,o);}}, Label:Menu};
    const Clutter = {ActorAlign:{}, Orientation:{}};
    const GLib = {timeout_add(){return 1;}, Source:{remove(){}}};
    const context = {Map, imports:{gi:{St,Gio,GLib,Clutter}, ui:{main:Main,popupMenu:PopupMenu}}};
    if (!legacy) Object.assign(context,{St,Gio,GLib,Clutter,Main,PopupMenu,Extension:class {}});
    const body = legacy ? read('extension.js') + '\ninit()' :
        read('phones.mjs').replace('export ', '') + read('extension.js').replace(/^import .*$/gm, '')
            .replace('export default ', '') + '\nnew PhoneLink()';
    const link = vm.runInNewContext(body,context);
    link.enable();
    menu.open(null,true);
    wifi.open(null,true);
    assert.equal(row._signalIcon.icon_name,'phone-hotspot-symbolic');
    const phone = wifi.items[0].items[0];
    assert.equal(phone.items[0].icon_name,'phone-hotspot-symbolic');
    assert.equal(phone.accessible_name,'Pixel, 82%');
    phone.open();
    assert.equal(calls.at(-1).join(' '),'/usr/bin/alt-phone-link --tether test');
    link.disable();
    assert.equal(row._signalIcon.icon_name,'wifi');
    console.log('Shell '+version+' menu model OK');
}
