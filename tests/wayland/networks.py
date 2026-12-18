"""Populate a private python-dbusmock NetworkManager with three access points."""
import sys

import dbus
import dbusmock

bus = dbus.SystemBus()
name = "org.freedesktop.NetworkManager"
mock = dbus.Interface(bus.get_object(name, "/org/freedesktop"), dbusmock.MOCK_IFACE)
if sys.argv[1:] == ["--unmark-pixel"]:
    # dbusmock implements Update, but not libnm's Update2.
    mock.GetCalls()
    obj = bus.get_object(name, "/org/freedesktop/NetworkManager/Settings/C1")
    pixel = dbus.Interface(obj, name + ".Settings.Connection")
    settings = pixel.GetSettings()
    assert settings["connection"]["id"] == "Pixel 9"
    settings["user"]["data"] = dbus.Dictionary({}, signature="ss", variant_level=1)
    pixel.Update(settings)
    sys.exit(0)

device = mock.AddWiFiDevice("wifi0", "wlan0", 30)

for index, ssid in enumerate(["iPhone", "Pixel 9", "Home Wi-Fi"]):
    mock.AddAccessPoint(device, f"AP{index}", ssid, f"02:00:00:00:00:{index:02x}",
                        2, 2412, 54000, 95 - index * 15, 0)
    if index == 2:
        continue
    path = mock.AddWiFiConnection(device, f"C{index}", ssid, "")
    connection = dbus.Interface(bus.get_object(name, path), name + ".Settings.Connection")
    profile = connection.GetSettings()
    profile["802-11-wireless"].pop("mac-address", None)
    profile["user"] = {"data": dbus.Dictionary(
        {"org.altlinux.phone-link.hotspot": "yes"}, signature="ss", variant_level=1)}
    connection.Update(profile)
