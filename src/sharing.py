from pathlib import Path
import os

from gi.repository import Gio, GLib

PACKET_ID = "io.github.nozwock.Packet"


def local_files(files):
    paths = []
    for item in files:
        path = item.get_path()
        if not path or not Path(path).is_file() or not os.access(path, os.R_OK):
            raise ValueError("Выберите доступные для чтения локальные файлы без папок.")
        paths.append(path)
    if not paths:
        raise ValueError("Не выбраны файлы.")
    return paths


def send_to_packet(paths):
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    bus.call_sync(
        PACKET_ID, "/io/github/nozwock/Packet/Share", "org.gtk.Actions", "Activate",
        GLib.Variant("(sava{sv})", ("send-files", [GLib.Variant("as", paths)], {})),
        None, Gio.DBusCallFlags.NONE, 15000, None,
    )
