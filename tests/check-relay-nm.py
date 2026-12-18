"""Run on p11 without touching real interfaces or system bus."""
from unittest.mock import Mock, patch
from threading import Event

from network import NM
from relay import local_wifi

dev = Mock()
dev.get_device_type.return_value = NM.DeviceType.WIFI
dev.get_state.return_value = NM.DeviceState.DISCONNECTED
dev.get_path.return_value = '/org/freedesktop/NetworkManager/Devices/3'
dev.get_iface.return_value = 'wlan0'
with patch('network.network_manager') as manager, patch('gi.repository.Gio.bus_get_sync') as bus:
    manager.return_value.get_devices.return_value = [dev]
    call = bus.return_value.call_sync
    call.side_effect = [Mock(unpack=lambda: ('/profile', '/active', {})),
                        Mock(unpack=lambda: (2,)), Mock(unpack=lambda: ())]
    with local_wifi(b'test', 'testpass', Event()) as iface:
        assert iface == 'wlan0'
    start, state, stop = call.call_args_list
    assert start.args[3] == 'AddAndActivateConnection2'
    profile, path, _, options = start.args[4].unpack()
    assert options == {'persist': 'volatile', 'bind-activation': 'dbus-client'}
    assert profile['ipv4']['never-default'] and profile['ipv4']['ignore-auto-dns']
    assert bytes(profile['802-11-wireless']['ssid']) == b'test'
    assert path == dev.get_path()
    assert stop.args[3] == 'DeactivateConnection'
    assert stop.args[4].unpack() == ('/active',)
    dev.get_state.return_value = NM.DeviceState.ACTIVATED
    try:
        with local_wifi(b'test', 'testpass', Event()):
            raise AssertionError('occupied device')
    except OSError:
        assert call.call_count == 3
print('NetworkManager volatile profile, cleanup, occupied adapter OK')
