"""ALT p11 libnm, synthetic driver capabilities and D-Bus transport."""
from unittest.mock import Mock, patch
from gi.repository import GLib
from network import NM
import time
import p2p

available = """valid interface combinations:
    * #{ managed } <= 1, #{ P2P-client, P2P-GO } <= 1,
      #{ P2P-device } <= 1, total <= 3, #channels <= 1
"""
assert p2p.concurrent(available)
assert not p2p.concurrent(available.replace('P2P-client', 'AP'))
assert not p2p.concurrent('valid interface combinations:\n * #{ managed, P2P-client } <= 1, total <= 2')
assert not p2p.concurrent('valid interface combinations:\n * #{ managed } <= 1, total <= 2\n * #{ P2P-client } <= 1, total <= 2')
devices = """phy#0
    Unnamed/non-netdev interface
        wdev 0x2
        addr 02:12:34:56:78:90
        type P2P-device
    Interface wlan0
        addr 00:11:22:33:44:55
        type managed
"""
with patch.object(p2p, 'iw', return_value=available):
    assert p2p.identity(devices, 'wlan0', '') == '02:12:34:56:78:90'
    assert not p2p.identity(devices, 'wlan1', '')

mac = '02:12:34:56:78:91'
settings = p2p.profile(GLib.Variant, mac)
settings['connection']['uuid'] = GLib.Variant('s', 'd62f725c-31a5-43ce-b7ce-be479c1b27b2')
connection = NM.SimpleConnection.new_from_dbus(GLib.Variant('a{sa{sv}}', settings))
connection.normalize()
assert connection.verify()
assert connection.get_setting_ip4_config().get_never_default()
assert connection.get_setting_ip4_config().get_ignore_auto_dns()

with patch('gi.repository.Gio.bus_get_sync'):
    s = p2p.Session()
s.device, s.parent = '/device', 'wlan0'
s.finding = True
s.call = Mock(return_value=('/profile', '/active', {}))
values = {'Peers': ['/one', '/two'], 'Name': 'Pixel', 'LastSeen': int(time.clock_gettime(time.CLOCK_BOOTTIME)),
          'HwAddress': mac, 'State': 2, 'IpInterface': 'p2p-wlan0-0'}
s.get = lambda path, interface, key: values[key]
assert not s.select('Pixel')
values['Peers'].pop()
assert s.select('Pixel')
assert s.activate() == 'p2p-wlan0-0'
profile, device, peer, options = s.call.call_args.args[3].unpack()
assert device == '/device' and peer == '/one'
assert options == {'persist': 'volatile', 'bind-activation': 'dbus-client'}
assert profile['wifi-p2p']['peer'] == mac and not profile['connection']['autoconnect']
s.close()
assert s.call.call_args.args[2] == 'DeactivateConnection'
assert s.call.call_args.args[3].unpack() == ('/active',)
print('libnm P2P profile, hardware checks, peer selection and cleanup OK')
