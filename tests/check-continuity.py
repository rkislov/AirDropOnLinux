"""Integration with mock BlueZ, NetworkManager and a real GTK event loop."""
from unittest.mock import patch

import dbus
import dbusmock
import continuity as lab
from phone_link import GLib, PhoneLink

message = bytes([14, 6, 1, 0, 0, 60, 3, 4])
assert lab.source_presence(message)
assert lab.source_presence(b"\x10\x02\0\0" + message)
for invalid in (b"", b"\x0d\x04abcd", b"\x0e\x05abcde", message + b"\xff", message[:-1]):
    assert not lab.source_presence(invalid)
assert lab.observed_properties(lab.MANAGER, ["/a", {lab.DEVICE: {"x": 1}}]) == {"x": 1}

bus = dbus.SystemBus()
bluez = dbus.Interface(bus.get_object(lab.BLUEZ, "/"), "org.bluez.Mock")
try:
    lab.observe(.05)
except RuntimeError as error:
    assert "адаптера" in str(error)
else:
    raise AssertionError("Expected missing adapter")
adapter = bluez.AddAdapter("hci0", "ALT")
path = bluez.AddDevice("hci0", "02:00:00:00:00:11", "Test")
device = dbus.Interface(bus.get_object(lab.BLUEZ, path), dbusmock.MOCK_IFACE)
radio = dbus.Interface(bus.get_object(lab.BLUEZ, adapter), dbusmock.MOCK_IFACE)


def send(company):
    data = dbus.Dictionary({dbus.UInt16(company): dbus.ByteArray(message)}, signature="qv")
    device.EmitSignal(lab.PROPERTIES, "PropertiesChanged", "sa{sv}as",
                      [lab.DEVICE, dbus.Dictionary({"ManufacturerData": data}, signature="sv"),
                       dbus.Array([], signature="s")])
    return False


dbus.Interface(bus.get_object(lab.BLUEZ, path), lab.PROPERTIES).Set(lab.DEVICE, "ManufacturerData", dbus.Dictionary(
    {dbus.UInt16(lab.APPLE): dbus.ByteArray(message)}, signature="qv"))
assert not lab.observe(.1)[0], "cached advertisement"
GLib.timeout_add(60, send, 1)
assert not lab.observe(.2)[0], "wrong vendor"
GLib.timeout_add(60, send, lab.APPLE)
result = lab.observe(.25)
print(lab.describe(*result), flush=True)
seen, choices, new = result
assert seen and {p.name for p in choices} == {"Pixel 9", "iPhone"} and new == 0
assert len(radio.GetMethodCalls("StopDiscovery")) == 3
assert not device.GetMethodCalls("Connect")
with patch("continuity.nmcli") as cli:
    try:
        lab.join("stale")
    except RuntimeError:
        pass
    else:
        raise AssertionError("stale profile")
    cli.assert_not_called()
    assert lab.join(choices[0].uuid) == choices[0].name
    cli.assert_called_once_with("connection", "up", "uuid", choices[0].uuid)

def add_network():
    service = "org.freedesktop.NetworkManager"
    mock = dbus.Interface(bus.get_object(service, "/org/freedesktop"), dbusmock.MOCK_IFACE)
    wifi = mock.AddWiFiDevice("wifi1", "wlan1", 30)
    mock.AddAccessPoint(wifi, "AP3", "iPhone 14", "02:00:00:00:02:01", 2, 2412, 54000, 80, 0)
    mock.AddWiFiConnection(wifi, "C3", "iPhone 14", "")
    return False


GLib.timeout_add(60, add_network)
seen, profiles, new = lab.observe(.3)
assert not seen and new == 1 and len(profiles) == 3, (seen, profiles, new)

app = PhoneLink()
passed = False


def start():
    app.tabs.set_current_page(4)
    app.probe_button.clicked()
    GLib.timeout_add(300, send, lab.APPLE)
    return False


def check():
    global passed
    if not app.probe_button.get_sensitive():
        return True
    assert "Получен сигнал" in app.probe_report.get_text(), app.probe_report.get_text()
    assert not app.join_button.get_sensitive()
    app.probe_wifi.set_active(0)
    assert app.join_button.get_sensitive()
    passed = True
    app.quit()
    return False


observe = lab.observe
with patch("continuity.observe", side_effect=lambda: observe(1)), patch("continuity.nmcli") as cli:
    GLib.timeout_add(200, start)
    GLib.timeout_add(600, check)
    GLib.timeout_add_seconds(5, app.quit)
    app.run([])
    cli.assert_not_called()
assert passed
print("Continuity GTK OK")
