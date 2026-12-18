"""Ephemeral NetworkManager TUN owned by the desktop user."""
import contextlib
import fcntl
import os
import pwd
import shutil
import socket
import struct
import subprocess
import threading
import time

from gi.repository import Gio, GLib

NM = 'org.freedesktop.NetworkManager'
ROOT = '/org/freedesktop/NetworkManager'
IFACE = 'plandroid0'
v = GLib.Variant


def profile(ipv6):
    def manual(address, prefix, gateway):
        return {'method': v('s', 'manual'), 'route-metric': v('x', 5),
                'address-data': v('aa{sv}', [{'address': v('s', address), 'prefix': v('u', prefix)}]),
                'gateway': v('s', gateway)}

    ipv4 = manual('198.18.42.2', 30, '198.18.42.1')
    ipv4.update({'dns': v('au', [struct.unpack('=I', socket.inet_aton('198.18.42.1'))[0]]),
                 'dns-priority': v('i', -50), 'dns-search': v('as', ['~.'])})
    return {
        'connection': {'id': v('s', 'Phone Link Android'), 'type': v('s', 'tun'),
                       'permissions': v('as', ['user:' + pwd.getpwuid(os.getuid()).pw_name + ':']),
                       'interface-name': v('s', IFACE), 'autoconnect': v('b', False)},
        'tun': {'mode': v('u', 1), 'owner': v('s', str(os.getuid())), 'pi': v('b', False)},
        'ipv4': ipv4,
        'ipv6': manual('fd42:504c:616e::2', 64, 'fd42:504c:616e::1') if ipv6
                else {'method': v('s', 'disabled')}}


class Route:
    def __init__(self):
        self.bus = None
        self.process = None
        self.dead = threading.Event()

    def call(self, path, interface, method, args):
        activate = method == 'AddAndActivateConnection2'
        flags = Gio.DBusCallFlags.ALLOW_INTERACTIVE_AUTHORIZATION if activate else Gio.DBusCallFlags.NONE
        return self.bus.call_sync(NM, path, interface, method, args, None,
                                  flags, 60000 if activate else 4000, None).unpack()

    def state(self):
        return self.call(self.active, 'org.freedesktop.DBus.Properties', 'Get',
                         v('(ss)', (NM + '.Connection.Active', 'State')))[0]

    def start(self, port, ipv6):
        exe = shutil.which('tun2socks') or '/usr/sbin/tun2socks'
        if not os.access(exe, os.X_OK):
            raise RuntimeError('Для системного режима установите tun2socks из p11.')
        if os.path.exists('/sys/class/net/' + IFACE):
            raise RuntimeError('Интерфейс Phone Link уже занят.')
        # A separate D-Bus client ties the connection lifetime to this session,
        # including process crashes. Never disconnect another NetworkManager profile.
        flags = Gio.DBusConnectionFlags
        self.bus = Gio.DBusConnection.new_for_address_sync(
            Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None),
            flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None)
        opts = {'persist': v('s', 'volatile'), 'bind-activation': v('s', 'dbus-client')}
        try:
            _, self.active, _ = self.call(ROOT, NM, 'AddAndActivateConnection2',
                v('(a{sa{sv}}ooa{sv})', (profile(ipv6), '/', '/', opts)))
            for _ in range(120):
                if os.path.exists('/sys/class/net/' + IFACE):
                    break
                time.sleep(.05)
            else:
                raise RuntimeError('NetworkManager не создал TUN.')
            with open('/dev/net/tun', 'r+b', buffering=0) as tun:
                # TUNSETIFF, IFF_TUN | IFF_NO_PI. No privileged helper.
                fcntl.ioctl(tun, 0x400454ca, struct.pack('16sH22x', IFACE.encode(), 0x1001))
                fd = tun.fileno()
                self.process = subprocess.Popen(
                    [exe, '-device', f'fd://{fd}', '-mtu', '1500', '-loglevel', 'error',
                     '-proxy', f'socks5://127.0.0.1:{port}'], pass_fds=(fd,))
            for _ in range(100):
                time.sleep(.1)
                state = self.state()
                if self.process.poll() is not None or state > 2:
                    break
                if state == 2:
                    return
            raise RuntimeError('Не удалось активировать маршруты Phone Link.')
        except Exception:
            self.stop()
            raise

    def watch(self, stop):
        try:
            while not self.dead.wait(1):
                if self.process.poll() is not None or self.state() != 2:
                    break
        except GLib.Error:
            pass
        if not self.dead.is_set():
            stop()

    def stop(self):
        if self.dead.is_set():
            return
        self.dead.set()
        if self.bus:
            with contextlib.suppress(GLib.Error):
                self.bus.close_sync(None)
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
