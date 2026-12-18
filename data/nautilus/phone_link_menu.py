"""Nautilus and Caja menu provider. Keep GTK out of the file manager extension."""
import importlib.util
import gi

gi.require_version("Nautilus", "4.0")
from gi.repository import Gio, GObject, Nautilus

spec = importlib.util.spec_from_file_location('phone_link_trust', '/usr/lib/alt-phone-link/trust.py')
trust = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trust)


class PhoneLinkMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, *args):
        files = args[-1]
        paths = []
        for item in files:
            path = item.get_location().get_path()
            if not path or item.get_file_type() not in (Gio.FileType.REGULAR, Gio.FileType.DIRECTORY):
                return []
            paths.append(path)
        if not paths:
            return []
        result = []
        for address, peer in trust.devices().items():
            menu = Nautilus.MenuItem(name='PhoneLink::' + address.replace(':', ''),
                                     label=f"Phone Link → {peer['name']} ({address[-5:]})",
                                     tip="Отправить сразу по Bluetooth или Wi-Fi", icon="phone")
            menu.connect("activate", self.send, ["--quick", address, "--", *paths])
            result.append(menu)
        menu = Nautilus.MenuItem(name="PhoneLink::send", label="Отправить на телефон…",
                                 tip="AirDrop или Android", icon="phone")
        menu.connect("activate", self.send, ["--", *paths])
        return result + [menu]

    @staticmethod
    def send(_, args):
        Gio.Subprocess.new(["/usr/bin/alt-phone-link", *args], Gio.SubprocessFlags.NONE)
