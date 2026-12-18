"""Run after check-continuity.py on its disposable BlueZ and NetworkManager buses."""
import json
from pathlib import Path
import subprocess
from unittest.mock import Mock, patch

import dbus

from network import wifi_profiles
from phone_link import GLib, PhoneLink
import tether

address = "02:00:00:00:01:02"
bluez = dbus.Interface(dbus.SystemBus().get_object("org.bluez", "/"), "org.bluez.Mock")
bluez.AddDevice("hci0", address, "Pixel 9")
bluez.PairDevice("hci0", address)
target = next(p.uuid for p in wifi_profiles() if p.name == "Pixel 9")
app = PhoneLink()
passed = False
reader = None


def check():
    global passed, reader
    if reader:
        if reader.poll() is None:
            return True
        assert reader.returncode == 0
        row = next(p for p in json.load(reader.stdout) if p["address"] == address)
        assert row["battery"] == 73 and row["signal"] == 2 and row["state"] == "wifi"
        assert "73%" in row["details"] and "2/4" in row["details"]
        app.internet = None
        passed = True
        app.quit()
        return False
    if app.tabs.get_current_page() != 3:
        app.tabs.set_current_page(3)
        return True
    if not app.phone.get_active_id():
        return True
    assert app.phone.set_active_id(address)
    assert app.target.get_active_id() == "pan"
    assert app.target.set_active_id(tether.SYSTEM)
    app.save_phone(None)
    assert tether.bindings()[address] == tether.SYSTEM
    assert "вся система" in next(p for p in tether.phones() if p["address"] == address)["label"]
    assert app.target.set_active_id(tether.RELAY)
    app.save_phone(None)
    assert tether.bindings()[address] == tether.RELAY
    assert "SOCKS5" in next(p for p in tether.phones() if p["address"] == address)["label"]
    assert app.target.set_active_id(tether.WAKE + target)
    app.save_phone(None)
    assert tether.bindings()[address] == tether.WAKE + target
    assert "Включить модем" in next(p for p in tether.phones() if p["address"] == address)["label"]
    assert app.target.set_active_id(tether.ANDROID + target)
    app.save_phone(None)
    assert tether.bindings()[address] == tether.ANDROID + target
    app.phone.set_active(-1)
    app.target.set_active_id("pan")
    app.phone.set_active_id(address)
    assert app.target.get_active_id() == tether.ANDROID + target
    app.internet = Mock()
    app.internet.snapshot.return_value = {"address": address, "state": "wifi", "sample": [73, 2]}
    reader = subprocess.Popen(["python3", str(Path(tether.__file__).with_name("phone_link.py")),
                               "--phones"], stdout=subprocess.PIPE)
    return True


GLib.timeout_add(200, check)
GLib.timeout_add_seconds(8, app.quit)
app.run([])
assert passed

phones = json.loads(subprocess.check_output(
    ["python3", str(Path(tether.__file__).with_name("phone_link.py")), "--phones"]))
phone = next(p for p in phones if p["address"] == address)
assert "Wi-Fi / Bluetooth" in phone["label"]
with patch("tether.nmcli") as cli:
    assert tether.connect(address) == "Pixel 9 · Wi-Fi"
    cli.assert_called_once_with("connection", "up", "uuid", target)

with patch("tether.available", return_value=False), patch("tether.nmcli") as cli:
    assert tether.connect(address) == "Pixel 9 · Bluetooth"
    create, start = [c.args for c in cli.call_args_list]
    assert create[create.index("bluetooth.bdaddr") + 1] == address
    assert create[create.index("bluetooth.type") + 1] == "panu"
    assert create[create.index("autoconnect") + 1] == "no"
    assert start == ("connection", "up", "uuid", create[create.index("connection.uuid") + 1])
    # Validate the actual PAN settings without touching a network.
    subprocess.run(["nmcli", "--offline", *create], stdout=subprocess.PIPE, check=True)
print("Android GTK, menu JSON, Wi-Fi and PAN fallback OK")
