import {phonePattern} from './phones.mjs';
import St from 'gi://St';
import Clutter from 'gi://Clutter';
import Gio from 'gi://Gio';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import GLib from 'gi://GLib';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';

const rings = 'phone-hotspot-symbolic';

export default class PhoneLink extends Extension {
    enable() {
        this._panel = Main.panel.statusArea.quickSettings;
        this._menu = this._panel.menu;
        this._signal = this._menu.connect('open-state-changed', (_, open) => {
            this._stop();
            if (open) {
                this._attach();
                this._refresh();
                this._timer = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 400, () => {
                    this._refresh();
                    return GLib.SOURCE_CONTINUE;
                });
            }
        });
    }

    _attach() {
        if (this._wifi)
            return;
        this._wifi = this._panel._network?._wirelessToggle?.menu;
        if (this._wifi) {
            this._phones = new PopupMenu.PopupMenuSection();
            this._wifi.addMenuItem(this._phones, 0);
            this._wifiSignal = this._wifi.connect('open-state-changed', (_, open) => {
                this._stopStatus();
                this._generation = {};
                this._last = null;
                this._phones.removeAll();
                if (open)
                    this._load(this._generation, '--phones');
            });
        }
    }

    _load(generation, option) {
        const process = Gio.Subprocess.new(['/usr/bin/alt-phone-link', option],
            Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
        process.communicate_utf8_async(null, null, (proc, result) => {
            const [, output] = proc.communicate_utf8_finish(result);
            if (generation !== this._generation || !proc.get_successful())
                return;
            const phones = JSON.parse(output);
            if (this._last !== output) {
                this._last = output;
                this._phones.removeAll();
                for (const phone of phones) {
                    const item = new PopupMenu.PopupBaseMenuItem();
                    item.add_child(new St.Icon({icon_name: rings, style_class: 'popup-menu-icon',
                        y_align: Clutter.ActorAlign.CENTER}));
                    const lines = new St.BoxLayout({orientation: Clutter.Orientation.VERTICAL,
                        x_expand: true});
                    lines.add_child(new St.Label({text: phone.label}));
                    if (phone.details)
                        lines.add_child(new St.Label({text: phone.details, style_class: 'caption'}));
                    item.add_child(lines);
                    item.accessible_name = [phone.label, phone.details].filter(Boolean).join(', ');
                    item.connect('activate', () => Gio.Subprocess.new(
                        ['/usr/bin/alt-phone-link', '--tether', phone.address], Gio.SubprocessFlags.NONE));
                    this._phones.addMenuItem(item);
                }
                if (phones.length)
                    this._phones.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
            }
            if (phones.length && option === '--phones')
                this._load(generation, '--scan');
            else if (phones.some(p => p.state || p.profile === 'internet' || p.profile === 'system-internet'))
                this._statusTimer = GLib.timeout_add_seconds(GLib.PRIORITY_DEFAULT, 10, () => {
                    this._statusTimer = 0;
                    if (generation === this._generation)
                        this._load(generation, '--refresh');
                    return GLib.SOURCE_REMOVE;
                });
        });
    }

    _refresh(reset = false) {
        const devices = this._panel._network?._wirelessToggle?._items;
        if (!(devices instanceof Map))
            return;
        for (const device of devices.values()) {
            if (!(device._networkItems instanceof Map))
                continue;
            const profiles = device._device?.get_available_connections() ?? [];
            for (const [network, row] of device._networkItems) {
                const icon = row._signalIcon;
                if (!icon)
                    continue;
                const choices = profiles.filter(profile =>
                    [...(network._accessPoints ?? [])].some(ap => ap.connection_valid(profile)))
                    .map(p => p.get_setting_by_name('user')?.get_data('org.altlinux.phone-link.hotspot'));
                const marked = !reset && (choices.includes('yes') ||
                    (!choices.includes('no') && phonePattern.test(network.name ?? '')));
                if (marked && icon.icon_name !== rings)
                    icon.icon_name = rings;
                else if (!marked && icon.icon_name === rings)
                    icon.icon_name = network.icon_name;
            }
        }
    }

    _stopStatus() {
        if (this._statusTimer)
            GLib.Source.remove(this._statusTimer);
        this._statusTimer = 0;
        this._generation = null;
    }

    _stop() {
        this._stopStatus();
        if (this._timer)
            GLib.Source.remove(this._timer);
        this._timer = 0;
    }

    disable() {
        this._stop();
        this._last = null;
        this._generation = null;
        if (this._wifi) {
            this._wifi.disconnect(this._wifiSignal);
            this._phones.destroy();
            this._phones = this._wifi = null;
        }
        this._menu.disconnect(this._signal);
        this._refresh(true);
        this._menu = this._panel = null;
    }
}
