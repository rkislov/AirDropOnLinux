from pathlib import Path
import os

from gi.repository import Gio, GLib

import socket
import sys
import direct
import tether


def local_files(files):
    paths = []
    for item in files:
        path = item.get_path()
        if not path or Path(path).is_symlink() or not (Path(path).is_file() or Path(path).is_dir()) or not os.access(path, os.R_OK):
            raise ValueError("Выберите доступные для чтения локальные файлы и папки.")
        paths.append(path)
    if not paths:
        raise ValueError("Не выбраны файлы.")
    return paths


class Inbox:
    """BlueZ owns the listening socket and passes each authenticated FD over D-Bus."""
    PATH = '/ru/altlinux/PhoneLink/Files'
    INFO = Gio.DBusNodeInfo.new_for_xml('''<node><interface name="org.bluez.Profile1">
        <method name="Release"/>
        <method name="RequestDisconnection"><arg type="o" direction="in"/></method>
        <method name="NewConnection"><arg type="o" direction="in"/>
          <arg type="h" direction="in"/><arg type="a{sv}" direction="in"/></method>
        </interface></node>''')

    def __init__(self, bus, incoming):
        self.bus = bus
        self.incoming = incoming
        self.owner = self.active = None
        self.status = 'Ожидание BlueZ'
        self.registration = bus.register_object(self.PATH, self.INFO.interfaces[0], self.handle)
        self.watch = Gio.bus_watch_name_on_connection(bus, tether.BLUEZ, Gio.BusNameWatcherFlags.NONE,
                                                      self.register, self.lost)

    def register(self, bus, name, owner):
        self.owner = owner
        options = {'Role': GLib.Variant('s', 'server'), 'Name': GLib.Variant('s', 'Phone Link Files'),
                   'Channel': GLib.Variant('q', 0), 'RequireAuthentication': GLib.Variant('b', True),
                   'RequireAuthorization': GLib.Variant('b', False)}
        def ready(bus, result):
            try:
                bus.call_finish(result)
                if self.owner == owner:
                    self.status = 'Приём Android зарегистрирован в BlueZ'
            except GLib.Error as error:
                self.status = f'Приём Android недоступен · {error.message}'
                print(self.status, file=sys.stderr)
        bus.call(owner, '/org/bluez', 'org.bluez.ProfileManager1', 'RegisterProfile',
                 GLib.Variant('(osa{sv})', (self.PATH, direct.DESKTOP, options)), None,
                 Gio.DBusCallFlags.NONE, 10000, None, ready)

    def lost(self, *_):
        self.owner = None
        self.status = 'Приём Android недоступен · нет BlueZ'
        self.disconnect()

    def disconnect(self):
        if self.active:
            try:
                self.active[1].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def handle(self, bus, sender, path, interface, method, params, invocation):
        if not self.owner or sender != self.owner:
            invocation.return_dbus_error('org.bluez.Error.Rejected', 'Only BlueZ may connect')
            return
        if method == 'Release':
            self.lost()
        elif method == 'RequestDisconnection':
            if self.active and self.active[0] == params.unpack()[0]:
                self.disconnect()
        elif method == 'NewConnection':
            if self.active:
                invocation.return_dbus_error('org.bluez.Error.Rejected', 'Busy')
                return
            device, index, _ = params.unpack()
            fds = invocation.get_message().get_unix_fd_list()
            if not fds or not 0 <= index < fds.get_length():
                invocation.return_dbus_error('org.bluez.Error.Rejected', 'Missing socket')
                return
            link = socket.socket(socket.AF_BLUETOOTH, socket.SOCK_STREAM, socket.BTPROTO_RFCOMM,
                                 fileno=fds.get(index))
            self.active = (device, link)
            self.incoming(self, device, link)
        invocation.return_value(None)

    def peer(self, device, link):
        info = tether.objects(self.bus).get(device, {}).get(tether.DEVICE, {})
        address = link.getpeername()[0].upper()
        if not info.get('Paired') or info.get('Blocked') or info.get('Address', '').upper() != address:
            raise RuntimeError('Неизвестный отправитель Bluetooth.')
        return address
