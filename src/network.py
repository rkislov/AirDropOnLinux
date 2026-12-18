from dataclasses import dataclass

import gi

gi.require_version("NM", "1.0")
from gi.repository import GLib, NM

from discovery import Arrivals, is_phone

HOTSPOT_KEY = "org.altlinux.phone-link.hotspot"


@dataclass(frozen=True)
class Connection:
    name: str
    uuid: str
    marked: bool = False
    automatic: bool = False


def network_manager():
    client = NM.Client.new(None)
    if not client.get_nm_running():
        raise RuntimeError("Служба NetworkManager недоступна.")
    return client


def ssid_name(value):
    return value.get_data().decode("utf-8", "replace") if value else ""


def override(profile):
    setting = profile.get_setting_by_name("user")
    return setting.get_data(HOTSPOT_KEY) if setting else None


def wifi_profiles():
    client = network_manager()
    result = []
    for profile in client.get_connections():
        if profile.get_connection_type() != "802-11-wireless" or profile.get_unsaved():
            continue
        ssid = ssid_name(profile.get_setting_wireless().get_ssid())
        choice = override(profile)
        result.append(Connection(profile.get_id(), profile.get_uuid(),
                                 is_phone(ssid, choice), choice is None and is_phone(ssid)))
    return sorted(result, key=lambda p: p.name.casefold())


def tag_hotspot(uuid, enabled):
    client = network_manager()
    profile = client.get_connection_by_uuid(uuid)
    if profile is None or profile.get_connection_type() != "802-11-wireless" or profile.get_unsaved():
        raise RuntimeError("Профиль Wi‑Fi больше недоступен.")
    setting = profile.get_setting_by_name("user")
    ssid = ssid_name(profile.get_setting_wireless().get_ssid())
    value = "yes" if enabled else ("no" if is_phone(ssid) else None)
    if override(profile) == value:
        return
    if setting is None:
        setting = NM.SettingUser.new()
        profile.add_setting(setting)
    setting.set_data(HOTSPOT_KEY, value)
    profile.commit_changes(True, None)


class NearbyPhones:
    """React to NetworkManager events. Never trigger an active Wi-Fi scan."""
    def __init__(self, callback):
        self.callback = callback
        self.arrivals = Arrivals()
        self.devices = {}
        self.timer = None
        self.client = NM.Client.new(None)
        for signal in ("device-added", "device-removed", "connection-added",
                       "connection-removed", "notify::wireless-enabled"):
            self.client.connect(signal, self.schedule)
        self.schedule()

    def schedule(self, *_):
        if not self.timer:
            self.timer = GLib.timeout_add(800, self.refresh)

    def refresh(self):
        self.timer = None
        devices = {d for d in self.client.get_devices() if isinstance(d, NM.DeviceWifi)}
        for device in self.devices.keys() - devices:
            for handler in self.devices.pop(device):
                device.disconnect(handler)
        for device in devices - self.devices.keys():
            self.devices[device] = [device.connect(signal, self.schedule) for signal in
                                    ("access-point-added", "access-point-removed",
                                     "notify::available-connections")]
        names = set()
        if self.client.wireless_get_enabled():
            for device in devices:
                profiles = device.get_available_connections()
                for ap in device.get_access_points():
                    ssid = ssid_name(ap.get_ssid())
                    choices = {override(p) for p in profiles if ap.connection_valid(p)}
                    if ssid and ("yes" in choices or ("no" not in choices and is_phone(ssid))):
                        names.add(ssid)
        self.callback(sorted(names), self.arrivals.update(names))
        return False
