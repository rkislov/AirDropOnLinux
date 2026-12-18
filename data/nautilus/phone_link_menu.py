"""Nautilus 4 menu provider. Keep GTK 3 out of the Nautilus process."""
import gi

gi.require_version("Nautilus", "4.0")
from gi.repository import Gio, GObject, Nautilus


class PhoneLinkMenu(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        paths = []
        for item in files:
            path = item.get_location().get_path()
            if not path or item.get_file_type() != Gio.FileType.REGULAR:
                return []
            paths.append(path)
        if not paths:
            return []
        menu = Nautilus.MenuItem(name="PhoneLink::send", label="Отправить на телефон…",
                                 tip="AirDrop или Quick Share", icon="phone")
        menu.connect("activate", self.send, paths)
        return [menu]

    @staticmethod
    def send(_, paths):
        Gio.Subprocess.new(["/usr/bin/alt-phone-link", "--", *paths], Gio.SubprocessFlags.NONE)
