"""Run on ALT p11. Exercise the NetworkManager profile without touching the host network."""
from unittest.mock import Mock, patch
from gi.repository import Gio
import network
import relay

nm = Mock()
wifi = Mock()
nm.get_devices.return_value = [wifi]
wifi.get_device_type.return_value = network.NM.DeviceType.WIFI
wifi.get_path.return_value = '/org/freedesktop/NetworkManager/Devices/1'
wifi.get_iface.return_value = 'wlan0'
bus = Mock()
dead = Mock()
dead.is_set.return_value = dead.wait.return_value = False

with patch.object(network, 'network_manager', return_value=nm), patch.object(Gio, 'bus_get_sync', return_value=bus):
    wifi.get_state.return_value = network.NM.DeviceState.ACTIVATED
    assert relay.idle_wifi() is None
    wifi.get_state.return_value = network.NM.DeviceState.DISCONNECTED
    nm.wireless_get_enabled.return_value = False
    assert relay.idle_wifi() is None
    nm.wireless_get_enabled.return_value = True
    wifi.get_managed.return_value = False
    assert relay.idle_wifi() is None
    wifi.get_managed.return_value = True
    assert relay.idle_wifi() is wifi
    connection, state = Mock(), Mock()
    connection.unpack.return_value = ('/profile', '/active', {})
    state.unpack.return_value = (2,)
    bus.call_sync.side_effect = [connection, state, Mock()]
    try:
        with relay.local_wifi(b'PL-test', 'temp-pass', dead) as iface:
            assert iface == 'wlan0'
            add = bus.call_sync.call_args_list[0].args
            assert add[3] == 'AddAndActivateConnection2'
            profile, device, _, options = add[4].unpack()
            assert device == wifi.get_path()
            assert profile['ipv4']['never-default'] and profile['ipv4']['ignore-auto-dns']
            assert not profile['connection']['autoconnect']
            assert options == {'persist': 'volatile', 'bind-activation': 'dbus-client'}
            raise ConnectionResetError()
    except ConnectionResetError:
        pass
    end = bus.call_sync.call_args.args
    assert end[3] == 'DeactivateConnection' and end[4].unpack() == ('/active',)
print('NetworkManager file Wi-Fi policy and cleanup OK')
