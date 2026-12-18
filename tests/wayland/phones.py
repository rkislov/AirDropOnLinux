"""Populate the disposable BlueZ bus with two phones and a stranger."""
import dbus
import tether
from network import wifi_profiles

mock = dbus.Interface(dbus.SystemBus().get_object("org.bluez", "/"), "org.bluez.Mock")
mock.AddAdapter("hci0", "ALT")
for i, alias in enumerate(("iPhone", "Pixel 9", "Unpaired")):
    address = f"02:00:00:00:01:{i:02x}"
    mock.AddDevice("hci0", address, alias)
    if i != 2:
        mock.PairDevice("hci0", address)
    if i == 0:
        tether.save(address, next(p.uuid for p in wifi_profiles() if p.name == alias))
phones = tether.phones()
assert sorted(p["name"] for p in phones) == ["Pixel 9", "iPhone"], phones
