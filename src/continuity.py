"""Experimental Instant Hotspot observation. No device identities or raw payloads retained."""
from gi.repository import Gio, GLib

from network import network_manager, wifi_profiles
from tether import ADAPTER, BLUEZ, DEVICE, available, call, nmcli, objects

APPLE = 0x004C
MANAGER = "org.freedesktop.DBus.ObjectManager"
PROPERTIES = "org.freedesktop.DBus.Properties"


def source_presence(data):
    """Recognize the published Tethering Source Presence TLV (PoPETs 2020, fig. 11)."""
    offset = 0
    found = False
    while offset < len(data):
        if len(data) - offset < 2:
            return False
        kind, length = data[offset:offset + 2]
        offset += 2 + length
        if offset > len(data):
            return False
        if kind == 0x0e and length == 6:
            found = True
    return found


def observed_properties(interface, params):
    if interface == MANAGER:
        return params[1].get(DEVICE, {})
    if interface == PROPERTIES and params[0] == DEVICE:
        return params[1]
    return {}


def visible_profiles():
    client = network_manager()
    if not client.wireless_get_enabled():
        raise RuntimeError("Включите Wi-Fi на компьютере.")
    return {p.get_uuid() for d in client.get_devices() for p in d.get_available_connections()
            if p.get_connection_type() == "802-11-wireless" and not p.get_unsaved()}


def observe(seconds=12):
    """Use the caller's thread-default GLib context. Ignore cached advertisements."""
    # A private connection scopes BlueZ's discovery filter to this experiment.
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    bus = Gio.DBusConnection.new_for_address_sync(
        Gio.dbus_address_get_for_bus_sync(Gio.BusType.SYSTEM, None), flags, None, None)
    try:
        return observe_session(bus, seconds)
    finally:
        bus.close_sync(None)


def observe_session(bus, seconds):
    adapters = [path for path, obj in objects(bus).items()
                if obj.get(ADAPTER, {}).get("Powered")]
    if not adapters:
        raise RuntimeError("Нет включённого адаптера Bluetooth.")
    before = visible_profiles()
    seen = False

    def event(connection, sender, path, interface, signal, params):
        nonlocal seen
        props = observed_properties(interface, params.unpack())
        data = props.get("ManufacturerData", {}).get(APPLE, [])
        if data and source_presence(data):
            seen = True

    subscriptions = []
    started = []
    context = GLib.MainContext.get_thread_default() or GLib.MainContext.default()
    loop = GLib.MainLoop.new(context, False)
    timer = GLib.timeout_source_new(int(seconds * 1000))
    timer.set_callback(lambda *_: loop.quit())
    try:
        for interface, signal in ((MANAGER, "InterfacesAdded"), (PROPERTIES, "PropertiesChanged")):
            subscriptions.append(bus.signal_subscribe(
                BLUEZ, interface, signal, None, None, Gio.DBusSignalFlags.NONE, event))
        for path in adapters:
            try:
                options = {"Transport": GLib.Variant("s", "le"),
                           "DuplicateData": GLib.Variant("b", True)}
                bus.call_sync(BLUEZ, path, ADAPTER, "SetDiscoveryFilter",
                              GLib.Variant("(a{sv})", (options,)), None,
                              Gio.DBusCallFlags.NO_AUTO_START, 2500, None)
                call(bus, path, ADAPTER, "StartDiscovery")
                started.append(path)
            except GLib.Error:
                continue
        if not started:
            raise RuntimeError("BlueZ не разрешил начать поиск. Проверьте права и состояние Bluetooth.")
        timer.attach(context)
        loop.run()
    finally:
        timer.destroy()
        for sub in subscriptions:
            bus.signal_unsubscribe(sub)
        for path in started:
            try:
                call(bus, path, ADAPTER, "StopDiscovery")
            except GLib.Error:
                pass
    after = visible_profiles()
    choices = [p for p in wifi_profiles() if p.marked and p.uuid in after]
    return seen, choices, sum(p.uuid not in before for p in choices)


def describe(seen, choices, new):
    message = ("Получен сигнал формата Instant Hotspot. Источник не подтверждён."
               if seen else "Новых сигналов формата Instant Hotspot не получено.")
    return (f"{message}\nДоступно сохранённых профилей модема Wi-Fi — {len(choices)}. "
            f"Появилось за время проверки — {new}.\n"
            "Защищённый запрос включения модема недоступен.")


def join(target):
    profile = next((p for p in wifi_profiles() if p.uuid == target and p.marked), None)
    if not profile or not available(target):
        raise RuntimeError("Выбранная сеть недоступна. Повторите проверку.")
    nmcli("connection", "up", "uuid", target)
    return profile.name
