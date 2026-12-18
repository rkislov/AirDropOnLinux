"""Bluetooth phone discovery and explicit NetworkManager activation."""
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import time
import uuid

from gi.repository import Gio, GLib
from discovery import is_phone
from network import network_manager

BLUEZ = "org.bluez"
DEVICE = BLUEZ + ".Device1"
ADAPTER = BLUEZ + ".Adapter1"
NAP = "00001116-0000-1000-8000-00805f9b34fb"
ANDROID = "android:"
RELAY = "internet"
SYSTEM = "system-internet"
WAKE = "wake:"
IPHONE_HELP = ("Разблокируйте iPhone, откройте «Настройки → Режим модема», "
               "включите «Разрешать другим» и оставьте экран открытым до подключения.")
CONFIG = Path(GLib.get_user_config_dir()) / "alt-phone-link" / "tether.json"


def bindings():
    try:
        result = json.loads(CONFIG.read_text())
    except FileNotFoundError:
        return {}
    except (ValueError, UnicodeError):
        result = None
    if not isinstance(result, dict) or not all(isinstance(v, str) for v in result.values()):
        raise RuntimeError(f"Проверьте настройки в {CONFIG}")
    return result


def save(address, profile):
    data = bindings()
    if profile:
        data[address] = profile
    else:
        data.pop(address, None)
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    GLib.file_set_contents(str(CONFIG), json.dumps(data).encode())


def call(bus, path, interface, method, timeout=2500):
    return bus.call_sync(BLUEZ, path, interface, method, None, None,
                         Gio.DBusCallFlags.NO_AUTO_START, timeout, None).unpack()


def objects(bus):
    return call(bus, "/", "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")[0]


def paired(tree, mapping):
    for path, interfaces in tree.items():
        d = interfaces.get(DEVICE, {})
        if not d.get("Paired") or d.get("Blocked"):
            continue
        if not tree.get(d.get("Adapter"), {}).get(ADAPTER, {}).get("Powered"):
            continue
        address = d.get("Address", "").upper()
        if not re.fullmatch(r"(?:[A-F0-9]{2}:){5}[A-F0-9]{2}", address):
            continue
        major = d.get("Class", 0) & 0x1f00
        nap = NAP in [u.lower() for u in d.get("UUIDs", [])]
        name = " ".join((d.get("Alias") or d.get("Name") or address).split())[:36]
        if major != 0x200 and not d.get("Icon", "").startswith("phone") and not (
                not major and (nap or is_phone(name)) and d.get("Icon", "") in ("", "smartphone")):
            continue
        profile = mapping.get(address)
        connected = d.get("Connected", False)
        mode = "Wi-Fi" if profile else "Bluetooth"
        if profile == SYSTEM:
            mode = "Интернет · вся система"
        elif profile == RELAY:
            mode = "Интернет · SOCKS5"
        elif profile and profile.startswith(ANDROID):
            mode = "Wi-Fi / Bluetooth"
        elif profile and profile.startswith(WAKE):
            mode = "Включить модем"
        status = "на связи" if connected else "рядом" if "RSSI" in d else "сопряжён"
        yield dict(address=address, name=name, path=path, connected=connected,
                   profile=profile, label=f"{name} · {mode} · {status}")


def phones(scan=False):
    bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
    mapping = bindings()
    tree = objects(bus)
    result = list(paired(tree, mapping))
    if not scan or not result or all(p["connected"] for p in result):
        return result
    # Acquire only our own short discovery session, never change radio power.
    started = []
    try:
        for path, interfaces in tree.items():
            adapter = interfaces.get(ADAPTER, {})
            if adapter.get("Powered") and not adapter.get("Discovering"):
                try:
                    call(bus, path, ADAPTER, "StartDiscovery")
                    started.append(path)
                except GLib.Error:
                    pass
        time.sleep(4)
        return list(paired(objects(bus), mapping))
    finally:
        for path in started:
            try:
                call(bus, path, ADAPTER, "StopDiscovery")
            except GLib.Error:
                pass


