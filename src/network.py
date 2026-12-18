from dataclasses import dataclass

import gi

gi.require_version("NM", "1.0")
from gi.repository import NM

HOTSPOT_KEY = "org.altlinux.phone-link.hotspot"


@dataclass(frozen=True)
class Connection:
    name: str
    uuid: str
    marked: bool = False


def network_manager():
    client = NM.Client.new(None)
    if not client.get_nm_running():
        raise RuntimeError("Служба NetworkManager недоступна.")
    return client


def wifi_profiles():
    client = network_manager()
    return sorted(
        (
            Connection(profile.get_id(), profile.get_uuid(),
                       bool((setting := profile.get_setting_by_name("user"))
                            and setting.get_data(HOTSPOT_KEY) == "yes"))
            for profile in client.get_connections()
            if profile.get_connection_type() == "802-11-wireless" and not profile.get_unsaved()
        ),
        key=lambda profile: profile.name.casefold(),
    )


def tag_hotspot(uuid, enabled):
    client = network_manager()
    profile = client.get_connection_by_uuid(uuid)
    if profile is None or profile.get_connection_type() != "802-11-wireless" or profile.get_unsaved():
        raise RuntimeError("Профиль Wi‑Fi больше недоступен.")
    setting = profile.get_setting_by_name("user")
    if setting is None:
        if not enabled:
            return
        setting = NM.SettingUser.new()
        profile.add_setting(setting)
    value = "yes" if enabled else None
    if setting.get_data(HOTSPOT_KEY) == value:
        return
    setting.set_data(HOTSPOT_KEY, value)
    profile.commit_changes(True, None)
