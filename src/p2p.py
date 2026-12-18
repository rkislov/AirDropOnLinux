"""Nonpersistent Wi-Fi Direct client for an Android group owner."""
import contextlib
import ipaddress
import re
import subprocess
import time

NM = 'org.freedesktop.NetworkManager'
ROOT = '/org/freedesktop/NetworkManager'
DEVICE = NM + '.Device'
P2P = DEVICE + '.WifiP2P'
PEER = NM + '.WifiP2PPeer'
MAC = re.compile(r'(?:[\da-fA-F]{2}:){5}[\da-fA-F]{2}')


def valid_mac(address):
    return bool(address and MAC.fullmatch(address) and not int(address[:2], 16) & 1
                and address not in ('00:00:00:00:00:00', '02:00:00:00:00:00'))


def concurrent(info):
    """Both roles must fit in the same advertised interface combination."""
    section = info.partition('valid interface combinations:')[2]
    for combo in re.split(r'\n\s*\*\s+', section):
        total = re.search(r'total\s*<=\s*(\d+)', combo)
        if not total or int(total[1]) < 2:
            continue
        required = {'managed', 'P2P-client'}
        found = set()
        for names, n in re.findall(r'#\{([^}]+)\}\s*<=\s*(\d+)', combo):
            roles = required.intersection(x.strip() for x in names.split(','))
            if int(n) < len(roles):
                break
            found.update(roles)
        else:
            if found == required:
                return True
    return False


def iw(*args):
    return subprocess.run(['/usr/sbin/iw', *args], capture_output=True, check=True,
                          text=True, timeout=3, env={'LC_ALL': 'C'}).stdout


def identity(devices, iface, fallback):
    for radio in re.split(r'(?m)^phy#', devices)[1:]:
        if not re.search(r'(?m)^\s*Interface ' + re.escape(iface) + r'\s*$', radio):
            continue
        phy = 'phy' + str(int(radio.splitlines()[0]))
        if not concurrent(iw('phy', phy, 'info')):
            return None
        for part in re.split(r'(?m)^\s*(?:Interface |Unnamed/non-netdev interface)', radio):
            if re.search(r'\btype P2P-device\b', part):
                match = re.search(r'\baddr ([0-9a-fA-F:]+)', part)
                if match and valid_mac(match[1]):
                    return match[1]
        if valid_mac(fallback):
            return fallback
    return None


def profile(v, mac):
    return {
        'connection': {'id': v('s', 'Phone Link Wi-Fi Direct'), 'type': v('s', 'wifi-p2p'),
                       'autoconnect': v('b', False)},
        'wifi-p2p': {'peer': v('s', mac)},
        'ipv4': {'method': v('s', 'auto'), 'never-default': v('b', True),
                 'route-metric': v('x', 32000), 'ignore-auto-dns': v('b', True),
                 'ignore-auto-routes': v('b', True)},
        'ipv6': {'method': v('s', 'disabled')}}


class Session:
    def __init__(self):
        from gi.repository import Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
        self.v = GLib.Variant
        self.device = self.active = self.peer = None
        self.finding = False

    def call(self, path, interface, method, args=None):
        return self.bus.call_sync(NM, path, interface, method, args, None, 0, 5000, None).unpack()

    def get(self, path, interface, key):
        return self.call(path, 'org.freedesktop.DBus.Properties', 'Get',
                         self.v('(ss)', (interface, key)))[0]

    def start(self):
        from network import network_manager, NM as lib
        client = network_manager()
        if not client.wireless_get_enabled():
            return None
        devices = client.get_devices()
        for device in devices:
            if (device.get_device_type() != lib.DeviceType.WIFI_P2P or not device.get_managed()
                    or device.get_state() != lib.DeviceState.DISCONNECTED):
                continue
            parent = next((d for d in devices if d.get_device_type() == lib.DeviceType.WIFI
                           and device.get_iface() == 'p2p-dev-' + d.get_iface()), None)
            if not parent or parent.get_state() not in (lib.DeviceState.ACTIVATED, lib.DeviceState.DISCONNECTED):
                continue
            mac = identity(iw('dev'), parent.get_iface(), device.get_hw_address())
            if not mac:
                continue
            self.device = device.get_path()
            self.parent = parent.get_iface()
            self.call(self.device, P2P, 'StartFind', self.v('(a{sv})', ({'timeout': self.v('i', 25)},)))
            self.finding = True
            return mac
        return None

    def select(self, name):
        if not name.strip():
            return False
        deadline = time.monotonic() + 9
        while time.monotonic() < deadline:
            matches = []
            for path in self.get(self.device, P2P, 'Peers'):
                if self.get(path, PEER, 'Name') != name:
                    continue
                seen = self.get(path, PEER, 'LastSeen')
                mac = self.get(path, PEER, 'HwAddress')
                if valid_mac(mac) and 0 <= time.clock_gettime(time.CLOCK_BOOTTIME) - seen < 25:
                    matches.append((path, mac))
            if len(matches) > 1:
                return False
            if matches:
                self.peer, self.mac = matches[0]
                self.stop_find()
                return True
            time.sleep(.35)
        return False

    def stop_find(self):
        if self.finding:
            self.finding = False
            self.call(self.device, P2P, 'StopFind')

    def activate(self):
        v = self.v
        options = {'persist': v('s', 'volatile'), 'bind-activation': v('s', 'dbus-client')}
        args = v('(a{sa{sv}}ooa{sv})', (profile(v, self.mac), self.device, self.peer, options))
        _, self.active, _ = self.call(ROOT, NM, 'AddAndActivateConnection2', args)
        deadline = time.monotonic() + 43
        while time.monotonic() < deadline:
            state = self.get(self.active, NM + '.Connection.Active', 'State')
            if state == 2:
                iface = self.get(self.device, DEVICE, 'IpInterface')
                if not iface or iface == self.parent:
                    raise OSError('Wi-Fi Direct needs a separate virtual interface')
                return iface
            if state > 2:
                break
            time.sleep(.35)
        raise OSError('Wi-Fi Direct activation failed')

    def close(self):
        with contextlib.suppress(Exception):
            self.stop_find()
        if self.active:
            with contextlib.suppress(Exception):
                self.call(ROOT, NM, 'DeactivateConnection', self.v('(o)', (self.active,)))
            self.active = None


def endpoint(offer):
    if len(offer) != 38:
        raise ValueError()
    ip = ipaddress.IPv4Address(offer[:4])
    port = int.from_bytes(offer[4:6], 'big')
    if not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')) or port < 1024:
        raise ValueError()
    return str(ip), port, offer[6:]