def nmcli(*args):
    result = subprocess.run(["nmcli", "--wait", "25", *args], capture_output=True,
                            text=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Ошибка NetworkManager")


def pan(phone):
    address = phone["address"]
    client = network_manager()
    for profile in client.get_connections():
        setting = profile.get_setting_bluetooth()
        if (setting and setting.get_connection_type() == "panu"
                and (setting.get_bdaddr() or "").upper() == address):
            target = profile.get_uuid()
            break
    else:
        target = str(uuid.uuid4())
        nmcli("connection", "add", "type", "bluetooth", "ifname", "*",
              "con-name", "Phone Link " + phone["name"], "connection.uuid", target,
              "bluetooth.bdaddr", address, "bluetooth.type", "panu", "autoconnect", "no",
              "connection.permissions", "user:" + pwd.getpwuid(os.getuid()).pw_name)
    nmcli("connection", "up", "uuid", target)


def available(target):
    client = network_manager()
    profile = client.get_connection_by_uuid(target)
    if not profile or profile.get_connection_type() != "802-11-wireless" or profile.get_unsaved():
        raise RuntimeError("Выберите сохранённую сеть во вкладке Bluetooth.")
    if not client.wireless_get_enabled():
        raise RuntimeError("Включите Wi-Fi на компьютере.")
    return any(p.get_uuid() == target for d in client.get_devices()
               for p in d.get_available_connections())


def is_iphone(phone):
    return bool(re.search(r"iphone|айфон", phone["name"], re.I))


def android_connect(phone, target):
    """Use only the explicitly bound Wi-Fi UUID or this same phone's PAN."""
    network_errors = (RuntimeError, GLib.Error, subprocess.TimeoutExpired)
    wifi_error = None
    try:
        if available(target):
            nmcli("connection", "up", "uuid", target)
            return phone["name"] + " · Wi-Fi"
    except network_errors as error:
        wifi_error = str(error)

    # No generic Device1.Connect here. PAN works independently of audio profiles
    # and does not require the Wi-Fi access point or phone-side automation.
    try:
        pan(phone)
    except network_errors as error:
        details = f"Wi-Fi — {wifi_error}. " if wifi_error else "Сеть Wi-Fi не видна. "
        raise RuntimeError("На Android проверьте Bluetooth-модем и сопряжение. "
                           + details + "Bluetooth — " + str(error)) from error
    return phone["name"] + " · Bluetooth"


def request_hotspot(address):
    # Bound service discovery too, as PyBluez SDP has no per-request timeout.
    try:
        result = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("wake.py")), address],
                                timeout=28, capture_output=True, text=True)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError("Нет ответа от приёмника Android. Проверьте Bluetooth.") from error
    if result.returncode or result.stdout.strip() not in ("started", "routine", "manual"):
        raise RuntimeError(result.stderr.strip() or "Нет подтверждения от Android.")
    return result.stdout.strip()


def wake_android(phone, target, manual=None):
    if not available(target):
        response = request_hotspot(phone["address"])
        if response == "manual" and manual:
            manual()
        for second in range(35):
            if second in (2, 9, 18, 28):
                try:
                    nmcli("device", "wifi", "rescan")
                except RuntimeError:
                    pass
            time.sleep(1)
            if available(target):
                break
        else:
            if response == "manual":
                raise RuntimeError("Android не подтвердил запуск. Включите точку доступа на телефоне.")
            if response == "routine":
                raise RuntimeError("Команда доставлена, сеть не появилась. Проверьте сценарий "
                                   "PL_HOTSPOT_ON и его работу при заблокированном экране.")
            raise RuntimeError("Android подтвердил запуск. Проверьте имя и профиль сети Wi-Fi.")
    nmcli("connection", "up", "uuid", target)
    return phone["name"] + " · Wi-Fi"


def connect(address, manual=None):
    try:
        phone = next((p for p in phones() if p["address"] == address), None)
    except GLib.Error as error:
        raise RuntimeError("Bluetooth недоступен. Проверьте службу BlueZ.") from error
    if not phone:
        raise RuntimeError("Проверьте Bluetooth и сопряжение с телефоном.")
    target = phone["profile"]
    if target in (RELAY, SYSTEM):
        raise RuntimeError("Выберите интернет через Phone Link в меню сети.")
    if target and target.startswith(WAKE):
        return wake_android(phone, target[len(WAKE):], manual)
    if target and target.startswith(ANDROID):
        return android_connect(phone, target[len(ANDROID):])
    if not target:
        try:
            pan(phone)
        except (RuntimeError, GLib.Error, subprocess.TimeoutExpired) as error:
            hint = IPHONE_HELP if is_iphone(phone) else "Проверьте Bluetooth-модем на телефоне."
            raise RuntimeError(hint + " " + str(error)) from error
    else:
        if not available(target):
            if not phone["connected"]:
                bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
                try:
                    call(bus, phone["path"], DEVICE, "Connect", 20000)
                except GLib.Error as error:
                    if is_iphone(phone):
                        raise RuntimeError(IPHONE_HELP) from error
                    raise RuntimeError("Не удалось подключиться по Bluetooth. Проверьте сопряжение "
                                       "или включите точку доступа вручную. " + error.message) from error
            for second in range(30):
                if second in (2, 10, 20):
                    try:
                        nmcli("device", "wifi", "rescan")
                    except RuntimeError:
                        pass  # NM may rate-limit scans.
                time.sleep(1)
                if available(target):
                    break
            else:
                hint = IPHONE_HELP
                if not is_iphone(phone):
                    hint = "Проверьте автоматизацию или выберите «Wi-Fi или Bluetooth» для Android."
                raise RuntimeError("Сеть не появилась. " + hint)
        nmcli("connection", "up", "uuid", target)
    return phone["name"]


STATUS_PATH = '/ru/altlinux/PhoneLink/Status'
STATUS_IFACE = 'ru.altlinux.PhoneLink.Status'


def still_selected(address, target):
    if bindings().get(address) != target:
        return False
    try:
        tree = objects(Gio.bus_get_sync(Gio.BusType.SYSTEM, None))
    except GLib.Error as error:
        raise RuntimeError('BlueZ ещё не готов') from error
    if not any(ifaces.get(ADAPTER, {}).get('Powered') for ifaces in tree.values()):
        raise RuntimeError('Ожидаем включения Bluetooth')
    return any(p['address'] == address for p in paired(tree, {address: target}))


def live_status():
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        raw, = bus.call_sync('ru.altlinux.PhoneLink', STATUS_PATH, STATUS_IFACE, 'Read',
                             None, GLib.VariantType.new('(s)'), Gio.DBusCallFlags.NO_AUTO_START,
                             800, None).unpack()
        return json.loads(raw)
    except (GLib.Error, ValueError):
        return {}


def query_status(address):
    try:
        result = subprocess.run([sys.executable, '-I', str(Path(__file__).with_name('wake.py')),
                                 '--status', address], capture_output=True, timeout=5)
        if not result.returncode and len(result.stdout) == 2:
            return list(result.stdout)
    except (OSError, subprocess.SubprocessError):
        pass
    return []


def decorate(phone, state, sample):
    details = []
    if len(sample) == 2:
        battery, signal = sample
        if 0 <= battery <= 100:
            phone['battery'] = battery
            details.append(f'Заряд {battery}%')
        if 0 <= signal <= 4:
            phone['signal'] = signal
            details.append(f'Сигнал {signal}/4')
    suffix = {'retry': 'Восстановление…', 'wifi': 'Wi-Fi', 'bluetooth': 'Bluetooth'}.get(state)
    if suffix:
        phone['state'] = state
    if suffix or details:
        title = phone['name'][:24]
        if suffix:
            title += ' · ' + suffix
        phone['label'] = title
        if details:
            phone['details'] = '   '.join(details)


def menu_phones(option):
    from concurrent.futures import ThreadPoolExecutor
    items = phones(option == '--scan')
    status = live_status()
    active = status.get('address')
    if active and not any(p['address'] == active for p in items):
        # Even with the radio powered off the user must be able to cancel retries.
        items.insert(0, dict(address=active, name='Android', connected=False,
                             profile=bindings().get(active), label='Android'))
    idle = []
    for phone in items:
        if phone['address'] == active:
            decorate(phone, status.get('state'), status.get('sample', []))
        elif phone['profile'] in (SYSTEM, RELAY) and option != '--phones':
            idle.append(phone)
    if idle:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for phone, sample in zip(idle, pool.map(query_status, [p['address'] for p in idle])):
                decorate(phone, None, sample)
    return items
